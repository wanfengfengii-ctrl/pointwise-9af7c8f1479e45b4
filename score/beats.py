MAX_BEAT = 2**63 - 1


def require_beat(value) -> int:
    if type(value) is not int or not 0 <= value <= MAX_BEAT:
        raise ValueError('beat must be a nonnegative SQLite integer')
    return value


def _normalize(values):
    if not isinstance(values, (list, tuple)):
        raise ValueError('beat list must be an array')
    return tuple(sorted({require_beat(value) for value in values}))


def normalize_candidates(values) -> tuple[int, ...]:
    beats = _normalize(values)
    if not beats:
        raise ValueError('at least one candidate lead beat is required')
    response_window(beats[-1])
    return beats


def normalize_demo_plan(values) -> tuple[int, ...]:
    return _normalize(values)


def response_window(lead_beat: int) -> tuple[int, int]:
    lead_beat = require_beat(lead_beat)
    if lead_beat > MAX_BEAT - 2:
        raise ValueError('lead beat must leave room for its response window')
    return lead_beat + 1, lead_beat + 2
