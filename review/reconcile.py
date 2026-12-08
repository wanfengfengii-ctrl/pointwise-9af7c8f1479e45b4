from dataclasses import dataclass
from lead.receipts import LeadReceipt
from response.calendar import ResponseActual
from review.collect import CollectedEvidence
from score.beats import response_window


@dataclass(frozen=True)
class Reconciliation:
    outcome: str
    reason: str | None = None
    lead: LeadReceipt | None = None
    response: ResponseActual | None = None


def _check_demonstrations(evidence: CollectedEvidence) -> str | None:
    observed = [(action.source_id, action.beat) for action in evidence.actions if action.kind == 'demo']
    booked = {(booking.demo_id, booking.beat) for booking in evidence.bookings}
    if len(observed) != len(set(observed)) or set(observed) - booked:
        return 'demonstration_facts_disagree'
    if any(action.kind == 'demo' and action.permit_id is not None for action in evidence.actions):
        return 'demonstration_facts_disagree'
    if booked - set(observed):
        return 'demonstrations_pending'
    return None


def reconcile_actuals(evidence: CollectedEvidence) -> Reconciliation:
    if evidence.unavailable is not None:
        return Reconciliation('pending', evidence.unavailable)
    permit = evidence.permit
    revision = evidence.revision
    if (revision.session_id, revision.lead_station, revision.response_station, revision.candidates) != (
        permit.session_id, permit.lead_station, permit.response_station, permit.candidates
    ):
        return Reconciliation('pending', 'score_and_permit_disagree')
    closed = evidence.closed_beat
    if closed is None or any(action.beat > closed for action in evidence.actions):
        return Reconciliation('pending', 'response_progress_unconfirmed')
    if len({action.beat for action in evidence.actions}) != len(evidence.actions):
        return Reconciliation('pending', 'response_actions_overlap')
    responses = [action for action in evidence.actions if action.kind == 'response']
    if len(evidence.leads) > 1:
        return Reconciliation('pending', 'multiple_actual_leads')
    if not evidence.leads:
        if responses or closed < max(permit.candidates):
            return Reconciliation('pending', 'lead_outcome_unconfirmed')
        reason = _check_demonstrations(evidence)
        return Reconciliation('pending', reason) if reason else Reconciliation('no_lead')
    lead = evidence.leads[0]
    if (lead.permit_id, lead.session_id, lead.lead_station, lead.response_station) != (
        permit.permit_id, permit.session_id, permit.lead_station, permit.response_station
    ) or lead.beat not in permit.candidates:
        return Reconciliation('pending', 'lead_does_not_match_permit')
    if not responses:
        return Reconciliation('pending', 'response_actual_pending')
    response = responses[0]
    if (len(responses) != 1 or response.permit_id != permit.permit_id
            or response.source_id != lead.action_id or response.beat not in response_window(lead.beat)):
        return Reconciliation('pending', 'response_does_not_match_actual_lead')
    reason = _check_demonstrations(evidence)
    if reason is not None:
        return Reconciliation('pending', reason)
    return Reconciliation('completed', lead=lead, response=response)
