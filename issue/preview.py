from dataclasses import dataclass
from response.admission import Opportunity, quote_permit
from score.revisions import get_revision


@dataclass(frozen=True)
class PreviewResult:
    revision_id: int
    station_id: str
    issuable: bool
    opportunities: tuple[Opportunity, ...]


def preview_score(coordinator, response, revision_id) -> PreviewResult:
    revision = get_revision(coordinator, revision_id)
    quote = quote_permit(response, revision.session_id, revision.response_station, revision.candidates)
    return PreviewResult(revision.revision_id, revision.response_station,
                         quote.status == 'available', quote.opportunities)
