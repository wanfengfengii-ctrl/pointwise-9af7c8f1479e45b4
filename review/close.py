from dataclasses import asdict, dataclass
from review.archive import find_archive_for_permit, save_archive
from review.collect import collect_actuals
from review.reconcile import reconcile_actuals
from review.timeline import build_actual_timeline
from score.stations import require_id, transaction


@dataclass(frozen=True)
class CloseResult:
    status: str
    review_id: str | None = None
    outcome: str | None = None
    reason: str | None = None


def close_session(coordinator, lead, response, session_id, permit_id, *, connected=True) -> CloseResult:
    require_id(session_id, 'session_id')
    require_id(permit_id, 'permit_id')
    with transaction(coordinator):
        archive = find_archive_for_permit(coordinator, session_id, permit_id)
        if archive is not None:
            return CloseResult('sealed', archive.review_id, archive.snapshot['outcome'])
        evidence = collect_actuals(coordinator, lead, response, session_id, permit_id, connected=connected)
        result = reconcile_actuals(evidence)
        if result.outcome == 'pending':
            return CloseResult('pending', reason=result.reason)
        timeline = build_actual_timeline(result, evidence.actions)
        snapshot = {
            'outcome': result.outcome,
            'revision': asdict(evidence.revision),
            'permit': asdict(evidence.permit),
            'lead': asdict(result.lead) if result.lead is not None else None,
            'response': asdict(result.response) if result.response is not None else None,
            'timeline': [asdict(entry) for entry in timeline],
        }
        archive = save_archive(coordinator, session_id, permit_id, snapshot)
        return CloseResult('sealed', archive.review_id, result.outcome)
