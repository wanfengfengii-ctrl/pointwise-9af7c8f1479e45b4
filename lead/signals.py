from dataclasses import asdict, dataclass
import json
from lead.receipts import LeadReceipt
from score.stations import Unavailable, transaction


@dataclass(frozen=True)
class LeadSignal:
    permit_id: str
    session_id: str
    lead_station: str
    response_station: str
    action_id: str
    beat: int
    fingerprint: str


def init_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS lead_signals (
            permit_id TEXT PRIMARY KEY NOT NULL REFERENCES lead_receipts(permit_id),
            session_id TEXT NOT NULL,
            beat INTEGER NOT NULL,
            body TEXT NOT NULL,
            deliveries INTEGER NOT NULL DEFAULT 0,
            delivered INTEGER NOT NULL DEFAULT 0 CHECK (delivered IN (0, 1))
        );
        CREATE INDEX IF NOT EXISTS lead_signal_at_beat ON lead_signals(session_id, beat);
    ''')


def queue_lead_signal(connection, receipt: LeadReceipt, fingerprint: str) -> LeadSignal:
    signal = LeadSignal(receipt.permit_id, receipt.session_id, receipt.lead_station,
                        receipt.response_station, receipt.action_id, receipt.beat, fingerprint)
    connection.execute('''
        INSERT INTO lead_signals (permit_id, session_id, beat, body) VALUES (?, ?, ?, ?)
    ''', (signal.permit_id, signal.session_id, signal.beat, json.dumps(asdict(signal))))
    return signal


def read_lead_signal(connection, permit_id) -> LeadSignal:
    row = connection.execute('SELECT body FROM lead_signals WHERE permit_id = ?', (permit_id,)).fetchone()
    if row is None:
        raise KeyError('unknown original signal')
    return LeadSignal(**json.loads(row['body']))


def signals_at(connection, session_id, beat) -> tuple[LeadSignal, ...]:
    rows = connection.execute('''
        SELECT body FROM lead_signals WHERE session_id = ? AND beat = ? ORDER BY permit_id
    ''', (session_id, beat))
    return tuple(LeadSignal(**json.loads(row['body'])) for row in rows)


def record_delivery(connection, signal: LeadSignal, *, delivered: bool) -> None:
    with transaction(connection):
        connection.execute('''
            UPDATE lead_signals SET deliveries = deliveries + 1, delivered = MAX(delivered, ?)
            WHERE permit_id = ?
        ''', (int(delivered), signal.permit_id))


def deliver_lead_signal(connection, permit_id, send) -> tuple[LeadSignal, str]:
    signal = read_lead_signal(connection, permit_id)
    try:
        outcome = send(signal)
    except Unavailable:
        record_delivery(connection, signal, delivered=False)
        return signal, 'pending'
    record_delivery(connection, signal, delivered=True)
    return signal, outcome


def redeliver_lead_signal(connection, permit_id, send) -> tuple[LeadSignal, str]:
    return deliver_lead_signal(connection, permit_id, send)
