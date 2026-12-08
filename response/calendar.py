from dataclasses import dataclass
from score.stations import Conflict, require_id


@dataclass(frozen=True)
class DemoBooking:
    session_id: str
    station_id: str
    demo_id: str
    beat: int


@dataclass(frozen=True)
class ResponseActual:
    action_id: str
    sequence: int
    session_id: str
    station_id: str
    beat: int
    kind: str
    source_id: str
    permit_id: str | None


def init_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS response_sessions (
            session_id TEXT PRIMARY KEY NOT NULL,
            station_id TEXT NOT NULL,
            closed_beat INTEGER NOT NULL DEFAULT -1 CHECK (closed_beat >= -1)
        );
        CREATE TABLE IF NOT EXISTS demos (
            session_id TEXT NOT NULL REFERENCES response_sessions(session_id),
            station_id TEXT NOT NULL,
            demo_id TEXT NOT NULL,
            beat INTEGER NOT NULL CHECK (beat >= 0),
            PRIMARY KEY (session_id, station_id, demo_id),
            UNIQUE (session_id, station_id, beat)
        );
        CREATE TABLE IF NOT EXISTS response_actuals (
            sequence INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES response_sessions(session_id),
            station_id TEXT NOT NULL,
            beat INTEGER NOT NULL CHECK (beat >= 0),
            kind TEXT NOT NULL CHECK (kind IN ('demo', 'response')),
            source_id TEXT NOT NULL,
            permit_id TEXT,
            UNIQUE (session_id, station_id, beat)
        );
    ''')


def bind_response_session(connection, session_id, station_id):
    connection.execute('''
        INSERT INTO response_sessions (session_id, station_id) VALUES (?, ?)
        ON CONFLICT(session_id) DO NOTHING
    ''', (session_id, station_id))
    read_progress(connection, session_id, station_id)


def read_progress(connection, session_id, station_id) -> int:
    require_id(session_id, 'session_id')
    require_id(station_id, 'station_id')
    row = connection.execute('SELECT station_id, closed_beat FROM response_sessions WHERE session_id = ?',
                             (session_id,)).fetchone()
    if row is None:
        raise KeyError('unknown response session')
    if row['station_id'] != station_id:
        raise Conflict('station does not belong to this response session')
    return row['closed_beat']


def read_occupied_beats(connection, session_id, station_id, *, after=-1) -> set[int]:
    rows = connection.execute('''
        SELECT beat FROM demos WHERE session_id = ? AND station_id = ? AND beat > ?
        UNION
        SELECT beat FROM response_actuals WHERE session_id = ? AND station_id = ? AND beat > ?
    ''', (session_id, station_id, after, session_id, station_id, after))
    return {row['beat'] for row in rows}


def find_demo(connection, session_id, station_id, demo_id) -> DemoBooking | None:
    row = connection.execute('''
        SELECT * FROM demos WHERE session_id = ? AND station_id = ? AND demo_id = ?
    ''', (session_id, station_id, demo_id)).fetchone()
    return None if row is None else DemoBooking(**dict(row))


def demo_at(connection, session_id, station_id, beat) -> DemoBooking | None:
    row = connection.execute('SELECT * FROM demos WHERE session_id = ? AND station_id = ? AND beat = ?',
                             (session_id, station_id, beat)).fetchone()
    return None if row is None else DemoBooking(**dict(row))


def read_bookings(connection, session_id, station_id) -> tuple[DemoBooking, ...]:
    rows = connection.execute('SELECT * FROM demos WHERE session_id = ? AND station_id = ? ORDER BY beat',
                              (session_id, station_id))
    return tuple(DemoBooking(**dict(row)) for row in rows)


def book_demo(connection, booking: DemoBooking) -> DemoBooking:
    connection.execute('INSERT INTO demos (session_id, station_id, demo_id, beat) VALUES (?, ?, ?, ?)',
                       (booking.session_id, booking.station_id, booking.demo_id, booking.beat))
    return booking


def append_actual(connection, session_id, station_id, beat, kind, source_id, permit_id=None) -> ResponseActual:
    cursor = connection.execute('''
        INSERT INTO response_actuals (session_id, station_id, beat, kind, source_id, permit_id)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (session_id, station_id, beat, kind, source_id, permit_id))
    return ResponseActual(f'response-{cursor.lastrowid}', cursor.lastrowid, session_id, station_id,
                          beat, kind, source_id, permit_id)


def read_response_actuals(connection, session_id, station_id) -> tuple[ResponseActual, ...]:
    rows = connection.execute('''
        SELECT * FROM response_actuals WHERE session_id = ? AND station_id = ? ORDER BY sequence
    ''', (session_id, station_id))
    return tuple(ResponseActual(action_id=f'response-{row["sequence"]}', **dict(row)) for row in rows)
