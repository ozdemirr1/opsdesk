# OpsDesk

![OpsDesk — AI-Assisted Ticket Triage](docs/images/opsdesk-banner.jpg)

[![Backend CI](https://github.com/ozdemirr1/opsdesk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ozdemirr1/opsdesk/actions/workflows/ci.yml?query=branch%3Amain)
[![Frontend CI](https://github.com/ozdemirr1/opsdesk/actions/workflows/frontend-ci.yml/badge.svg?branch=main)](https://github.com/ozdemirr1/opsdesk/actions/workflows/frontend-ci.yml?query=branch%3Amain)
[![PostgreSQL CI](https://github.com/ozdemirr1/opsdesk/actions/workflows/postgresql-ci.yml/badge.svg?branch=main)](https://github.com/ozdemirr1/opsdesk/actions/workflows/postgresql-ci.yml?query=branch%3Amain)
[![Docker CI](https://github.com/ozdemirr1/opsdesk/actions/workflows/docker-ci.yml/badge.svg?branch=main)](https://github.com/ozdemirr1/opsdesk/actions/workflows/docker-ci.yml?query=branch%3Amain)
[![Redis CI](https://github.com/ozdemirr1/opsdesk/actions/workflows/redis-ci.yml/badge.svg?branch=main)](https://github.com/ozdemirr1/opsdesk/actions/workflows/redis-ci.yml?query=branch%3Amain)
[![Worker CI](https://github.com/ozdemirr1/opsdesk/actions/workflows/worker-ci.yml/badge.svg?branch=main)](https://github.com/ozdemirr1/opsdesk/actions/workflows/worker-ci.yml?query=branch%3Amain)

OpsDesk lets support teams manage tickets in separate workspaces. Customers can
follow their own requests. Staff can review the queue, add comments and adjust
priority. The backend can also propose a summary, category and priority for
review while leaving the ticket unchanged.

[Run locally](#quick-start) · [Architecture](#system-architecture) · [AI evaluation](#ai-integration-and-evaluation) · [Project status](docs/project-status.md)

## Key capabilities

- **Ticket management.** Search and filter tickets, page through conversations
  and change priority in a React and TypeScript dashboard.
- **Workspace isolation.** FastAPI checks organization membership, role and
  ticket visibility for each protected ticket operation.
- **AI suggestions.** A Python service validates structured OpenAI responses and
  stores pending suggestions in PostgreSQL. Staff can [request analysis and
  read job status](docs/ticket-suggestions.md#analysis-request-api) via HTTP.
  A [guarded delivery test](docs/background-jobs.md#analysis-delivery-test)
  runs the dispatcher, Redis and Celery with a fake provider. Normal workers
  leave analysis jobs queued.
  Dashboard controls and review actions are planned.
- **Reliable notifications.** Ticket creation and its notification event commit
  together. A Celery worker records one simulation result per event, even on redelivery.

### Ticket detail

<img src="docs/images/ticket-detail-2026-11-02.png" width="480" alt="OpsDesk ticket detail with an open ticket, high priority, a saved comment and the reply form">

Captured on 2 November 2026 with a synthetic account. This shows the manual
priority control and the comment that persisted after signing in again.

## System architecture

```mermaid
flowchart TB
    UI["React and TypeScript"] --> API["FastAPI"]
    API -->|Tickets, comments and outbox| DB[(PostgreSQL)]
    API -.->|Optional cache and rate limits| Cache[(Redis)]
    Dispatch["One-shot dispatcher"] -->|Claim events| DB
    Dispatch -->|Publish| Broker["Redis broker"]
    Broker --> Worker["Celery worker"]
    Worker -->|Notification simulation result| DB
    Worker -->|Test only, authorized ticket text| Fake["Fake provider adapter"]
    Fake -->|Validated proposal| Worker
    Worker -->|Test only, pending suggestion and completed job| DB
    AI["Synchronous suggestion service"] -->|Ticket title and description| Model["OpenAI Responses API"]
    Model -->|Structured output| Validation["Pydantic validation"]
    Validation -->|Access and freshness recheck| AI
    AI -->|Read ticket and save pending suggestion| DB
```

The UI uses the HTTP API. The notification worker and the synchronous AI
workflow run separately. The [relational diagram](docs/erd.md) shows how
tickets, suggestions and notification events share organization boundaries.

## AI integration and evaluation

The [suggestion workflow](src/opsdesk/tickets/suggestion_workflow.py) checks
staff access, snapshots the ticket and releases the database transaction
before calling the model. The [output contract](docs/ticket-suggestions.md)
requires a summary, category, priority, reason and human-review flag. Before
saving, the service checks authorization and ticket freshness again.
A refusal or an invalid response creates no suggestion. A valid proposal
starts as `pending`, even if the model reports no uncertainty.

### Would you mark the only agent on duty as urgent?

In case EN-005, the only support agent on the night shift could not sign in.
Off-duty colleagues still had access. The reference label was **high**.
Prompt V2 chose **urgent**. This was its only false alarm under that rubric.

On 25 December 2026, two prompts ran once each on the same 24 synthetic
development tickets (12 English, 12 Turkish) with `gpt-5.4-mini-2026-03-17`.
The six held-out cases were excluded.

| Metric | V1 · default | V2 · candidate |
| --- | ---: | ---: |
| Valid structured responses | 24/24 | 24/24 |
| Priority accuracy | 19/24 (79.17%) | 21/24 (87.50%) |
| Category accuracy | 23/24 (95.83%) | 22/24 (91.67%) |
| Human-review flag accuracy | 21/24 (87.50%) | 19/24 (79.17%) |
| Urgent recall | 5/6 (83.33%) | 6/6 (100%) |
| Urgent precision | 5/5 (100%) | 6/7 (85.71%) |

V2 caught one more urgent ticket, but made more category and review errors.
It also returned Spanish text for EN-005. V1 remains the default pending
further evaluation. These figures describe a single development run.

[Experiment and manual review](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/c9804c067c6437c34e890c280ee7457c2878138c/weekly-reports/week-22.md#live-development-comparison) · [Dataset](evals/ticket_summaries/v2.json) · [Comparison procedure](docs/ticket-suggestions.md#comparing-prompts-on-development-cases)

## Security and access control

- Passwords use Argon2id. The browser keeps the JWT in memory. Reloading
  requires sign-in again. Signing out clears the local session without
  revoking the token on the server.
- Organization roles live on memberships. The server checks object access
  independently of the controls visible in the dashboard. Composite foreign
  keys prevent cross-organization ticket and reviewer references.
- Optional [authentication rate limits](docs/auth-rate-limiting.md) and
  [statistics caching](docs/redis-cache.md) use Redis. Both default to off.

## Background jobs and reliability

The [transactional outbox](docs/background-jobs.md) keeps the intent to
notify in the same PostgreSQL transaction as the ticket. A manually invoked
dispatcher claims up to ten events, publishes outside the transaction and
uses leases to recover abandoned claims. If a message arrives twice, its
event ID prevents duplicate committed results. The worker simulates delivery
without sending email.

## Testing and continuous integration

The [six workflows on main](https://github.com/ozdemirr1/opsdesk/actions?query=branch%3Amain)
cover Python, React, the Docker build, PostgreSQL migrations and integration,
Redis, and a real Celery worker. The [ten suggestion scenarios](docs/ticket-suggestions.md#reproduce-the-suggestion-workflow)
use the real SDK, simulated HTTP responses and PostgreSQL. They check staff
access, pending writes, refusal, invalid output and rollback. All ten leave
the original ticket unchanged.

After [backend setup](docs/development.md), inspect the evaluation and run
the focused checks offline without an API key or a database.

```sh
.venv/bin/python scripts/check_summary_cases.py evals/ticket_summaries/v2.json
.venv/bin/python scripts/evaluate_suggestions.py
env -u OPENAI_API_KEY -u OPENAI_MODEL .venv/bin/python -m pytest -q \
  tests/test_ticket_suggestion.py tests/test_openai_suggestion_provider.py \
  tests/test_ticket_suggestion_service.py tests/test_suggestion_evaluation.py
```

Run destructive database tests only against the guarded, disposable
`opsdesk_product_test` target. See the [database test guide](docs/postgresql-ci.md).

## Quick start

For a fresh local stack, install Docker with Compose and follow the
[environment setup](docs/compose.md#run-and-inspect). Use the four
`COMPOSE_*` names in [.env.example](.env.example) with independent random
values in a private, ignored `.env`. Keep existing credentials and volumes intact.

```sh
docker compose config --quiet
docker compose build api
docker compose up -d --no-build --no-recreate
docker compose ps -a
curl --fail --silent --show-error http://127.0.0.1:8089/health/ready
```

Once the migration succeeds and the API is ready, open
[the local dashboard](http://127.0.0.1:8089). Register a test account,
create a workspace, select **New ticket**, add a comment, then sign in again
to verify persistence. This walkthrough needs no OpenAI key. Stop the stack
with `docker compose stop`.

## Implementation status and roadmap

The API exposes 13 business operations and two health checks. The latest
[checkpoint](docs/project-status.md) covers the backend AI workflow.

| Area | Available | Remaining |
| --- | --- | --- |
| Workspaces | Registration, login, organization creation and selection | Membership and ownership changes |
| Tickets | Create, read, search, filter, comment and update priority | Assignment and full status transitions |
| AI | Validated suggestions, scoped reads and test-only worker delivery | Live worker integration, review endpoints and staff decisions in the UI |
| Operations | Local Compose, migration gates and worker recovery checks | Dispatcher scheduling and hosted rollout checks |

## Current availability — 6 December 2026

The hosted preview homepage and readiness endpoint returned HTTP 404 on
6 December. See the [current project status](docs/project-status.md) for the
hosting follow-up and [GitHub Actions](https://github.com/ozdemirr1/opsdesk/actions?query=branch%3Amain)
for the latest checks on `main`.

## Technical documentation

- [Local Compose](docs/compose.md) · [Docker](docs/docker.md) · [Backend setup](docs/development.md) · [Frontend](frontend/README.md)
- [API contract](docs/api-contract.md) · [Access rules](docs/access-control.md) · [Ticket lifecycle](docs/ticket-lifecycle.md) · [Concurrency](docs/concurrency-contract.md)
- [Requirements](docs/requirements.md) · [Domain model](docs/domain-model.md) · [Relational model](docs/relational-model.md) · [ERD](docs/erd.md)
- [Standalone summary provider](docs/summary-provider.md) · [Structured suggestions](docs/ticket-suggestions.md) · [Background jobs](docs/background-jobs.md)
- [Release recovery](docs/release-recovery.md) · [Dated checkpoints](docs/project-status.md) · [Original scope](docs/issue-plan.md) · [Engineering notes](https://github.com/ozdemirr1/ai-backend-bootcamp)
