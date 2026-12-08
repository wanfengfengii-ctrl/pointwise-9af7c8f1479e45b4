from contextlib import contextmanager
from dataclasses import dataclass
import sqlite3


class Conflict(ValueError):
    pass


class Unavailable(RuntimeError):
    pass


@contextmanager
def transaction(connection: sqlite3.Connection, *, write=True):
    with connection:
        connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield connection


def require_id(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be a nonempty string')
    return value


def require_record_number(value, name):
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise ValueError(f'{name} must be a positive record number')
    return value


@dataclass(frozen=True)
class Station:
    station_id: str
    role: str


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS stations (
            station_id TEXT PRIMARY KEY NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('lead', 'response'))
        )
    ''')


def get_station(connection, station_id: str) -> Station:
    require_id(station_id, 'station_id')
    row = connection.execute(
        'SELECT station_id, role FROM stations WHERE station_id = ?', (station_id,)
    ).fetchone()
    if row is None:
        raise KeyError('unknown station')
    return Station(*row)


def register_station(connection, station_id: str, role: str) -> Station:
    proposed = Station(require_id(station_id, 'station_id'), role)
    if role not in ('lead', 'response'):
        raise ValueError('role must be lead or response')
    connection.execute(
        'INSERT INTO stations VALUES (?, ?) ON CONFLICT(station_id) DO NOTHING',
        (station_id, role),
    )
    if get_station(connection, station_id) != proposed:
        raise Conflict('station already has a different role')
    return proposed
