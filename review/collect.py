from dataclasses import dataclass
from issue.lookup import lookup_permit
from issue.permits import Permit
from lead.receipts import LeadReceipt, read_lead_actuals
from response.calendar import DemoBooking, ResponseActual, read_bookings, read_response_actuals
from response.clock import read_clock
from score.revisions import ScoreRevision, get_revision
from score.stations import transaction


@dataclass(frozen=True)
class CollectedEvidence:
    permit: Permit
    revision: ScoreRevision
    closed_beat: int | None = None
    leads: tuple[LeadReceipt, ...] = ()
    bookings: tuple[DemoBooking, ...] = ()
    actions: tuple[ResponseActual, ...] = ()
    unavailable: str | None = None


def collect_actuals(coordinator, lead, response, session_id, permit_id, *, connected=True) -> CollectedEvidence:
    issued = lookup_permit(coordinator, permit_id)
    permit = issued.permit
    if permit.session_id != session_id:
        raise KeyError('unknown permit for this session')
    revision = get_revision(coordinator, permit.revision_id)
    if issued.status != 'delivered':
        return CollectedEvidence(permit, revision, unavailable='permit_delivery_pending')
    if not connected:
        return CollectedEvidence(permit, revision, unavailable='stations_unavailable')
    station = permit.response_station
    with transaction(lead, write=False), transaction(response, write=False):
        leads = read_lead_actuals(lead, session_id)
        progress = read_clock(response, session_id, station)
        bookings = read_bookings(response, session_id, station)
        actions = read_response_actuals(response, session_id, station)
    return CollectedEvidence(permit, revision, progress, leads, bookings, actions)
