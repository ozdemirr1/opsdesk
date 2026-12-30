"""Explicit one-shot dispatcher and operator inspection/replay commands."""

import argparse
import json

from opsdesk.db.config import DatabaseSettings
from opsdesk.db.connection import create_database_engine
from opsdesk.db.repositories.notification_dispatch import NotificationDispatchStore
from opsdesk.db.session import create_session_factory
from opsdesk.jobs.dispatch import dispatch_batch
from opsdesk.jobs.notifications import parse_event_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--analysis", action="store_true")
    action.add_argument("--list-failed", action="store_true")
    action.add_argument("--status-event", type=parse_event_id)
    action.add_argument("--replay-event", type=parse_event_id)
    parser.add_argument("--expected-replay-count", type=int)
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=10)
    args = parser.parse_args()
    if (args.replay_event is not None) != (args.expected_replay_count is not None):
        parser.error(
            "Replay requires --replay-event and --expected-replay-count together"
        )
    engine = None
    app = None
    try:
        if args.analysis:
            from opsdesk.db.repositories.analysis_dispatch import AnalysisDispatchStore
            from opsdesk.jobs.analysis_simulation import simulation_engine

            engine = simulation_engine()
            store = AnalysisDispatchStore(create_session_factory(engine))
        else:
            engine = create_database_engine(DatabaseSettings())
            store = NotificationDispatchStore(create_session_factory(engine))
        if args.list_failed:
            print(json.dumps(store.list_failed(limit=args.limit)))
        elif args.status_event:
            print(json.dumps(store.status(args.status_event)))
        elif args.replay_event:
            store.replay(
                args.replay_event, expected_replay_count=args.expected_replay_count
            )
            print(json.dumps(store.status(args.replay_event)))
        else:
            from opsdesk.jobs.app import create_celery
            from opsdesk.jobs.config import JobSettings
            from opsdesk.jobs.publisher import (
                CeleryAnalysisPublisher,
                CeleryNotificationPublisher,
            )

            app = create_celery(JobSettings())
            publisher = (
                CeleryAnalysisPublisher
                if args.analysis
                else CeleryNotificationPublisher
            )
            counts = dispatch_batch(store, publisher(app), limit=args.limit)
            print(json.dumps(counts))
            if counts["pending"] or counts["failed"] or counts["lost"]:
                return 1
        return 0
    except Exception:
        print(
            "Dispatcher operation failed; details withheld. Inspect event status and configuration."
        )
        return 1
    finally:
        if app is not None:
            app.close()
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
