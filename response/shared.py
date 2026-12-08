from dataclasses import dataclass

from response.admission import (
    AdmissionResult, Opportunity, load_commitment, record_commitment_progress,
)
from response.calendar import (
    ResponseActual, append_actual, demo_at, read_bookings, read_occupied_beats, read_progress,
)
from score.beats import response_window
from score.stations import Conflict, require_id


# 全服务公布一种口径：固定口径在响应台确认实领时锁定仍能保全所有承诺的最早回振拍。
POLICY = 'fixed'


@dataclass(frozen=True)
class SharedGroup:
    group_id: str
    station_id: str
    policy: str
    members: tuple[str, ...]


@dataclass(frozen=True)
class Announcement:
    session_id: str
    permit_id: str
    lead_action_id: str
    lead_beat: int
    fixed_beat: int | None


def init_schema(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS shared_groups (
            group_id TEXT PRIMARY KEY NOT NULL,
            station_id TEXT NOT NULL,
            policy TEXT NOT NULL CHECK (policy IN ('fixed', 'flexible'))
        );
        CREATE TABLE IF NOT EXISTS shared_members (
            session_id TEXT PRIMARY KEY NOT NULL REFERENCES response_sessions(session_id),
            group_id TEXT NOT NULL REFERENCES shared_groups(group_id)
        );
        CREATE INDEX IF NOT EXISTS shared_member_group ON shared_members(group_id);
        CREATE TABLE IF NOT EXISTS shared_announcements (
            session_id TEXT PRIMARY KEY NOT NULL REFERENCES response_sessions(session_id),
            permit_id TEXT NOT NULL,
            lead_action_id TEXT NOT NULL,
            lead_beat INTEGER NOT NULL,
            fixed_beat INTEGER
        );
    ''')


def require_session_pair(value) -> tuple[str, str]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError('session_ids must be an array of two distinct session ids')
    first, second = (require_id(item, 'session_ids') for item in value)
    if first == second:
        raise ValueError('session_ids must be an array of two distinct session ids')
    return first, second


def _load_group(connection, group_id) -> SharedGroup | None:
    row = connection.execute(
        'SELECT group_id, station_id, policy FROM shared_groups WHERE group_id = ?', (group_id,)
    ).fetchone()
    if row is None:
        return None
    members = tuple(
        item['session_id'] for item in connection.execute(
            'SELECT session_id FROM shared_members WHERE group_id = ? ORDER BY session_id',
            (group_id,))
    )
    return SharedGroup(row['group_id'], row['station_id'], row['policy'], members)


def find_group(connection, group_id) -> SharedGroup | None:
    return _load_group(connection, require_id(group_id, 'group_id'))


def get_group(connection, group_id) -> SharedGroup:
    group = find_group(connection, group_id)
    if group is None:
        raise KeyError('unknown shared group')
    return group


def membership(connection, session_id) -> SharedGroup | None:
    row = connection.execute(
        'SELECT group_id FROM shared_members WHERE session_id = ?', (session_id,)
    ).fetchone()
    return None if row is None else _load_group(connection, row['group_id'])


def establish_group(connection, group_id, pair) -> SharedGroup:
    group_id = require_id(group_id, 'group_id')
    first, second = pair
    if first.response_station != second.response_station:
        raise Conflict('sessions do not share one response station')
    if first.lead_station == second.lead_station:
        raise Conflict('sessions must lead from different stations')
    for session in pair:
        if membership(connection, session.session_id) is not None:
            raise Conflict('session already belongs to a shared group')
        if load_commitment(connection, session.session_id) is not None:
            raise Conflict('session already has an accepted permit')
        if read_bookings(connection, session.session_id, session.response_station):
            raise Conflict('session already has booked demonstrations')
        if read_progress(connection, session.session_id, session.response_station) != -1:
            raise Conflict('session has already advanced')
    connection.execute(
        'INSERT INTO shared_groups (group_id, station_id, policy) VALUES (?, ?, ?)',
        (group_id, first.response_station, POLICY))
    for session in pair:
        connection.execute(
            'INSERT INTO shared_members (session_id, group_id) VALUES (?, ?)',
            (session.session_id, group_id))
    return _load_group(connection, group_id)


def load_announcement(connection, session_id) -> Announcement | None:
    row = connection.execute(
        'SELECT * FROM shared_announcements WHERE session_id = ?', (session_id,)).fetchone()
    return None if row is None else Announcement(**dict(row))


def read_shared_clock(connection, group: SharedGroup) -> int:
    beats = {read_progress(connection, session_id, group.station_id) for session_id in group.members}
    if len(beats) != 1:
        raise Conflict('shared sessions disagree on the closed beat')
    return beats.pop()


def group_occupied_beats(connection, group: SharedGroup, *, after=-1) -> set[int]:
    occupied = set()
    for session_id in group.members:
        occupied |= read_occupied_beats(connection, session_id, group.station_id, after=after)
        announcement = load_announcement(connection, session_id)
        if (announcement is not None and announcement.fixed_beat is not None
                and announcement.fixed_beat > after):
            occupied.add(announcement.fixed_beat)
    return occupied


def member_commitments(connection, group: SharedGroup) -> dict:
    return {session_id: load_commitment(connection, session_id) for session_id in group.members}


def outstanding_choices(commitment, closed) -> tuple[int, ...]:
    if commitment is None or commitment.lead_beat is not None or commitment.response_beat is not None:
        return ()
    return tuple(candidate for candidate in commitment.candidates if candidate > closed)


def hard_windows(connection, group: SharedGroup, commitments) -> tuple[tuple[int, int], ...]:
    windows = []
    for session_id in group.members:
        commitment = commitments[session_id]
        if commitment is None or commitment.lead_beat is None or commitment.response_beat is not None:
            continue
        announcement = load_announcement(connection, session_id)
        if announcement is None or announcement.fixed_beat is None:
            windows.append(response_window(commitment.lead_beat))
    return tuple(windows)


def _assign(windows, index, used) -> bool:
    if index == len(windows):
        return True
    for beat in windows[index]:
        if beat not in used:
            used.add(beat)
            if _assign(windows, index + 1, used):
                return True
            used.discard(beat)
    return False


def windows_matchable(windows, occupied) -> bool:
    ordered = sorted(windows, key=lambda window: (window[1], window[0]))
    return _assign(ordered, 0, set(occupied))


def _choice_product(choices):
    if not choices:
        yield ()
        return
    first, rest = choices[0], choices[1:]
    for tail in _choice_product(rest):
        yield tail
        for candidate in first:
            yield (candidate,) + tail


def commitments_fulfillable(occupied, hard, choices) -> bool:
    for combo in _choice_product(choices):
        windows = list(hard) + [response_window(candidate) for candidate in combo]
        if not windows_matchable(windows, occupied):
            return False
    return True


def _response_realizable(beat, occupied, hard, other_choices) -> bool:
    reserved = set(occupied) | {beat}
    return any(
        windows_matchable([*hard, *(response_window(candidate) for candidate in combo)], reserved)
        for combo in _choice_product(other_choices)
    )


def group_quote(connection, group: SharedGroup, session_id, candidates) -> AdmissionResult:
    closed = read_progress(connection, session_id, group.station_id)
    occupied = group_occupied_beats(connection, group, after=closed)
    commitments = member_commitments(connection, group)
    hard = hard_windows(connection, group, commitments)
    other_choices = [
        outstanding_choices(commitments[member], closed)
        for member in group.members if member != session_id
    ]
    opportunities = []
    open_candidates = []
    for candidate in candidates:
        if candidate <= closed:
            opportunities.append(Opportunity(candidate, (), 'lead_beat_closed'))
            continue
        open_candidates.append(candidate)
        beats = tuple(
            beat for beat in response_window(candidate)
            if beat not in occupied and _response_realizable(beat, occupied, hard, other_choices)
        )
        opportunities.append(Opportunity(candidate, beats, None if beats else 'response_window_occupied'))
    viable = all(item.response_beats for item in opportunities) and commitments_fulfillable(
        occupied, hard, [tuple(open_candidates), *other_choices])
    return AdmissionResult('available' if viable else 'conflict', tuple(opportunities),
                           reason=None if viable else 'unavailable_candidate')


def announce_response(connection, session_id) -> None:
    group = membership(connection, session_id)
    if group is None:
        return
    commitment = load_commitment(connection, session_id)
    if commitment is None or commitment.lead_beat is None:
        return
    if load_announcement(connection, session_id) is not None:
        return
    fixed_beat = None
    if group.policy == 'fixed':
        closed = read_progress(connection, session_id, group.station_id)
        occupied = group_occupied_beats(connection, group, after=closed)
        fixed_beat = next((beat for beat in response_window(commitment.lead_beat)
                           if beat not in occupied), None)
        if fixed_beat is None:
            raise Conflict('no response beat remains for the confirmed lead')
    connection.execute('''
        INSERT INTO shared_announcements (session_id, permit_id, lead_action_id, lead_beat, fixed_beat)
        VALUES (?, ?, ?, ?, ?)
    ''', (session_id, commitment.permit_id, commitment.lead_action_id,
          commitment.lead_beat, fixed_beat))


def execute_shared_beat(connection, group: SharedGroup, beat) -> ResponseActual | None:
    for session_id in group.members:
        booking = demo_at(connection, session_id, group.station_id, beat)
        if booking is not None:
            return append_actual(connection, session_id, group.station_id, beat, 'demo',
                                 booking.demo_id)
    for session_id in group.members:
        commitment = load_commitment(connection, session_id)
        if commitment is None or commitment.lead_beat is None or commitment.response_beat is not None:
            continue
        announcement = load_announcement(connection, session_id)
        due = announcement.fixed_beat if announcement is not None else None
        if due is None and group.policy == 'flexible' and beat in response_window(commitment.lead_beat):
            due = beat
        if due != beat:
            continue
        actual = append_actual(connection, session_id, group.station_id, beat, 'response',
                               commitment.lead_action_id, commitment.permit_id)
        record_commitment_progress(connection, commitment, lead_action_id=commitment.lead_action_id,
                                   lead_beat=commitment.lead_beat, response_beat=beat)
        return actual
    return None


def commitment_view(connection, session_id) -> dict | None:
    commitment = load_commitment(connection, session_id)
    if commitment is None or commitment.lead_beat is None:
        return None
    announcement = load_announcement(connection, session_id)
    return {
        'permit_id': commitment.permit_id,
        'lead_action_id': commitment.lead_action_id,
        'window': list(response_window(commitment.lead_beat)),
        'fixed_beat': announcement.fixed_beat if announcement is not None else None,
    }
