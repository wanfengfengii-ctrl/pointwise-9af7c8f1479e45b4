from dataclasses import dataclass
from response import shared
from response.admission import ResponseCommitment, load_commitment
from response.calendar import DemoBooking, book_demo, find_demo, read_occupied_beats, read_progress
from score.beats import require_beat, response_window
from score.stations import require_id, transaction


@dataclass(frozen=True)
class DemoDecision:
    status: str
    booking: DemoBooking | None = None
    reason: str | None = None


def _outstanding_choices(commitment: ResponseCommitment | None, closed: int) -> tuple[int, ...]:
    if commitment is None or commitment.response_beat is not None:
        return ()
    if commitment.lead_beat is not None:
        return (commitment.lead_beat,)
    return tuple(candidate for candidate in commitment.candidates if candidate > closed)


def request_demo(connection, session_id, station_id, demo_id, beat) -> DemoDecision:
    require_id(demo_id, 'demo_id')
    beat = require_beat(beat)
    with transaction(connection):
        closed = read_progress(connection, session_id, station_id)
        existing = find_demo(connection, session_id, station_id, demo_id)
        if existing is not None:
            if existing.beat != beat:
                return DemoDecision('conflict', reason='demo_id_in_use')
            return DemoDecision('accepted', existing)
        group = shared.membership(connection, session_id)
        if group is not None:
            return _request_group_demo(connection, group, session_id, station_id, demo_id, beat, closed)
        commitment = load_commitment(connection, session_id)
        current = closed
        if commitment is not None and commitment.lead_beat is not None:
            current = max(current, commitment.lead_beat)
        if beat <= current:
            return DemoDecision('conflict', reason='demo_beat_not_future')
        occupied = read_occupied_beats(connection, session_id, station_id, after=closed)
        if beat in occupied:
            return DemoDecision('conflict', reason='demo_beat_occupied')
        occupied.add(beat)
        for candidate in _outstanding_choices(commitment, closed):
            if not any(slot > closed and slot not in occupied for slot in response_window(candidate)):
                return DemoDecision('conflict', reason='response_opportunity_exhausted')
        booking = book_demo(connection, DemoBooking(session_id, station_id, demo_id, beat))
        return DemoDecision('accepted', booking)


def _request_group_demo(connection, group, session_id, station_id, demo_id, beat, closed) -> DemoDecision:
    commitments = shared.member_commitments(connection, group)
    current = closed
    for commitment in commitments.values():
        if commitment is not None and commitment.lead_beat is not None:
            current = max(current, commitment.lead_beat)
    if beat <= current:
        return DemoDecision('conflict', reason='demo_beat_not_future')
    occupied = shared.group_occupied_beats(connection, group, after=closed)
    if beat in occupied:
        return DemoDecision('conflict', reason='demo_beat_occupied')
    occupied.add(beat)
    hard = shared.hard_windows(connection, group, commitments)
    choices = [shared.outstanding_choices(commitments[member], closed) for member in group.members]
    if not shared.commitments_fulfillable(occupied, hard, choices):
        return DemoDecision('conflict', reason='response_opportunity_exhausted')
    booking = book_demo(connection, DemoBooking(session_id, station_id, demo_id, beat))
    return DemoDecision('accepted', booking)
