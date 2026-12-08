from dataclasses import dataclass
import json
from response.calendar import read_occupied_beats, read_progress
from score.beats import response_window
from score.stations import transaction


@dataclass(frozen=True)
class Opportunity:
    lead_beat: int
    response_beats: tuple[int, ...]
    reason: str | None = None


@dataclass(frozen=True)
class AdmissionResult:
    status: str
    opportunities: tuple[Opportunity, ...] = ()
    permit_id: str | None = None
    fingerprint: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ResponseCommitment:
    permit_id: str
    revision_id: int
    session_id: str
    lead_station: str
    response_station: str
    candidates: tuple[int, ...]
    fingerprint: str
    lead_action_id: str | None
    lead_beat: int | None
    response_beat: int | None


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS response_commitments (
            permit_id TEXT PRIMARY KEY NOT NULL,
            revision_id INTEGER NOT NULL,
            session_id TEXT NOT NULL UNIQUE REFERENCES response_sessions(session_id),
            lead_station TEXT NOT NULL,
            response_station TEXT NOT NULL,
            candidates TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            lead_action_id TEXT,
            lead_beat INTEGER,
            response_beat INTEGER,
            CHECK ((lead_action_id IS NULL) = (lead_beat IS NULL)),
            CHECK (response_beat IS NULL OR lead_beat IS NOT NULL)
        )
    ''')


def load_commitment(connection, session_id) -> ResponseCommitment | None:
    row = connection.execute('SELECT * FROM response_commitments WHERE session_id = ?',
                             (session_id,)).fetchone()
    if row is None:
        return None
    fields = dict(row)
    fields['candidates'] = tuple(json.loads(fields['candidates']))
    return ResponseCommitment(**fields)


def _quote(connection, session_id, station_id, candidates) -> AdmissionResult:
    from response.shared import group_quote, membership
    group = membership(connection, session_id)
    if group is not None:
        return group_quote(connection, group, session_id, candidates)
    closed = read_progress(connection, session_id, station_id)
    occupied = read_occupied_beats(connection, session_id, station_id, after=closed)
    opportunities = []
    for candidate in candidates:
        if candidate <= closed:
            opportunities.append(Opportunity(candidate, (), 'lead_beat_closed'))
            continue
        free = tuple(beat for beat in response_window(candidate) if beat not in occupied)
        reason = None if free else 'response_window_occupied'
        opportunities.append(Opportunity(candidate, free, reason))
    viable = all(item.response_beats for item in opportunities)
    return AdmissionResult('available' if viable else 'conflict', tuple(opportunities),
                           reason=None if viable else 'unavailable_candidate')


def quote_permit(connection, session_id, station_id, candidates) -> AdmissionResult:
    with transaction(connection, write=False):
        return _quote(connection, session_id, station_id, candidates)


def accept_permit(connection, permit) -> AdmissionResult:
    with transaction(connection):
        existing = load_commitment(connection, permit.session_id)
        by_id = connection.execute('SELECT session_id FROM response_commitments WHERE permit_id = ?',
                                   (permit.permit_id,)).fetchone()
        if by_id is not None and by_id['session_id'] != permit.session_id:
            return AdmissionResult('conflict', reason='permit_id_in_use')
        if existing is not None:
            if (existing.permit_id, existing.fingerprint) == (permit.permit_id, permit.fingerprint):
                return AdmissionResult('accepted', permit_id=permit.permit_id, fingerprint=permit.fingerprint)
            return AdmissionResult('conflict', reason='session_already_has_permit')
        quote = _quote(connection, permit.session_id, permit.response_station, permit.candidates)
        if quote.status != 'available':
            return quote
        connection.execute('''
            INSERT INTO response_commitments (
                permit_id, revision_id, session_id, lead_station, response_station, candidates, fingerprint
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (permit.permit_id, permit.revision_id, permit.session_id, permit.lead_station,
              permit.response_station, json.dumps(permit.candidates), permit.fingerprint))
        return AdmissionResult('accepted', quote.opportunities, permit.permit_id, permit.fingerprint)


def record_commitment_progress(connection, commitment: ResponseCommitment, *,
                               lead_action_id, lead_beat, response_beat) -> None:
    connection.execute('''
        UPDATE response_commitments SET lead_action_id = ?, lead_beat = ?, response_beat = ?
        WHERE permit_id = ?
    ''', (lead_action_id, lead_beat, response_beat, commitment.permit_id))
