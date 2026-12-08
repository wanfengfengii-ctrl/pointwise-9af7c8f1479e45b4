import argparse
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, is_dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from inspect import signature
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from issue import permits
from issue.dispatch import issue_permit
from issue.lookup import lookup_permit
from issue.preview import preview_score
from lead import admission as lead_admission, receipts, signals
from lead.play import perform_lead
from response import admission as response_admission, calendar, shared
from response.clock import advance_clock, advance_group_clock, read_clock
from response.demos import request_demo
from response.play import consume_lead_signal
from review import archive
from review.close import close_session
from score import drafts, revisions, sessions, stations
from score.beats import require_beat
from score.stations import Conflict, Unavailable, require_id, transaction


SAMPLES = Path(__file__).resolve().parents[1] / 'samples'


@dataclass(frozen=True)
class Workspace:
    root: Path

    def open(self, owner: str):
        connection = sqlite3.connect(self.root / f'{owner}.sqlite3', isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return closing(connection)


def _register_pair(coordinator, response, session_id, lead_station, response_station):
    session = sessions.register_session(coordinator, session_id, lead_station, response_station)
    calendar.bind_response_session(response, session_id, response_station)
    return session


def initialize_workspace(root, sample=None) -> Workspace:
    workspace = Workspace(Path(root))
    workspace.root.mkdir(parents=True, exist_ok=True)
    with workspace.open('coordinator') as coordinator:
        for module in (stations, sessions, drafts, revisions, permits, archive):
            module.init_schema(coordinator)
        coordinator.execute('CREATE TABLE IF NOT EXISTS imports (sample TEXT PRIMARY KEY NOT NULL)')
    with workspace.open('lead') as lead:
        for module in (lead_admission, receipts, signals):
            module.init_schema(lead)
    with workspace.open('response') as response:
        calendar.init_schema(response)
        response_admission.init_schema(response)
        shared.init_schema(response)
    if sample is not None:
        _import_sample(workspace, Path(sample))
    return workspace


def _import_sample(workspace, path):
    with workspace.open('coordinator') as coordinator, workspace.open('response') as response:
        with transaction(coordinator):
            if coordinator.execute("SELECT 1 FROM imports WHERE sample = 'workshop'").fetchone():
                return
            data = json.loads(path.read_text(encoding='utf-8'))
            with transaction(response):
                for station in data['stations']:
                    stations.register_station(coordinator, **station)
                _register_pair(coordinator, response, **data['session'])
                drafts.save_draft(coordinator, **data['session'], **data['score'])
                coordinator.execute("INSERT INTO imports VALUES ('workshop')")


class Application:
    def __init__(self, workspace: Workspace):
        self.workspace = workspace
        self.links = {'coordinator': True, 'lead_delivery': True, 'signal': True}
        self.routes = {
            '/station': self.station, '/session': self.session,
            '/draft': self.draft, '/get-draft': self.get_draft,
            '/freeze': self.freeze, '/get-revision': self.get_revision,
            '/preview': self.preview, '/issue': self.issue, '/lookup': self.lookup,
            '/demo': self.demo, '/lead': self.lead, '/lead-state': self.lead_state,
            '/advance': self.advance, '/state': self.state,
            '/close': self.close, '/archive': self.archive,
            '/shared-response': self.shared_response, '/shared-advance': self.shared_advance,
            '/fixture/links': self.set_links, '/fixture/replay': self.replay,
        }

    def station(self, station_id, role):
        with self.workspace.open('coordinator') as connection, transaction(connection):
            return stations.register_station(connection, station_id, role)

    def session(self, session_id, lead_station, response_station):
        with self.workspace.open('coordinator') as coordinator, self.workspace.open('response') as response:
            with transaction(coordinator), transaction(response):
                return _register_pair(coordinator, response, session_id, lead_station, response_station)

    def draft(self, session_id, lead_station, response_station, candidates, demo_plan):
        with self.workspace.open('coordinator') as connection, transaction(connection):
            return drafts.save_draft(connection, session_id, lead_station, response_station, candidates, demo_plan)

    def get_draft(self, draft_id):
        with self.workspace.open('coordinator') as connection:
            return drafts.get_draft(connection, draft_id)

    def freeze(self, session_id, draft_id):
        with self.workspace.open('coordinator') as connection, transaction(connection):
            return revisions.freeze_revision(connection, session_id, draft_id)

    def get_revision(self, revision_id):
        with self.workspace.open('coordinator') as connection:
            return revisions.get_revision(connection, revision_id)

    def preview(self, revision_id):
        if not self.links['coordinator']:
            raise Unavailable('response station is unavailable to the coordinator')
        with self.workspace.open('coordinator') as coordinator, self.workspace.open('response') as response:
            return preview_score(coordinator, response, revision_id)

    def issue(self, permit_id, revision_id):
        with (self.workspace.open('coordinator') as coordinator,
              self.workspace.open('response') as response, self.workspace.open('lead') as lead):
            return issue_permit(coordinator, response, lead, permit_id, revision_id,
                                connected=self.links['coordinator'], lead_connected=self.links['lead_delivery'])

    def lookup(self, permit_id):
        with self.workspace.open('coordinator') as coordinator:
            return lookup_permit(coordinator, permit_id)

    def demo(self, session_id, station_id, demo_id, beat):
        with self.workspace.open('response') as response:
            return request_demo(response, session_id, station_id, demo_id, beat)

    def _receive_signal(self, response, signal):
        if not self.links['signal']:
            raise Unavailable('field signal link is unavailable')
        with transaction(response):
            beat = read_clock(response, signal.session_id, signal.response_station) + 1
            return consume_lead_signal(response, signal, beat=beat)

    def lead(self, permit_id, beat):
        with self.workspace.open('lead') as lead, self.workspace.open('response') as response:
            grant = lead_admission.get_lead_grant(lead, permit_id)
            current = read_clock(response, grant.session_id, grant.response_station) + 1
            receipt = perform_lead(lead, permit_id, beat, current_beat=current)
            signal, delivery = signals.deliver_lead_signal(
                lead, permit_id, lambda event: self._receive_signal(response, event)
            )
            return {'receipt': asdict(receipt), 'signal': asdict(signal), 'delivery': delivery}

    def lead_state(self, permit_id):
        require_id(permit_id, 'permit_id')
        with self.workspace.open('lead') as lead:
            receipt = receipts.get_lead_receipt(lead, permit_id)
            return {'lead': asdict(receipt) if receipt is not None else None}

    def advance(self, session_id, station_id, target):
        with self.workspace.open('response') as response, self.workspace.open('lead') as lead:
            if shared.membership(response, session_id) is not None:
                raise Conflict('session belongs to a shared response group')
            observed = []

            def receive_at(beat):
                if not self.links['signal']:
                    raise Unavailable('field signal link is unavailable')
                events = signals.signals_at(lead, session_id, beat)
                observed.extend(events)
                return events

            result = advance_clock(response, session_id, station_id, target, receive_at)
            for event in observed:
                signals.record_delivery(lead, event, delivered=True)
            return result

    def state(self, session_id, station_id):
        with self.workspace.open('response') as response, transaction(response, write=False):
            result = {
                'closed_beat': read_clock(response, session_id, station_id),
                'bookings': [asdict(item) for item in calendar.read_bookings(response, session_id, station_id)],
                'actions': [asdict(item) for item in calendar.read_response_actuals(response, session_id, station_id)],
            }
            if shared.membership(response, session_id) is not None:
                result['commitment'] = shared.commitment_view(response, session_id)
            return result

    def shared_response(self, group_id, session_ids):
        pair = shared.require_session_pair(session_ids)
        with self.workspace.open('coordinator') as coordinator, self.workspace.open('response') as response:
            with transaction(response):
                group = shared.find_group(response, group_id)
                if group is not None:
                    if set(group.members) != set(pair):
                        raise Conflict('group id already identifies another session pair')
                else:
                    pair_sessions = tuple(sessions.get_session(coordinator, session_id)
                                          for session_id in pair)
                    group = shared.establish_group(response, group_id, pair_sessions)
                return {
                    'group_id': group.group_id,
                    'session_ids': list(group.members),
                    'station_id': group.station_id,
                    'policy': group.policy,
                }

    def shared_advance(self, group_id, target):
        require_id(group_id, 'group_id')
        target = require_beat(target)
        with self.workspace.open('response') as response, self.workspace.open('lead') as lead:
            group = shared.get_group(response, group_id)
            ready = all(
                response_admission.load_commitment(response, member) is not None
                and lead_admission.find_lead_grant(lead, member) is not None
                for member in group.members
            )
            if not ready:
                return {'status': 'pending', 'reason': 'permits_not_installed'}
            observed = []

            def receive_at(member, beat):
                if not self.links['signal']:
                    raise Unavailable('field signal link is unavailable')
                events = signals.signals_at(lead, member, beat)
                observed.extend(events)
                return events

            result = advance_group_clock(response, group, target, receive_at)
            for event in observed:
                signals.record_delivery(lead, event, delivered=True)
            return result

    def close(self, session_id, permit_id):
        with (self.workspace.open('coordinator') as coordinator,
              self.workspace.open('lead') as lead, self.workspace.open('response') as response):
            return close_session(coordinator, lead, response, session_id, permit_id,
                                 connected=self.links['coordinator'])

    def archive(self, review_id):
        with self.workspace.open('coordinator') as coordinator:
            return archive.get_archive(coordinator, review_id)

    def set_links(self, coordinator=None, lead_delivery=None, signal=None):
        changes = {'coordinator': coordinator, 'lead_delivery': lead_delivery, 'signal': signal}
        if any(value is not None and type(value) is not bool for value in changes.values()):
            raise ValueError('link states must be booleans')
        self.links.update({key: value for key, value in changes.items() if value is not None})
        return self.links.copy()

    def replay(self, permit_id):
        require_id(permit_id, 'permit_id')
        with self.workspace.open('lead') as lead, self.workspace.open('response') as response:
            signal, delivery = signals.redeliver_lead_signal(
                lead, permit_id, lambda event: self._receive_signal(response, event)
            )
            return {'signal': asdict(signal), 'delivery': delivery}


def build_request_handler(workspace: Workspace, *, quiet=False):
    application = Application(workspace)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            if not quiet:
                super().log_message(format, *args)

        def _reply(self, status, data):
            encoded = json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_POST(self):
            route = application.routes.get(self.path)
            if route is None:
                self._reply(404, {'error': 'not_found', 'message': 'unknown operation'})
                return
            try:
                if self.headers.get_content_type() != 'application/json':
                    raise ValueError('Content-Type must be application/json')
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1024 * 1024:
                    raise ValueError('request must include a JSON body of at most one MiB')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('request body must be an object')
                try:
                    signature(route).bind(**body)
                except TypeError as error:
                    raise ValueError(str(error)) from error
                result = route(**body)
                data = asdict(result) if is_dataclass(result) else result
                status = {'pending': 202, 'conflict': 409}.get(data.get('status'), 200)
            except KeyError as error:
                status, data = 404, {'error': 'not_found', 'message': error.args[0]}
            except Conflict as error:
                status, data = 409, {'error': 'conflict', 'message': str(error)}
            except ValueError as error:
                status, data = 400, {'error': 'invalid_request', 'message': str(error)}
            except Unavailable as error:
                status, data = 503, {'error': 'unavailable', 'message': str(error)}
            except sqlite3.OperationalError:
                status, data = 503, {'error': 'unavailable', 'message': 'local store is unavailable'}
            self._reply(status, data)

    return Handler


@contextmanager
def running_server(workspace: Workspace):
    with HTTPServer(('127.0.0.1', 0), build_request_handler(workspace, quiet=True)) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


def request_json(base, path, body):
    request = Request(base + path, data=json.dumps(body).encode('utf-8'),
                      headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urlopen(request, timeout=5) as reply:
            return reply.status, json.load(reply)
    except HTTPError as reply:
        with reply:
            return reply.code, json.load(reply)


def _demo():
    opening = json.loads((SAMPLES / 'workshop.json').read_text(encoding='utf-8'))
    rehearsal = json.loads((SAMPLES / 'rehearsal.json').read_text(encoding='utf-8'))
    session = opening['session']
    session_id = session['session_id']
    station_call = {'session_id': session_id, 'station_id': session['response_station']}
    follow = {'permit_id': rehearsal['permit_id']}
    with TemporaryDirectory(prefix='touch-rehearsal-') as root:
        workspace = initialize_workspace(root, SAMPLES / 'workshop.json')
        with running_server(workspace) as base:
            def call(path, *, expected=200, **body):
                status, value = request_json(base, path, body)
                if status != expected:
                    raise RuntimeError(f'{path} returned {status}: {value}')
                return value

            draft = call('/get-draft', draft_id=1)
            revision = call('/freeze', session_id=session_id, draft_id=draft['draft_id'])
            preview = call('/preview', revision_id=revision['revision_id'])
            windows = [item['response_beats'] for item in preview['opportunities']]
            if not preview['issuable'] or windows != rehearsal['preview_windows']:
                raise AssertionError(preview)
            issued = call('/issue', **follow, revision_id=revision['revision_id'])
            if issued['permit']['candidates'] != opening['score']['candidates']:
                raise AssertionError(issued)
            for demo in rehearsal['demos']:
                call('/demo', **station_call, **demo)
            call('/fixture/links', coordinator=False)
            beat = rehearsal['lead_beat']
            call('/advance', **station_call, target=beat - 1)
            lead = call('/lead', **follow, beat=beat)
            replay = call('/fixture/replay', **follow)
            if replay['signal'] != lead['signal'] or replay['delivery'] != 'duplicate':
                raise AssertionError(replay)
            call('/advance', **station_call, target=rehearsal['finish_beat'])
            call('/fixture/links', coordinator=True)
            closed = call('/close', session_id=session_id, **follow)
            review = call('/archive', review_id=closed['review_id'])['snapshot']
            timeline = [[item['kind'], item['beat']] for item in review['timeline']]
            expected = rehearsal['expected_timeline']
            if (review['outcome'] != 'completed' or timeline != expected
                    or review['response']['source_id'] != lead['receipt']['action_id']):
                raise AssertionError(review)
            observation = {
                'case_id': 'v6', 'input': {'candidates': opening['score']['candidates'], **follow,
                                          'lead_beat': beat, 'coordinator_connected': False},
                'expected': rehearsal['preview_windows'], 'actual': windows,
                'downstream_expected': expected, 'downstream_actual': timeline,
                'code_paths': ['issue/dispatch.py', 'lead/signals.py', 'response/play.py',
                               'response/clock.py', 'review/close.py'],
                'oracle': '手算候选 4、7 的各两拍窗口。示范占 5、8，实领 7 只能在 9 回振。',
            }
            print('POINTWISE_SCENARIO ' + json.dumps(observation, ensure_ascii=False))
            print(json.dumps(review, ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description='科学馆双台触觉示教服务')
    actions = parser.add_subparsers(dest='operation', required=True)
    initialize = actions.add_parser('init')
    initialize.add_argument('workspace', type=Path)
    initialize.add_argument('--sample', type=Path)
    serve = actions.add_parser('serve')
    serve.add_argument('workspace', type=Path)
    serve.add_argument('--port', type=int, default=8765)
    actions.add_parser('demo')
    options = parser.parse_args(argv)
    if options.operation == 'init':
        initialize_workspace(options.workspace, options.sample)
    elif options.operation == 'demo':
        _demo()
    else:
        workspace = initialize_workspace(options.workspace)
        with HTTPServer(('127.0.0.1', options.port), build_request_handler(workspace)) as server:
            print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
