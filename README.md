# OpsDesk

OpsDesk is a support-ticket application built with Python, FastAPI, PostgreSQL,
React and TypeScript. The backend uses organization membership to separate tenant
data. I am building it as a backend-focused portfolio project, with practical
full-stack learning documented in my
[bootcamp repository](https://github.com/ozdemirr1/ai-backend-bootcamp).

## Current availability — 6 December 2026

The hosted preview homepage and readiness endpoint returned HTTP 404 on
6 December. Use the [local Compose setup](docs/compose.md) to run OpsDesk.
Month 5 development acceptance and all six CI workflows passed on the merged
source. See the [current project status](docs/project-status.md).

## Historical hosted preview — 2 November 2026

Verified on **2 November 2026** at runtime source `8a633d0`:
registration/login, workspace creation/selection, real Ticket creation/list/detail,
persisted comments, staff priority changes and logout/relogin work against FastAPI
and hosted PostgreSQL. Search/filter and reload were also checked on 29 October;
see the dated evidence rather than treating all checks as one fresh run.
FastAPI serves the React build and API from the same origin; Railway follows `main`.

Use a made-up email such as `your-name-demo@example.com` and a password used only
for this demo. Accounts may be reset; do not enter real customer/support data.
Tokens stay in memory, so reloading requires login again. Sign-out clears the
browser session; it is not server-side JWT revocation.

**Sign in to access your workspaces and Tickets.** A new workspace starts empty;
use New ticket to add a record. Search, status filters and pagination use the real
API. Agent/admin/owner priority controls depend on current role and Ticket state;
the server checks authorization independently. Assignment, status transitions,
membership administration and AI are not yet implemented.

![Live Ticket detail with persisted comment and priority, 2 November 2026](docs/images/ticket-detail-2026-11-02.png)

Actual browser capture of runtime `8a633d0`, using a synthetic account and a
UI-created Ticket after signing out and back in. This is an early learning
preview, not a production-readiness claim. Fixture Tickets are outside product
navigation.

## Implemented and planned

| Area | Implemented now | Remaining work |
| --- | --- | --- |
| Identity | Registration, Argon2id hashing, JWT login, current active User; browser forms and in-memory session | Bounded public-demo abuse controls and provider audit review |
| Organizations | Atomic creation with owner membership; scoped list/detail and protected selection UI | Membership/role/ownership mutations |
| Tickets | Tenant-safe creation, scoped reads/search/filter/pagination, creation modal and role-aware priority API/UI | Assignment and full status workflow |
| Comments | Authorized GET/POST, pagination, form/list, scope cleanup; hosted persistence verified | Editing/deletion are outside current scope |
| Docker and Compose | Multi-stage React/Python image, non-root runtime, migration-gated API/worker, isolated networks and persistent volumes | Hosted rollout and capacity review |
| Redis | Optional scoped statistics cache with post-commit generation invalidation, atomic authentication rate limits | Hosted configuration and capacity review |
| Background jobs | Atomic Ticket/outbox writes, bounded dispatcher, durable result deduplication and recovery tests | Dispatcher scheduling and hosted worker rollout |
| Quality and deployment | Backend, Frontend, Docker, PostgreSQL, Redis and Worker CI; restore and restart exercises | Restore hosted availability, verify hosted backups and operational controls |
| UI and AI | React/TypeScript, Tailwind, responsive sidebar/forms/table/detail, modal, success notice, keyboard and empty/loading/error states | Dependency maintenance and [planned staff-reviewed AI summaries, categories and priorities](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/3fe557d0f5bb47fa25d4a12b8dbd8c2aaba8701a/monthly-plans/month-06.en.md) |

The published source has **13 business endpoints** covering identity (3),
Organizations (3), Ticket creation/list/detail (3), comments (2), Ticket priority
(1) and scoped Ticket statistics (1), plus two health endpoints.


## Current verification

All six CI workflows passed on merge commit `9acca51` after
[PR #54](https://github.com/ozdemirr1/opsdesk/pull/54).
The 4 December acceptance rebuilt source `46a785d`, started a fresh Compose
environment, created a Ticket and observed its durable worker result. The same
result survived restart. A failed migration prevented API and worker startup.
See the [Month 5 report](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/monthly-reports/month-05.md).

## Historical verification — November release

Separate test groups and environments; these are not a combined test total:

| Check | Result | Evidence date |
| --- | --- | --- |
| Frontend | 356 tests / 17 files; build/lint passed | 1 November release CI |
| Backend non-integration | 740 passed; Ruff passed | 1 November release CI |
| PostgreSQL data integration | 281 passed on guarded `opsdesk_product_test` | 2 November |
| Guarded schema/migration suite | 5 passed; Alembic check found no drift | 2 November |
| Recovery rehearsal | Synthetic rows and sequence values matched after dump/restore; prior runtime read succeeded | 2 November |

At that release checkpoint, source/test/hosted schema was `84c2f9a17d60`.
Current source and isolated test head is `b82026d00102` (4 December); this does
not claim a hosted migration. Hosted comment privileges were
repaired with narrow grants and rechecked; readiness alone did not detect their
absence. The last verified development schema remains `31be9023cfb2`.
Read the [recovery record and boundaries](docs/release-recovery.md),
[project status](docs/project-status.md), and
[Month 04 review](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/monthly-reports/month-04.md).

The scoped UI and integration are delivered. Broader demo exposure remains gated
on abuse controls, provider audit review and hosted backup evidence. The 2 November
npm audit reported 16 development-tool findings (14 moderate, 2 high);
`npm audit --omit=dev` reported zero. This does not clear build-tool risk or
certify the Python dependencies. No automatic dependency upgrades were applied.

## Run locally and explore the design

- [Backend setup, configuration, database targets and test commands](docs/development.md)
- [Docker image and local verification](docs/docker.md)
- [Local Compose setup and read-only acceptance](docs/compose.md)
- [PostgreSQL CI architecture and safety](docs/postgresql-ci.md)
- [Frontend setup, architecture and browser checks](frontend/README.md)
- [Requirements](docs/requirements.md), [domain model](docs/domain-model.md),
  [relational model](docs/relational-model.md) and [ERD](docs/erd.md)
- [API contract](docs/api-contract.md), [access rules](docs/access-control.md),
  [Ticket lifecycle](docs/ticket-lifecycle.md) and [concurrency contract](docs/concurrency-contract.md)
- [Published backlog and original scope](docs/issue-plan.md)
- [Week 16 integration/UI plan](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/weekly-reports/week-16-plan.md)

Local product databases are `opsdesk_product_dev` and `opsdesk_product_test`.
The older bootcamp databases `opsdesk_dev` / `opsdesk_test` are separate learning
artifacts. Never run destructive tests against development or the hosted demo.

Organization/Ticket HTTP adapters validate responses at runtime and serve the
protected workspace screens. The protected workspace flow shipped in PR #47; creation, comments and priority
shipped in PR #49 and passed the 2 November hosted persistence check. See
[project status](docs/project-status.md) for dated evidence and remaining gates.

The [Docker guide](docs/docker.md) records image build and failure diagnosis.
The [statistics contract](docs/api-contract.md#week-19-scoped-ticket-statistics-17-november-2026)
defines the authorized Ticket counts. Optional cache-aside uses post-commit
generation invalidation to keep delayed fills on their original generation.
See [Redis cache behavior](docs/redis-cache.md) for freshness and failure limits.

Authentication rate limiting is available as a default-disabled opt-in.
See [the limiter contract](docs/auth-rate-limiting.md) for thresholds, proxy
trust and fail-closed behavior. Hosted enablement remains an operational task.

## Background job learning foundation

The local [Celery/Compose guide](docs/background-jobs.md) describes the separate
broker and worker, a manual notification simulation, and its verification limits.
Ticket creation now stores its notification event in the same DB transaction.
An opt-in local failure lab now
exercises bounded retry and prefork time limits. Persisted event IDs now enforce
one committed PostgreSQL simulation result under duplicate/concurrent delivery.
The worker waits for migrations. An explicit one-shot dispatcher now publishes up
to ten eligible events, using expiring claims, bounded attempts and inspected
replay. It is not a scheduled daemon; no hosted worker or dispatcher is enabled.

Worker CI exercises the Ticket API, a Redis broker and a separate Celery worker
on a guarded PostgreSQL test database. Download the seven-day
`worker-smoke-report` Actions artifact for the stage, step outcomes and
request/event/task trace. A second synthetic Ticket checks the completion
timeout with its queue left without a consumer.
