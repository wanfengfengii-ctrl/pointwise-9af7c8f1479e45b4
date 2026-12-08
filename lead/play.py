from lead.admission import check_lead_choice, get_lead_grant
from lead.receipts import LeadReceipt, get_lead_receipt, record_lead
from lead.signals import queue_lead_signal
from score.beats import require_beat
from score.stations import Conflict, transaction


def perform_lead(connection, permit_id, beat, *, current_beat: int) -> LeadReceipt:
    beat = require_beat(beat)
    with transaction(connection):
        grant = get_lead_grant(connection, permit_id)
        previous = get_lead_receipt(connection, permit_id)
        if previous is not None:
            if previous.beat != beat:
                raise Conflict('the permit already has an actual lead')
            return previous
        check_lead_choice(grant, beat)
        if beat != current_beat:
            raise Conflict('lead requests must use the current open beat')
        receipt = record_lead(connection, grant, beat)
        queue_lead_signal(connection, receipt, grant.fingerprint)
        return receipt
