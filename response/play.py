from lead.signals import LeadSignal
from response import shared
from response.admission import load_commitment, record_commitment_progress
from response.calendar import ResponseActual, append_actual, demo_at, read_progress
from score.beats import require_beat, response_window
from score.stations import Conflict, require_id


def consume_lead_signal(connection, signal: LeadSignal, *, beat: int) -> str:
    require_beat(signal.beat)
    require_id(signal.action_id, 'action_id')
    commitment = load_commitment(connection, signal.session_id)
    if commitment is None or (
        commitment.permit_id, commitment.lead_station, commitment.response_station, commitment.fingerprint
    ) != (signal.permit_id, signal.lead_station, signal.response_station, signal.fingerprint):
        raise Conflict('signal does not identify a local permit')
    if signal.beat not in commitment.candidates:
        raise Conflict('signal beat is outside the local permit')
    if commitment.lead_action_id is not None:
        if (signal.action_id, signal.beat) != (commitment.lead_action_id, commitment.lead_beat):
            raise Conflict('signal disagrees with the original actual lead')
        return 'duplicate'
    closed = read_progress(connection, signal.session_id, signal.response_station)
    if signal.beat != beat or signal.beat != closed + 1:
        raise Conflict('signal must arrive at the opening of its beat')
    record_commitment_progress(connection, commitment, lead_action_id=signal.action_id,
                               lead_beat=signal.beat, response_beat=None)
    shared.announce_response(connection, signal.session_id)
    return 'delivered'


def execute_response_beat(connection, session_id, station_id, beat) -> ResponseActual | None:
    booking = demo_at(connection, session_id, station_id, beat)
    if booking is not None:
        return append_actual(connection, session_id, station_id, beat, 'demo', booking.demo_id)
    commitment = load_commitment(connection, session_id)
    if commitment is None or commitment.lead_beat is None or commitment.response_beat is not None:
        return None
    if beat not in response_window(commitment.lead_beat):
        return None
    actual = append_actual(connection, session_id, station_id, beat, 'response',
                           commitment.lead_action_id, commitment.permit_id)
    record_commitment_progress(connection, commitment, lead_action_id=commitment.lead_action_id,
                               lead_beat=commitment.lead_beat, response_beat=beat)
    return actual
