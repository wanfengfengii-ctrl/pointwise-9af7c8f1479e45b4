from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from issue.http import initialize_workspace, request_json, running_server


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='touch-workshop-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = initialize_workspace(self.root)
        self.server = None
        self.addCleanup(self.stop)
        self.start()
        self.call('/station', station_id='west', role='lead')
        self.call('/station', station_id='east', role='response')
        self.pair = {'session_id': 'morning', 'lead_station': 'west', 'response_station': 'east'}
        self.station = {'session_id': 'morning', 'station_id': 'east'}
        self.call('/session', **self.pair)
        self.demo_count = 0

    def start(self):
        server = running_server(self.workspace)
        self.base = server.__enter__()
        self.server = server

    def stop(self):
        if self.server is not None:
            self.server.__exit__(None, None, None)
            self.server = None

    def reopen(self):
        self.stop()
        self.workspace = initialize_workspace(self.root)
        self.start()

    def call(self, path, *, status=200, **body):
        observed, value = request_json(self.base, path, body)
        self.assertEqual(observed, status, (path, body, value))
        return value

    def draft(self, candidates, demo_plan=(), *, status=200):
        return self.call('/draft', status=status, **self.pair, candidates=candidates, demo_plan=demo_plan)

    def prepare(self, candidates=(4, 7), demo_plan=()):
        draft = self.draft(candidates, demo_plan)
        return self.call('/freeze', session_id='morning', draft_id=draft['draft_id'])['revision_id']

    def issue(self, revision, *, permit='follow', status=200):
        return self.call('/issue', permit_id=permit, revision_id=revision, status=status)

    def demo(self, beat, *, status=200, demo_id=None):
        self.demo_count += 1
        return self.call('/demo', **self.station, demo_id=demo_id or f'demo-{self.demo_count}',
                         beat=beat, status=status)

    def advance(self, target, status=200):
        return self.call('/advance', **self.station, target=target, status=status)

    def state(self):
        return self.call('/state', **self.station)

    def lead(self, beat, status=200):
        return self.call('/lead', permit_id='follow', beat=beat, status=status)

    def close(self, status=200):
        return self.call('/close', session_id='morning', permit_id='follow', status=status)

    @staticmethod
    def activity(actions):
        return [(item['kind'], item['beat']) for item in actions]
