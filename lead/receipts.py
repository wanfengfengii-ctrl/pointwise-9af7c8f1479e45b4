from dataclasses import dataclass


@dataclass(frozen=True)
class LeadReceipt:
    action_id: str
    sequence: int
    permit_id: str
    session_id: str
    lead_station: str
    response_station: str
    beat: int


def init_schema(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS lead_receipts (
            sequence INTEGER PRIMARY KEY,
            permit_id TEXT NOT NULL UNIQUE REFERENCES lead_grants(permit_id),
            session_id TEXT NOT NULL,
            lead_station TEXT NOT NULL,
            response_station TEXT NOT NULL,
            beat INTEGER NOT NULL CHECK (beat >= 0)
        )
    ''')


def _receipt(row):
    return LeadReceipt(f'lead-{row["sequence"]}', row['sequence'], row['permit_id'], row['session_id'],
                       row['lead_station'], row['response_station'], row['beat'])


def get_lead_receipt(connection, permit_id) -> LeadReceipt | None:
    row = connection.execute('SELECT * FROM lead_receipts WHERE permit_id = ?', (permit_id,)).fetchone()
    return None if row is None else _receipt(row)


def record_lead(connection, grant, beat) -> LeadReceipt:
    cursor = connection.execute('''
        INSERT INTO lead_receipts (permit_id, session_id, lead_station, response_station, beat)
        VALUES (?, ?, ?, ?, ?)
    ''', (grant.permit_id, grant.session_id, grant.lead_station, grant.response_station, beat))
    return LeadReceipt(f'lead-{cursor.lastrowid}', cursor.lastrowid, grant.permit_id, grant.session_id,
                       grant.lead_station, grant.response_station, beat)


def read_lead_actuals(connection, session_id) -> tuple[LeadReceipt, ...]:
    rows = connection.execute('SELECT * FROM lead_receipts WHERE session_id = ? ORDER BY sequence',
                              (session_id,))
    return tuple(_receipt(row) for row in rows)
