from dataclasses import dataclass
import json
from score.drafts import get_draft
from score.sessions import verify_station_pair
from score.stations import require_id, require_record_number


@dataclass(frozen=True)
class ScoreRevision:
    revision_id: int
    draft_id: int
    session_id: str
    lead_station: str
    response_station: str
    candidates: tuple[int, ...]
    demo_plan: tuple[int, ...]


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS revisions (
            revision_id INTEGER PRIMARY KEY,
            draft_id INTEGER NOT NULL UNIQUE REFERENCES drafts(draft_id),
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            lead_station TEXT NOT NULL,
            response_station TEXT NOT NULL,
            candidates TEXT NOT NULL,
            demo_plan TEXT NOT NULL
        )
    ''')


def _revision(row):
    return ScoreRevision(row['revision_id'], row['draft_id'], row['session_id'],
                         row['lead_station'], row['response_station'],
                         tuple(json.loads(row['candidates'])), tuple(json.loads(row['demo_plan'])))


def freeze_revision(connection, session_id, draft_id) -> ScoreRevision:
    require_id(session_id, 'session_id')
    draft = get_draft(connection, draft_id)
    if draft.session_id != session_id:
        raise ValueError('draft does not belong to this session')
    verify_station_pair(connection, session_id, draft.lead_station, draft.response_station)
    connection.execute('''
        INSERT INTO revisions (draft_id, session_id, lead_station, response_station, candidates, demo_plan)
        VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(draft_id) DO NOTHING
    ''', (draft_id, session_id, draft.lead_station, draft.response_station,
          json.dumps(draft.candidates), json.dumps(draft.demo_plan)))
    row = connection.execute('SELECT * FROM revisions WHERE draft_id = ?', (draft_id,)).fetchone()
    return _revision(row)


def get_revision(connection, revision_id) -> ScoreRevision:
    require_record_number(revision_id, 'revision_id')
    row = connection.execute('SELECT * FROM revisions WHERE revision_id = ?', (revision_id,)).fetchone()
    if row is None:
        raise KeyError('unknown revision')
    return _revision(row)
