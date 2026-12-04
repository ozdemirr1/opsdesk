from random import uniform

MAX_RETRIES = 3


class TemporaryNotificationError(Exception):
    """Only explicitly classified transient simulation failures are retried."""


class PermanentNotificationError(Exception):
    """Unchanged input cannot succeed by retrying."""


def retry_delay(retries_used: int) -> float:
    if type(retries_used) is not int or not 0 <= retries_used < MAX_RETRIES:
        raise ValueError("Retry budget exhausted or invalid")
    return uniform(0, min(4, 2**retries_used))
