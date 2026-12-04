"""Bounded publication; no work is marked published before broker acceptance."""

from dataclasses import dataclass
from uuid import UUID

MAX_ATTEMPTS = 3
LEASE_SECONDS = 30
MAX_BATCH = 10


@dataclass(frozen=True)
class DispatchClaim:
    event_id: UUID
    token: UUID
    attempt: int


@dataclass(frozen=True)
class ExhaustedClaim:
    event_id: UUID


class TemporaryPublishError(Exception):
    pass


class PermanentPublishError(Exception):
    pass


def dispatch_batch(store, publish, *, limit: int = MAX_BATCH) -> dict[str, int]:
    if type(limit) is not int or not 1 <= limit <= MAX_BATCH:
        raise ValueError("Batch limit must be between 1 and 10")
    counts = dict(published=0, pending=0, failed=0, lost=0)
    for _ in range(limit):
        claim = store.claim_next()
        if claim is None:
            break
        if isinstance(claim, ExhaustedClaim):
            counts["failed"] += 1
            continue
        try:
            publish(claim.event_id)
        except TemporaryPublishError:
            outcome = store.finish(claim, error_code="broker_unavailable")
        except PermanentPublishError:
            outcome = store.finish(claim, error_code="publish_error", retryable=False)
        else:
            outcome = store.finish(claim)
        # Unexpected exceptions propagate; retained claims expire, with bounded attempts.
        counts[outcome] += 1
    return counts
