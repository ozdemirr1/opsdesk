# OpsDesk

OpsDesk is a support-ticket application built with Python, FastAPI, PostgreSQL,
React and TypeScript. The backend uses organization membership to separate tenant
data. I am building it as a backend-focused portfolio project, with practical
full-stack learning documented in my
[bootcamp repository](https://github.com/ozdemirr1/ai-backend-bootcamp).

## Current availability — 6 December 2026

The hosted preview homepage and readiness endpoint returned HTTP 404 on
6 December. See the [current project status](docs/project-status.md) for the
hosting follow-up and [GitHub Actions](https://github.com/ozdemirr1/opsdesk/actions?query=branch%3Amain)
for the latest checks on `main`.

## Try OpsDesk locally

Follow the [local Compose setup](docs/compose.md), then open
`http://127.0.0.1:8089`. Register with a made-up email and a demo-only password,
or sign in with an existing local account. Create or select a workspace, then
choose **New ticket** to add a sample Ticket with made-up data. You can search, filter by status
and page through Tickets. Agents, admins and owners can change priority when
the Ticket state allows it. The backend checks each request.

The browser keeps the access token in memory. Reloading requires another login.
Signing out clears the browser session without revoking the JWT on the server.

## Historical hosted preview — 2 November 2026

Verified on **2 November 2026** at runtime source `8a633d0`:
registration/login, workspace creation/selection, real Ticket creation/list/detail,
persisted comments, staff priority changes and logout/relogin work against FastAPI
and hosted PostgreSQL. Search/filter and reload were also checked on 29 October;
see the dated evidence rather than treating all checks as one fresh run.
At that checkpoint, FastAPI served the React build and API from the same origin
on Railway.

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
| UI and AI | React/TypeScript, Tailwind, responsive sidebar/forms/table/detail, modal, success notice, keyboard and empty/loading/error states | Dependency maintenance and [planned staff-reviewed AI summaries, categories and priorities](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/cd1675d9f866c00c44ab4524120732922616ed3b/monthly-plans/month-06.md) |

The published source has **13 business endpoints** covering identity (3),
Organizations (3), Ticket creation/list/detail (3), comments (2), Ticket priority
(1) and scoped Ticket statistics (1), plus two health endpoints.

## Ticket summary provider

The backend summary service accepts ticket text and delegates to a provider.
The Responses API adapter requests one Turkish sentence grounded in the ticket,
caps output at 64 tokens and rejects incomplete or blank responses.
The real provider reads `OPENAI_API_KEY` and `OPENAI_MODEL` from the server
environment when its context manager opens. Test the service and SDK request
locally with a fake provider and an in-memory HTTP transport:

```sh
env -u OPENAI_API_KEY -u OPENAI_MODEL uv run --locked pytest -q tests/test_ticket_summary_service.py tests/test_openai_summary_provider.py
```

For each service invocation, a provider 503 triggers one retry after 250 ms.
The provider factory disables SDK retries. Read timeouts and exhausted quota
end the attempt immediately. Summary exceptions expose a fixed `user_message`
for presentation while retaining the SDK exception as their cause.

For a single paid measurement on the fixed synthetic ticket, set the server-side
API key and `OPENAI_MODEL=gpt-5.4-mini` in the same shell, then run
`.venv/bin/python scripts/measure_ticket_summary.py`. The script uses a
20-second SDK timeout and zero retries. It prints a local JSON measurement
followed by the accepted summary on success. Missing usage stays null.
The case ID stays in the local record. This measurement makes one attempt even
on a 503. Failure messages go to standard error and measurement JSON goes to
standard output.

The [v1 summary cases](evals/ticket_summaries/v1.json) contain eight synthetic
development tickets in English and Turkish. Each fact includes a quotation
from the ticket. Run `.venv/bin/python scripts/check_summary_cases.py` to
validate the fields, unique case IDs and source quotations. Pass a JSON path
to check another version. Review candidate summaries by hand for changes in
scope, attribution, outcome and cause.

The [v2 evaluation dataset](evals/ticket_summaries/v2.json) preserves the
eight original examples. It contains 24 development cases and six held-out
cases across six scenario groups. Validate the file and inspect the comparison
IDs offline with the following commands.

```sh
.venv/bin/python scripts/check_summary_cases.py evals/ticket_summaries/v2.json
.venv/bin/python scripts/check_summary_cases.py --v2-development-ids
```

Use `load_v2_development_cases()` for prompt comparisons. It verifies both
sets of IDs before returning the 24 development cases. Send only the ticket
text as case input. Keep expected labels and evidence for scoring. Reserve
the six held-out cases for a separate final evaluation.
Preview the [prompt comparison](docs/ticket-suggestions.md#comparing-prompts-on-development-cases)
offline with `.venv/bin/python scripts/evaluate_suggestions.py`.

## Structured ticket suggestions

The [v1 contract](docs/ticket-suggestions.md) defines five required fields,
four categories and the review policy. The suggestion provider uses the
Responses API with `TicketSuggestion` as its Pydantic output schema.
The adapter checks completion and refusal before validating JSON. The
[response handling guide](docs/ticket-suggestions.md#response-handling)
lists the four error types and the manual review path. Run the validation
and SDK request tests with an in-memory HTTP transport:

```sh
env -u OPENAI_API_KEY -u OPENAI_MODEL uv run --locked pytest -q tests/test_ticket_suggestion.py tests/test_openai_suggestion_provider.py
```

The [suggestion table](docs/ticket-suggestions.md#postgresql-storage) enforces
organization-scoped ticket and reviewer references, one suggestion per job
and consistent review metadata. The [suggestion service](docs/ticket-suggestions.md#saving-and-reading-a-suggestion)
rechecks staff access and ticket freshness before saving a pending suggestion.
It leaves the ticket's priority unchanged. The [integration demo](docs/ticket-suggestions.md#reproduce-the-suggestion-workflow)
uses a simulated HTTP provider and the guarded PostgreSQL test database to
verify successful writes, denial before model access, refusal and rollback.

## Month 5 acceptance — 4 December 2026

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
Source and isolated test head advanced to `b82026d00102` on 4 December
and `c92026d00103` on 18 December. Hosted comment privileges were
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
