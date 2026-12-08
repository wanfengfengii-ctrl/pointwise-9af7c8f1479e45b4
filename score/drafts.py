from dataclasses import dataclass
import json
from score.beats import normalize_candidates, normalize_demo_plan
from score.sessions import verify_station_pair
from score.stations import require_record_number


@dataclass(frozen=True)
class Draft:
    draft_id: int
    session_id: str
    lead_station: str
    response_station: str
    candidates: tuple[int, ...]
    demo_plan: tuple[int, ...]


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS drafts (
            draft_id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            lead_station TEXT NOT NULL,
            response_station TEXT NOT NULL,
            candidates TEXT NOT NULL,
            demo_plan TEXT NOT NULL
        )
    ''')


def save_draft(connection, session_id, lead_station, response_station, candidates, demo_plan) -> Draft:
    pair = verify_station_pair(connection, session_id, lead_station, response_station)
    candidates = normalize_candidates(candidates)
    demo_plan = normalize_demo_plan(demo_plan)
    cursor = connection.execute('''
        INSERT INTO drafts (session_id, lead_station, response_station, candidates, demo_plan)
        VALUES (?, ?, ?, ?, ?)
    ''', (pair.session_id, pair.lead_station, pair.response_station,
          json.dumps(candidates), json.dumps(demo_plan)))
    return Draft(cursor.lastrowid, session_id, lead_station, response_station, candidates, demo_plan)


def get_draft(connection, draft_id) -> Draft:
    require_record_number(draft_id, 'draft_id')
    row = connection.execute('SELECT * FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        raise KeyError('unknown draft')
    return Draft(row['draft_id'], row['session_id'], row['lead_station'], row['response_station'],
                 tuple(json.loads(row['candidates'])), tuple(json.loads(row['demo_plan'])))
