from dataclasses import dataclass
import json
from score.stations import require_id


@dataclass(frozen=True)
class ArchivedReview:
    review_id: str
    session_id: str
    permit_id: str
    snapshot: dict


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS archives (
            sequence INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            permit_id TEXT NOT NULL REFERENCES issued_permits(permit_id),
            snapshot TEXT NOT NULL,
            UNIQUE (session_id, permit_id)
        )
    ''')


def _archive(row) -> ArchivedReview:
    return ArchivedReview(f'review-{row["sequence"]}', row['session_id'], row['permit_id'],
                          json.loads(row['snapshot']))


def find_archive_for_permit(connection, session_id, permit_id) -> ArchivedReview | None:
    row = connection.execute('SELECT * FROM archives WHERE session_id = ? AND permit_id = ?',
                             (session_id, permit_id)).fetchone()
    return None if row is None else _archive(row)


def save_archive(connection, session_id, permit_id, snapshot) -> ArchivedReview:
    connection.execute('''
        INSERT INTO archives (session_id, permit_id, snapshot) VALUES (?, ?, ?)
        ON CONFLICT(session_id, permit_id) DO NOTHING
    ''', (session_id, permit_id, json.dumps(snapshot, ensure_ascii=False)))
    return find_archive_for_permit(connection, session_id, permit_id)


def get_archive(connection, review_id) -> ArchivedReview:
    require_id(review_id, 'review_id')
    prefix, _, number = review_id.partition('-')
    if prefix != 'review' or not number.isascii() or not number.isdecimal() or len(number) > 19:
        raise KeyError('unknown review')
    sequence = int(number)
    if not 1 <= sequence <= 2**63 - 1 or str(sequence) != number:
        raise KeyError('unknown review')
    row = connection.execute('SELECT * FROM archives WHERE sequence = ?', (sequence,)).fetchone()
    if row is None:
        raise KeyError('unknown review')
    return _archive(row)
