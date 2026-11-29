# Background job foundation — planned 24 November

Implemented locally on 29 November 2026. This first slice only logs a synthetic
notification. It does not connect Ticket creation to a task, read the database,
send email, implement retries/idempotency or promise delivery recovery.

## Architecture

`opsdesk.jobs.config.JobSettings` reads explicit `OPSDESK_JOBS_` variables without
loading an env file. The broker host is required; port defaults to 6379 and queue
to `opsdesk.notifications.demo`. No default connection to an existing Redis is
made. This local broker has no password and must stay on its private network;
TLS/authentication and hosted configuration are outside this slice.

`jobs.app.create_celery` configures JSON-only messages, no result backend, bounded
transport waits and no automatic publication/startup retry. `jobs.tasks` registers
`opsdesk.notifications.simulate` per app. Its only argument is a positive synthetic
Ticket ID; it never establishes Ticket existence or authorization. Success logs
say `notification_simulated` and include task ID and worker PID, not email text.
`jobs.worker:app` is the explicit worker/producer entry point. API startup does
not import it or require broker configuration.

Compose runs `worker` from the same image as the API, as UID 10001. Its solo pool
executes one task at a time for this learning slice; this is not the final timeout
or concurrency design. The logging-only worker has no DB credentials or migration
dependency. Add migration gating before introducing DB-dependent task execution.

`broker` is a separate Redis instance on the internal `jobs` network, with no
published host port. A PING healthcheck gates worker startup. It uses a dedicated
`broker_data` volume, AOF with every-second fsync, and noeviction. This is a local
baseline, not proof against message loss, host disk failure or duplicate effects.
Memory capacity and crash/recovery behavior require later review and tests.
The existing cache/limiter Redis and PostgreSQL volumes remain unchanged.

## Repeat the bounded exercise

Use the repository root and existing local Compose configuration. Do not print
resolved configuration containing secrets. Check disk/Docker before building.

```bash
docker compose config --quiet
docker compose build worker
docker compose up -d --wait --wait-timeout 45 broker
docker compose stop worker

docker compose run -T --no-deps worker python -c 'from opsdesk.jobs.worker import app; from opsdesk.jobs.tasks import TASK_NAME; result = app.send_task(TASK_NAME, args=[101]); print("task_id:", result.id)'
docker compose exec -T broker redis-cli LLEN opsdesk.notifications.demo

docker compose up -d worker
docker compose logs --tail 40 worker
docker compose exec -T broker redis-cli LLEN opsdesk.notifications.demo
```

In an initially empty queue, expect 1 before worker startup. Wait for the matching
task ID in received, notification_simulated and succeeded logs, then expect 0.
Queue length alone is not proof of completion: a worker can already have reserved
the message. The returned task ID alone is not completion evidence either.

`compose run` creates a producer container that exits after sending; it is retained
because deletion needs separate permission. Do not repeatedly send unless you
intend to create more task messages. Existing queue contents must not be purged.

```bash
docker compose stop worker broker
```

Stop preserves containers and volumes. Do not use down -v, prune or flush commands.
A stopped worker leaves the broker running during the wait experiment; this does
not test broker restart persistence or worker-crash redelivery.

## Verification boundaries

`tests/test_jobs.py` covers required/validated broker targeting, JSON/no-results
configuration, safe synthetic ID handling and simulation logs. These direct task
execution tests are not a substitute for a real broker/worker test.
Actual local Compose evidence and counts are recorded separately in the learning
report; remote worker CI is planned for the later Week 20 CI slice.

References: [Celery first steps](https://docs.celeryq.dev/en/stable/getting-started/first-steps-with-celery.html),
[Celery configuration](https://docs.celeryq.dev/en/stable/userguide/configuration.html).
