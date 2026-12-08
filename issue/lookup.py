from dataclasses import dataclass
from issue.permits import Permit, find_issued_permit


@dataclass(frozen=True)
class PermitLookup:
    permit: Permit
    status: str


def lookup_permit(connection, permit_id) -> PermitLookup:
    found = find_issued_permit(connection, permit_id)
    if found is None:
        raise KeyError('unknown permit')
    permit, delivered = found
    return PermitLookup(permit, 'delivered' if delivered else 'recorded')
