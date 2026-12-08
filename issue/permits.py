from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from score.revisions import ScoreRevision
from score.stations import Conflict, require_id


@dataclass(frozen=True)
class Permit:
    permit_id: str
    revision_id: int
    session_id: str
    lead_station: str
    response_station: str
    candidates: tuple[int, ...]
    fingerprint: str


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS issued_permits (
            permit_id TEXT PRIMARY KEY NOT NULL,
            session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
            revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
            original TEXT NOT NULL,
            delivered INTEGER NOT NULL DEFAULT 0 CHECK (delivered IN (0, 1))
        )
    ''')


def permit_fingerprint(permit: Permit) -> str:
    identity = asdict(permit)
    del identity['fingerprint']
    encoded = json.dumps(identity, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return sha256(encoded).hexdigest()


def make_permit(permit_id: str, revision: ScoreRevision) -> Permit:
    permit = Permit(require_id(permit_id, 'permit_id'), revision.revision_id, revision.session_id,
                    revision.lead_station, revision.response_station, revision.candidates, '')
    return replace(permit, fingerprint=permit_fingerprint(permit))


def find_issued_permit(connection, permit_id) -> tuple[Permit, bool] | None:
    require_id(permit_id, 'permit_id')
    row = connection.execute('SELECT original, delivered FROM issued_permits WHERE permit_id = ?',
                             (permit_id,)).fetchone()
    if row is None:
        return None
    data = json.loads(row['original'])
    data['candidates'] = tuple(data['candidates'])
    return Permit(**data), bool(row['delivered'])


def save_issued_permit(connection, permit: Permit, admission) -> None:
    if (admission.status, admission.permit_id, admission.fingerprint) != (
        'accepted', permit.permit_id, permit.fingerprint
    ):
        raise Conflict('response acceptance does not identify this original permit')
    existing = find_issued_permit(connection, permit.permit_id)
    if existing is not None:
        if existing[0] != permit:
            raise Conflict('permit id already identifies another request')
        return
    connection.execute('''
        INSERT INTO issued_permits (permit_id, session_id, revision_id, original)
        VALUES (?, ?, ?, ?)
    ''', (permit.permit_id, permit.session_id, permit.revision_id, json.dumps(asdict(permit))))


def mark_delivered(connection, permit: Permit) -> None:
    connection.execute('UPDATE issued_permits SET delivered = 1 WHERE permit_id = ?',
                       (permit.permit_id,))
