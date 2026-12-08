from dataclasses import dataclass
from response.calendar import ResponseActual
from review.reconcile import Reconciliation


@dataclass(frozen=True)
class TimelineEntry:
    kind: str
    beat: int
    station_id: str
    sequence: int
    action_id: str
    source_id: str
    permit_id: str | None


def build_actual_timeline(result: Reconciliation, actions: tuple[ResponseActual, ...]) -> tuple[TimelineEntry, ...]:
    entries = [TimelineEntry(action.kind, action.beat, action.station_id, action.sequence,
                             action.action_id, action.source_id, action.permit_id) for action in actions]
    if result.lead is not None:
        lead = result.lead
        entries.append(TimelineEntry('lead', lead.beat, lead.lead_station, lead.sequence,
                                     lead.action_id, lead.permit_id, lead.permit_id))
    return tuple(sorted(entries, key=lambda entry: (entry.beat, entry.kind != 'lead', entry.sequence)))
