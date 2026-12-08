from dataclasses import dataclass
from issue.permits import Permit, find_issued_permit, make_permit, mark_delivered, save_issued_permit
from lead.admission import install_permit
from response.admission import accept_permit
from score.revisions import get_revision
from score.stations import Conflict, transaction


@dataclass(frozen=True)
class IssueResult:
    status: str
    permit: Permit | None = None
    reason: str | None = None


def deliver_issued_permit(coordinator, lead, permit_id, *, connected=True) -> IssueResult:
    with transaction(coordinator):
        issued = find_issued_permit(coordinator, permit_id)
        if issued is None:
            raise KeyError('unknown permit')
        permit, delivered = issued
        if delivered:
            return IssueResult('issued', permit)
        if not connected:
            return IssueResult('pending', reason='lead_delivery_unavailable')
        install_permit(lead, permit)
        mark_delivered(coordinator, permit)
        return IssueResult('issued', permit)


def issue_permit(coordinator, response, lead, permit_id, revision_id, *,
                 connected=True, lead_connected=True) -> IssueResult:
    revision = get_revision(coordinator, revision_id)
    proposed = make_permit(permit_id, revision)
    with transaction(coordinator):
        issued = find_issued_permit(coordinator, permit_id)
        if issued is not None:
            if issued[0] != proposed:
                raise Conflict('permit id already identifies another request')
        else:
            if not connected:
                return IssueResult('pending', reason='response_admission_unavailable')
            admission = accept_permit(response, proposed)
            if admission.status != 'accepted':
                return IssueResult('conflict', reason=admission.reason)
            save_issued_permit(coordinator, proposed, admission)
    return deliver_issued_permit(coordinator, lead, permit_id,
                                 connected=connected and lead_connected)
