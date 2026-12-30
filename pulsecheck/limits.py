import os


HARD_MAX_VIRTUAL_USERS = 50
HARD_MAX_DURATION_SECONDS = 300
MIN_THINK_TIME_MS = 100
MAX_THINK_TIME_MS = 10_000
DEFAULT_THINK_TIME_MS = 1_000
MAX_LOAD_STAGES = 10


def configured_limit(name: str, default: int, hard_maximum: int) -> int:
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError as error:
        raise ValueError(
            f"{name} must be an integer between 1 and {hard_maximum}."
        ) from error
    if not 1 <= value <= hard_maximum:
        raise ValueError(
            f"{name} must be an integer between 1 and {hard_maximum}."
        )
    return value
