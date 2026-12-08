from dataclasses import dataclass
import json
from score.beats import require_beat
from score.stations import Conflict, require_id, transaction


@dataclass(frozen=True)
class LeadGrant:
    permit_id: str
    session_id: str
    lead_station: str
    response_station: str
    candidates: tuple[int, ...]
    fingerprint: str


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS lead_grants (
            permit_id TEXT PRIMARY KEY NOT NULL,
            session_id TEXT NOT NULL UNIQUE,
            lead_station TEXT NOT NULL,
            response_station TEXT NOT NULL,
            candidates TEXT NOT NULL,
            fingerprint TEXT NOT NULL
        )
    ''')


def get_lead_grant(connection, permit_id) -> LeadGrant:
    require_id(permit_id, 'permit_id')
    row = connection.execute('SELECT * FROM lead_grants WHERE permit_id = ?', (permit_id,)).fetchone()
    if row is None:
        raise KeyError('unknown lead grant')
    return LeadGrant(row['permit_id'], row['session_id'], row['lead_station'],
                     row['response_station'], tuple(json.loads(row['candidates'])), row['fingerprint'])


def find_lead_grant(connection, session_id) -> LeadGrant | None:
    require_id(session_id, 'session_id')
    row = connection.execute('SELECT * FROM lead_grants WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        return None
    return LeadGrant(row['permit_id'], row['session_id'], row['lead_station'],
                     row['response_station'], tuple(json.loads(row['candidates'])), row['fingerprint'])


def install_permit(connection, permit) -> LeadGrant:
    grant = LeadGrant(permit.permit_id, permit.session_id, permit.lead_station,
                      permit.response_station, permit.candidates, permit.fingerprint)
    with transaction(connection):
        elsewhere = connection.execute('SELECT permit_id FROM lead_grants WHERE session_id = ?',
                                       (grant.session_id,)).fetchone()
        if elsewhere is not None and elsewhere['permit_id'] != grant.permit_id:
            raise Conflict('session already has a lead grant')
        connection.execute('''
            INSERT INTO lead_grants VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(permit_id) DO NOTHING
        ''', (grant.permit_id, grant.session_id, grant.lead_station, grant.response_station,
              json.dumps(grant.candidates), grant.fingerprint))
        if get_lead_grant(connection, permit.permit_id) != grant:
            raise Conflict('original lead grant differs from this permit')
    return grant


def check_lead_choice(grant: LeadGrant, beat: int) -> None:
    if require_beat(beat) not in grant.candidates:
        raise Conflict('beat is outside the lead grant')
