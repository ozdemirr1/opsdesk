# Background jobs

## Analysis delivery test

Use an empty, disposable `opsdesk_product_test` database with the
[guarded test settings](development.md#database-configuration-and-test-execution)
and a separate disposable Redis broker on loopback. The data suite clears
test rows. Run one suite at a time. Set `TEST_BROKER_PORT` to that broker's
published port.

```sh
OPSDESK_RUN_ANALYSIS_DELIVERY=1 \
OPSDESK_JOBS_BROKER_HOST=127.0.0.1 \
OPSDESK_JOBS_BROKER_PORT="${TEST_BROKER_PORT:?set an isolated Redis port}" \
PYTEST_ADDOPTS="-s -k test_analysis_delivery" \
.venv/bin/python scripts/ci/run_postgresql.py data
```

The [test](../tests/integration/test_analysis_delivery.py) creates two jobs
through FastAPI, invokes the one-shot dispatcher with `--analysis` and
inspects the Redis messages on a unique queue. Each task has one argument,
the job UUID. After one membership is disabled, a separate Celery worker
consumes both jobs. The subprocesses use `OPSDESK_ENVIRONMENT=test` and
`OPSDESK_JOBS_ENABLE_ANALYSIS_SIMULATION=1`. The fake provider logs a task ID
per invocation and needs no API key. The normal worker omits this task.

| Access at execution | Outbox | Job | Fake calls | Pending suggestions |
| --- | --- | --- | ---: | ---: |
| Active staff member | published | completed | 1 | 1 |
| Membership removed while queued | published | failed / access_denied | 0 | 0 |

The dispatcher records broker acceptance as `published`. It shares bounded
leases and publication attempts with notifications. Terminal publication
failure only marks a still-queued job as failed. Broker acceptance alone
cannot confirm execution. The [worker transactions](ticket-suggestions.md#analysis-worker-transactions)
protect the result if access changes after the provider call starts.
No scheduled dispatcher or paid analysis worker is enabled here.

## Historical foundation — planned 24 November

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

Compose runs `worker` from the same image as the API, as UID 10001. The initial solo pool was replaced on 30 November by Linux prefork with
concurrency 1, so task execution runs in a replaceable child process and supports
soft/hard time limits. Originally the logging-only worker had no DB credentials
or migration dependency. The planned 26 November increment below adds both.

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

## Planned 25 November — bounded retry and execution limits

Added on 30 November. The ordinary notification task still only validates a
synthetic ID and logs; it has no external dependency to retry. Synthetic failures
are registered separately as `opsdesk.lab.notification_failure` only when
`OPSDESK_JOBS_ENABLE_LAB_TASKS=true`. Production environment rejects this opt-in.
Compose leaves it off by default. There is no API route exposing the lab.

`TemporaryNotificationError` alone triggers up to three retries (four attempts).
Exponential caps are 1, 2 and 4 seconds; full jitter selects a delay from zero to
that cap. Real worker tests assert counts/outcomes, not a particular random delay.
The same task ID correlates retry messages. Permanent/unknown scenarios and soft
limit exceptions are not retried. Exhaustion logs `lab_exhausted` and raises the
original temporary error. With no result backend, failure is observable in logs,
not a persisted failed-job record. Durable outcomes are the next learning slice.

The broker connection/socket wait is 3 seconds. Normal tasks have a 5-second soft
and 10-second hard limit. Lab tasks override those to 2/4 seconds for a short
controlled experiment. These per-execution limits exclude queue wait and retry
countdowns; they are not an end-to-end deadline. Prefork in the Linux container
supports these limits; the previous solo demo did not establish time-limit support.
A soft limit raises an exception inside the child; a hard limit kills that child.
Use operation-specific I/O timeouts first. Hard termination is a last boundary and
cannot guarantee cleanup or rollback of external side effects.

The deliberately blocking scenarios exist only in the lab module. `soft_timeout`
propagates the soft-limit exception. `hard_timeout` deliberately ignores it so the
hard limit can be observed; ordinary application tasks must not copy this pattern.
Early acknowledgement remains unchanged: these experiments do not claim lost-work
recovery, idempotency or automatic redelivery after termination. CI job timeout is
a separate whole-job bound; real worker CI remains later Week 20 work.

### Repeat only the isolated synthetic scenarios

After building the worker image, start the broker and launch a dedicated lab worker
with a unique queue (existing Compose configuration is required):

```bash
docker compose up -d --wait --wait-timeout 45 broker
lab_worker="week20-retry-$(date +%s)"
lab_queue="$lab_worker"
docker compose run -d --no-deps --name "$lab_worker" \
  -e OPSDESK_JOBS_ENABLE_LAB_TASKS=true \
  -e OPSDESK_JOBS_QUEUE="$lab_queue" worker
docker logs --tail 30 "$lab_worker"
```

Wait for the worker's ready line. Send one scenario at a time, preserving the task
ID and inspecting its terminal log before sending another:

```bash
docker exec "$lab_worker" python -c 'from opsdesk.jobs.worker import app; from opsdesk.jobs.lab_tasks import LAB_TASK; print(app.send_task(LAB_TASK, args=["eventual_success"]).id)'
docker logs --tail 80 "$lab_worker"
```

Scenarios: eventual_success (3 attempts, 2 retries), permanent (1/0), exhausted
(4/3), soft_timeout (1/0) and hard_timeout (1/0). After the hard-limit evidence,
send eventual_success again to verify replacement-child progress. Do not use
queue length alone as success evidence. This worker has no DB access or email
side effects. Stop without deleting resources:

```bash
docker stop --time 20 "$lab_worker"
docker compose stop broker
```

References: [Celery retry](https://docs.celeryq.dev/en/stable/userguide/tasks.html#retrying),
[worker time limits](https://docs.celeryq.dev/en/stable/userguide/workers.html#time-limits).


## Durable simulation — planned 26 November, implemented 3 December 2026

The new `opsdesk.notifications.process_event` task accepts only a UUID event ID.
It does not accept Ticket text, recipient addresses, organization IDs or secrets.
The original `simulate` task remains a synthetic logging laboratory; its logs do
not imply durable outcomes. Use `process_event` for the durable path.

Alembic revision `a72026d00101` adds:

- `notification_events`: UUID primary key, organization/Ticket composite foreign
  key and creation timestamp. Reusing an event identity cannot insert different
  work; a Ticket from another organization is rejected by PostgreSQL.
- `notification_results`: event ID primary/foreign key and completion timestamp.
  The row itself is the completed simulation outcome; there is no separate marker
  that could commit before its effect. No real email is sent.

The worker reads the persisted event joined to its Ticket, then executes
`INSERT ... ON CONFLICT (event_id) DO NOTHING RETURNING event_id` in one explicit
transaction. PostgreSQL arbitrates concurrent inserts. The successful insert
returns true; a duplicate returns false without changing the completion time.
An unknown event is a permanent error. Invalid UUIDs fail before DB access.
Rollback leaves no result, so a later invocation can complete the event.

Engines and sessions are created inside the child task process and disposed after
execution, avoiding prefork connection sharing. Logging happens after commit.
A crash after commit can suppress the first log; replay then logs a duplicate.
One durable row is guaranteed, not exactly one log or external email delivery.
Distinct Celery task IDs can represent the same logical event; retain the same
event ID when deliberately replaying. HTTP Ticket creation is not deduplicated.
The task currently has no automatic retry: failed work must be explicitly replayed
with its original event identity. Bounded dispatch/recovery is later work.

### Compose runtime change

Worker joins the private data network and requires successful `migrate` completion
as well as a healthy broker. It receives the existing application DB role/password,
not the schema owner's migration credentials. The reviewed grants add SELECT on
events and SELECT/INSERT on results. The existing shared application role still
has API runtime privileges; a separate worker-only Compose role is not claimed.
No event INSERT/UPDATE grant is added to that role in this slice.

Starting `worker` through Compose now also starts its DB/migration dependencies.
`--no-deps` deliberately bypasses that gate and is suitable only for the old
logging producer or an already prepared test environment. Do not treat DB health
as schema readiness. Never run test cleanup against the Compose development DB.

### Verification — 3 December

- 891 non-integration tests passed; Ruff and formatting passed.
- Five schema-cycle tests passed, including downgrade/upgrade and no Alembic drift.
- Guarded PostgreSQL data suite: 295 passed; ten Redis-only cases skipped here.
  All seven durable-result integration tests ran: sequential/concurrent duplicate,
  independent events/tenants, rollback, unknown event and database constraints.
- Shared Docker image built successfully. A real Linux prefork worker with two
  children consumed eight messages for one persisted event, then was stopped and
  restarted and consumed a ninth message with a new task ID. One result and eight
  duplicate logs were observed. This used a fresh isolated `opsdesk_product_test`
  and a restricted role with only required SELECT/INSERT privileges.
- Containers were stopped and retained. No development or hosted records changed.

The local real-worker check is separate from CI's PostgreSQL/unit coverage. A
repeatable real-worker CI workflow remains the planned 29 November task. This
slice does not integrate Ticket creation, publish an outbox event or guarantee
recovery of lost broker messages. The planned 27 November slice adds atomic
Ticket/event creation and examines the commit/publish gap.


## Atomic Ticket/event creation — planned 27 November, implemented 4 December

`SqlAlchemyTicketRepository.create` now stages a Ticket and a new UUID notification
event in the same request-scoped Session. The first flush obtains the Ticket ID;
the second validates the event INSERT. Neither flush commits. The existing
`TicketCreationService` owns the single commit and rolls back any failure. Event
organization/Ticket values come from the authorized persisted Ticket, never from
client-supplied event identity. The HTTP response remains the existing Ticket
projection and does not expose an internal job handle or claim email delivery.

No new migration is required: revision `a72026d00101` already created the event
and result tables. Compose's reviewed runtime grants now include INSERT on
`notification_events`; no UPDATE, DELETE or schema privileges are added. A future
hosted rollout must verify the event table and the runtime INSERT grant before
accepting Ticket writes. This change does not deploy or grant hosted privileges.

### Commit/publish boundary

The Ticket path makes no broker call. Redis can be unavailable without preventing
Ticket/event persistence. The committed event is the durable work intent (outbox),
not proof of publication or completion. A failure during event insertion prevents
the Ticket transaction from committing. Transaction rollback cannot undo an
already successful commit; ambiguous HTTP responses remain a separate concern.
Two repeated valid POST requests still create two Tickets and two distinct events.
Task idempotency does not provide HTTP idempotency.

The original logging lab task is separate. To process a persisted intent manually,
send `opsdesk.notifications.process_event` with its existing event UUID; do not
create a fresh event just to retry delivery. The worker's one-result-per-event
constraint remains the duplicate protection. Do not start a dispatcher implicitly.

### Bounded dispatcher contract for the next slice

No publication-state columns or dispatcher are implemented by this increment.
All events created by this Ticket path are awaiting automatic dispatch. Absence
of a result alone must not be interpreted as proof that an event was never
published: workers may be delayed or fail after broker acceptance.

The planned 28 November implementation must persist and test these distinctions:

- Pending means durable intent is eligible for dispatch.
- A time-bounded claim prevents simultaneous dispatchers from intentionally taking
  the same work; abandoned claims need explicit recovery.
- Published records broker acceptance, not worker completion. Record publication
  after sending; a crash between send and record may cause duplicate delivery.
- Exhausted/failed dispatch remains visible and requires a bounded replay policy.
- Completed is established by the durable simulation result, not queue length,
  task ID creation or the publication marker.

Batch size, attempts, delays and claim expiry must be chosen and verified before
implementing dispatch. The database cannot atomically commit a Redis publish;
recovery relies on retained intent plus idempotent processing, not exactly-once
external delivery. Real email, AI tasks and HTTP idempotency remain outside scope.


Local verification for this increment: 891 non-integration tests passed; five
schema and 298 guarded PostgreSQL data tests passed (ten Redis-only cases skipped
in that DB run). Ruff/format passed. Event INSERT unique-constraint failure after
Ticket flush rolled the new Ticket back while preserving existing work. Successful
HTTP creation stored a matching event, commit failure/denial/invalid input stored
none, and manual processing retained the one-result-per-event guarantee. Remote
CI for this increment is pending publication; no hosted rollout is claimed.


## Bounded dispatcher — planned 28 November, implemented 4 December

Revision `b82026d00102` adds dispatch_state, attempts, total_attempts, replay_count,
next_attempt_at, claim_token, lease_until, published_at and a sanitized
last_error_code to notification_events. Constraints enforce allowed states,
attempt budgets and consistent claim/publication metadata. Due/lease indexes
support selection. Existing events/results survive upgrade and downgrade.
Existing events initialize as pending, including previously manually processed
ones; their historical publication is unknown. Republishing them is safe for
this idempotent simulation, not a promise for arbitrary external side effects.

### State and time contract

- A run handles at most ten candidates and exits; a smaller --limit is allowed.
- Each event is claimed immediately before its own publish, not leased as a batch.
- PostgreSQL FOR UPDATE SKIP LOCKED skips rows claimed by simultaneous selectors.
  The short transaction commits the new random token, a thirty-second lease and
  incremented attempt counters before any broker IO occurs.
- Pending work is eligible after next_attempt_at. An expired claimed event can
  be reclaimed with a new token. Crashed attempts consume the same budget.
- A temporary publish failure returns to pending after five seconds on attempt
  one and ten seconds on attempt two. The third failure remains failed.
  Recognized permanent publication/configuration errors fail immediately.
- An expired third claim becomes failed with lease_expired; it is not sent again
  automatically. A claim can expire before any actual send, so the budget counts
  claimed dispatch attempts, not proven broker acceptances.
- finish uses event ID, claim token, attempt number, claimed state and lease expiry
  as conditional update predicates. A stale caller gets lost and cannot overwrite
  a replacement claim. This fencing does not prevent a delayed broker send itself.
- Published is recorded only after send returns successfully. It does not prove
  worker completion or permanent broker storage. A process can stop between send
  and record; later dispatch may duplicate the message. The result's event primary
  key continues to enforce one durable simulation outcome.

Database time controls due/lease comparisons. Claim/update SQL has two-second
lock and three-second statement limits. The publisher disables automatic send
retry and connects with max_retries=0; configured socket waits remain bounded.
A thirty-second lease is not a hard wall-clock limit on every external operation.
Unexpected errors retain the claim for bounded expiry recovery and fail the CLI
without printing raw exception/connection details.

### Explicit operation

This is a manually invoked one-shot process, not a scheduler or an automatic API
side effect. Use the current source image and apply the migration/runtime grants
before running it. The existing shared Compose application role receives UPDATE
only on dispatch lifecycle columns; event identity, organization and Ticket IDs
are not granted UPDATE. No schema or DELETE permission is added.

After preparing the local Compose configuration:

```bash
docker compose config --quiet
docker compose build worker
docker compose up -d worker
docker compose exec -T worker python -m opsdesk.jobs.dispatcher --limit 10
docker compose exec -T worker python -m opsdesk.jobs.dispatcher --list-failed --limit 10
```

worker startup is gated by migration success and broker health. Each invocation
prints bounded counts: published, pending, failed and lost. Nonzero pending/failed/
lost returns exit 1; fatal errors also return 1. Exit 0 means this invocation had
no such outcomes, not that every event in the database has completed. With no
eligible rows it exits normally without waiting for future due times.

Use a real inspected UUID in place of EVENT_UUID:

```bash
docker compose exec -T worker python -m opsdesk.jobs.dispatcher --status-event EVENT_UUID
docker compose exec -T worker python -m opsdesk.jobs.dispatcher --replay-event EVENT_UUID --expected-replay-count 0
```

Status includes dispatch state, counts, due/lease/publication times, sanitized
error code and a separate completed flag. Replay is explicit: inspect an
incomplete failed or published event first and pass its current replay_count.
It resets only that event to pending, starts a fresh three-attempt cycle, retains
total_attempts and increments replay_count. No event, result or queue is deleted.
Completed, pending and claimed events are rejected, as is a stale replay count.
A concurrent worker may still finish during operator replay; duplicate protection
continues to apply. Never generate a fresh event ID just to resend old work.

For an already migrated DB when the worker is stopped, status/list/replay can be
run with `docker compose run -T --no-deps worker python -m opsdesk.jobs.dispatcher`
and the chosen action arguments. These actions do not instantiate a broker client.
This deliberately bypasses dependency startup and retains the one-off container;
it is not a substitute for migration readiness. No cleanup/deletion is implicit.

### Local evidence and limits

- 911 non-integration tests passed; Ruff and formatting passed.
- Six guarded schema tests passed, including an existing event/result preserved
  through the new migration's predecessor cycle; Alembic found no schema drift.
- 314 PostgreSQL data tests passed, with ten Redis-only cases skipped in that run.
  Tests cover simultaneous claims, skipping locked rows, stale token rejection,
  expiry/exhaustion, retry spacing, explicit replay, failed listing, batch limits,
  invalid states and the publish/record gap with one durable result.
- A real isolated Redis/Celery run observed broker outage failure in 1.95 seconds
  with retained work. After broker recovery the event was published but incomplete
  until a worker started. Another producer exited immediately after actual publish;
  its claim remained. The worker restarted, the real thirty-second lease elapsed,
  and redispatch produced a duplicate log with no second durable result.
- Completed-event replay was rejected. Restricted runtime grants allowed the
  experiment without schema-owner privileges. All test DB work used a fresh
  guarded opsdesk_product_test instance; no development or hosted data changed.

To limit local disk use, the real-worker run used the existing application image
with the current source mounted read-only and PYTHONPATH pointing at it. This is
source-level runtime evidence, not a rebuilt-image check. Containers were stopped
and retained. Final image build/remote CI awaits publication. Dedicated real-worker
CI remains the planned 29 November slice.

Published-but-incomplete events are never automatically declared lost merely
because a result is absent. Inspect worker/broker state before explicit replay.
No durable broker crash guarantee, exactly-once external email, task-crash automatic
redelivery or autonomous scheduled dispatch is claimed by these experiments.
