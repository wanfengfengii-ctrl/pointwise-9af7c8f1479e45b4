from dataclasses import dataclass
from response.calendar import ResponseActual, read_progress
from response.play import consume_lead_signal, execute_response_beat
from score.beats import require_beat
from score.stations import Conflict, transaction


@dataclass(frozen=True)
class AdvanceResult:
    closed_beat: int
    actions: tuple[ResponseActual, ...]


def read_clock(connection, session_id, station_id) -> int:
    return read_progress(connection, session_id, station_id)


def advance_clock(connection, session_id, station_id, target, signals_for_beat) -> AdvanceResult:
    target = require_beat(target)
    with transaction(connection):
        previous = read_clock(connection, session_id, station_id)
        if target < previous:
            raise Conflict('clock cannot move backwards')
        actions = []
        for beat in range(previous + 1, target + 1):
            for signal in signals_for_beat(beat):
                consume_lead_signal(connection, signal, beat=beat)
            action = execute_response_beat(connection, session_id, station_id, beat)
            if action is not None:
                actions.append(action)
            connection.execute('UPDATE response_sessions SET closed_beat = ? WHERE session_id = ?',
                               (beat, session_id))
        return AdvanceResult(target, tuple(actions))
