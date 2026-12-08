from dataclasses import dataclass
from score.stations import Conflict, get_station, require_id


@dataclass(frozen=True)
class Session:
    session_id: str
    lead_station: str
    response_station: str


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY NOT NULL,
            lead_station TEXT NOT NULL REFERENCES stations(station_id),
            response_station TEXT NOT NULL REFERENCES stations(station_id),
            CHECK (lead_station <> response_station)
        )
    ''')


def get_session(connection, session_id: str) -> Session:
    require_id(session_id, 'session_id')
    row = connection.execute(
        'SELECT session_id, lead_station, response_station FROM sessions WHERE session_id = ?',
        (session_id,),
    ).fetchone()
    if row is None:
        raise KeyError('unknown session')
    return Session(*row)


def register_session(connection, session_id, lead_station, response_station) -> Session:
    require_id(session_id, 'session_id')
    lead = get_station(connection, lead_station)
    response = get_station(connection, response_station)
    if lead.role != 'lead' or response.role != 'response':
        raise ValueError('stations do not have the assigned roles')
    proposed = Session(session_id, lead_station, response_station)
    connection.execute(
        'INSERT INTO sessions VALUES (?, ?, ?) ON CONFLICT(session_id) DO NOTHING',
        (session_id, lead_station, response_station),
    )
    if get_session(connection, session_id) != proposed:
        raise Conflict('session already binds a different pair')
    return proposed


def verify_station_pair(connection, session_id, lead_station, response_station) -> Session:
    session = get_session(connection, session_id)
    if session != Session(session_id, lead_station, response_station):
        raise ValueError('stations do not belong to this session')
    return session
