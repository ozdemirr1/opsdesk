# Project status — 30 December 2026

## Current checkpoint — Week 23

The [delivery test](background-jobs.md#analysis-delivery-test) used the real
dispatcher, Redis and a separate Celery process. One authorized job produced
one fake provider call and one pending suggestion. The other lost membership
after publication and produced neither. Both tickets kept their priorities.
The worker also discarded a response when membership changed during inference.
Analysis delivery requires explicit test settings. Live analysis workers,
interruption recovery, staff decisions and deployment remain open.

## Historical checkpoint — Week 23 · 29 December 2026

The [analysis job and outbox schema](ticket-suggestions.md#analysis-job-storage)
reached `d12026d00104` on the guarded local test database. The storage tests
verify request uniqueness, membership identity, transaction visibility and
rollback on an invalid outbox insert. The [analysis API](ticket-suggestions.md#analysis-request-api)
accepts requests and reads job status. PostgreSQL tests show one job and one
outbox record after concurrent duplicate requests. When two users competed
for the final organization slot, one received 202 and the other received 429.
Analysis dispatch, worker processing and staff decisions remain planned.
Development and hosted schema status are unchanged.

## Historical checkpoint — Week 22 · 28 December 2026

[PR #59](https://github.com/ozdemirr1/opsdesk/pull/59) merged at
[`d38ebc7`](https://github.com/ozdemirr1/opsdesk/commit/d38ebc720833e1e8d291d120513e2b6d22bbfa63).
Backend, Frontend, Docker, PostgreSQL, Redis and Worker CI passed for that merge.

- **AI workflow.** The [synchronous service](ticket-suggestions.md) authorizes a
  staff member before model access, validates structured OpenAI output and
  rechecks the ticket before storing a pending suggestion. Source migration
  `c92026d00103` adds the [suggestion table](erd.md). Ticket priority stays unchanged.
- **Integration evidence.** The [ten scenarios](ticket-suggestions.md#reproduce-the-suggestion-workflow)
  combined the SDK with simulated HTTP responses and the guarded PostgreSQL
  database. They covered success, authorization failures, invalid output,
  refusal and rollback.
- **Model evaluation.** A separate [live development comparison](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/c9804c067c6437c34e890c280ee7457c2878138c/weekly-reports/week-22.md#live-development-comparison)
  produced 48 valid responses across two prompts on 24 synthetic tickets.
  V2 identified all six urgent cases with one false positive. V1 remains
  the default. Six held-out cases remain reserved.
- **Next steps.** Background AI jobs, staff review endpoints, accept/reject
  actions and the dashboard review flow remain open. The [Celery worker](background-jobs.md)
  currently handles notification simulation. Assignment and the full ticket
  status workflow remain separate work.

The hosted availability record below retains its original date. This checkpoint
covers source and test evidence only.

## Historical checkpoint — 6 December 2026 · Month 5 closed

Week 20 merged through [PR #54](https://github.com/ozdemirr1/opsdesk/pull/54)
at `9acca51`. Backend, Frontend, Docker, PostgreSQL, Redis and Worker CI all
passed on that merge. The learner completed the architecture review, and the
fresh-image Compose acceptance verified startup, one durable notification result,
restart persistence and a failed migration blocking both API and worker startup.
See the [Month 5 report](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/monthly-reports/month-05.md).

On 6 December, the hosted homepage and readiness endpoint returned HTTP 404.
Hosted availability, backups, rollout controls and dispatcher scheduling remain
operational follow-up items. Historical checkpoints below retain their dates.

## Month 5 acceptance — 4 December 2026

All six CI workflows passed on merge commit `9acca51` after
[PR #54](https://github.com/ozdemirr1/opsdesk/pull/54).
The 4 December acceptance rebuilt source `46a785d`, started a fresh Compose
environment, created a Ticket and observed its durable worker result. The same
result survived restart. A failed migration prevented API and worker startup.
See the [Month 5 report](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/monthly-reports/month-05.md).

## Historical hosted preview — 2 November 2026

Verified on **2 November 2026** at runtime source `8a633d0`:
registration/login, workspace creation/selection, real Ticket creation/list/detail,
persisted comments, staff priority changes and logout/relogin work against FastAPI
and hosted PostgreSQL. Search/filter and reload were also checked on 29 October;
see the dated evidence rather than treating all checks as one fresh run.
At that checkpoint, FastAPI served the React build and API from the same origin
on Railway.

![Live Ticket detail with persisted comment and priority, 2 November 2026](images/ticket-detail-2026-11-02.png)

Actual browser capture of runtime `8a633d0`, using a synthetic account and a
UI-created Ticket after signing out and back in. This is an early learning
preview, not a production-readiness claim. Fixture Tickets are outside product
navigation.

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
Read the [recovery record and boundaries](release-recovery.md) and
[Month 04 review](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/monthly-reports/month-04.md).

The scoped UI and integration are delivered. Broader demo exposure remains gated
on abuse controls, provider audit review and hosted backup evidence. The 2 November
npm audit reported 16 development-tool findings (14 moderate, 2 high);
`npm audit --omit=dev` reported zero. This does not clear build-tool risk or
certify the Python dependencies. No automatic dependency upgrades were applied.

## Historical checkpoint — planned 28 November bounded dispatch

A one-shot dispatcher claims eligible events, publishes outside database locks,
and fences status updates by claim token/expiry. Three attempts, five/ten-second
backoff and a thirty-second lease bound automatic recovery. Inspect/replay commands
preserve event identity and cumulative counts. Local PostgreSQL and real broker/
worker recovery evidence passed; learner review and publication are pending.
See [background jobs](background-jobs.md) for commands and precise limits.

## Historical checkpoint — planned 27 November atomic Ticket/event creation

Ticket creation stages its notification event in the same transaction. No broker
call occurs in the request; the pending intent survives independently of broker
availability. The dispatcher and publication-state recovery remain the next slice.
See [background jobs](background-jobs.md) for the commit/publish contract and limits.

## Historical checkpoint — planned 26 November durable simulation

Persisted notification events and unique simulation outcomes now provide durable
idempotency. Guarded PostgreSQL duplicate/concurrent/rollback tests and a real
worker restart/redelivery check passed. See [background jobs](background-jobs.md)
for architecture, counts and limits. Ticket creation remains disconnected from
tasks until the planned outbox slice. No hosted worker or live release is claimed.

## Historical checkpoint — 28 November 2026

## Week 19 acceptance review — planned 23 November

Scoped statistics, optional Redis cache with post-commit generation invalidation,
and optional atomic login/register limiting have test coverage on the Week 19
feature branch. Cache and limiter remain disabled by default.

At `c0d08f0`, all five CI workflows passed. Backend: 854 non-integration tests,
Ruff and formatting. PostgreSQL data: 288 passed, ten Redis cases intentionally
skipped; guarded schema checks passed with no drift. The separate Redis job
passed all ten cases with no skips. Frontend and Docker checks also passed.
See [Redis CI evidence](redis-ci.md) for the controlled failure/recovery links.

Generation invalidation is best-effort, not an atomic database/cache transaction.
The real-Redis HTTP limiter tests use a recording business service; PostgreSQL
behavior is verified separately. These checks do not claim a hosted end-to-end
test, production Redis capacity review, or a live proxy trust review.

Final weekly learner review, publication of this documentation checkpoint and
normal PR review/merge remain pending. No live enablement or deployment occurred.
Earlier dated entries below preserve the evidence available at those times.

## 17 November — uncached scoped Ticket statistics

Added GET `/organizations/{organization_id}/ticket-stats` with current active
actor/membership/Organization checks and existing requester visibility. Access
metadata and grouped counts use one SQL snapshot; zero-result success remains
distinct from access denial. All four statuses are returned, and query parameters
are rejected. No frontend, Redis, migration or hosted configuration changes.

Local validation: 808 non-integration tests passed (291 deselected), 286 guarded
PostgreSQL data tests passed, Ruff passed, and Alembic found no drift. Data checks
verified exact `opsdesk_product_test`, loopback 5432 and a restricted test role.
The five schema tests were not rerun. Publication and CI remain separate gates;
this entry does not claim deployment.


## PostgreSQL CI — 13 November

Feature branch implementation 72ee274 passed 5 guarded schema tests followed by
281 data tests in separate disposable PostgreSQL services. Loopback/DB/role guards
remain intact; CI verifies restricted role privileges before migration. Backend
783 tests (286 deselected), frontend and Docker workflows passed at the same head.
The initial bootstrap failure, recovery and precise scope are recorded in
[PostgreSQL CI evidence](postgresql-ci.md). This is unmerged CI work, not a deployment
or closure of Q03/Week 18 acceptance. Learner review remains pending.


## Local Compose role/migration foundation — 11 November

The Compose DB has isolated admin/migrator/runtime credentials and a separate
validated migration target. DB health gates migration; migration success gates
API startup. Fresh-volume setup and wrong-target rejection were exercised;
readiness and synthetic registration/login/organization creation passed locally.
The initial shell bootstrap error and non-destructive recovery are documented in
[the Compose guide](compose.md). No existing guards or hosted settings changed.
Week 18 CI, retry/delay, persistence and restore acceptance remain pending.

PR #51 previously merged as 7dfed5a and was deployed successfully on Railway on
11 November; backend/frontend/Docker CI and HTTPS/API release checks passed.
That release is separate from these unmerged local Compose changes.

## PR #51 Railway release preparation — 10 November

Read-only production review identified uv-cache permissions and Docker shell/PORT
compatibility in the existing Railpack commands. Proposed service settings and
repeatable offline checks are in [the Docker release guide](docker.md#railway-release-review--10-november-2026-not-deployed).
The provider configuration, hosted database and running deployment were not
changed. Merge/deployment approval is still required; PR #51 remains draft.

## Week 17 closure verification — 10 November

Independent repeat of the current Dockerfile passed build and isolated runtime
checks. The reusable scripts/docker/smoke.py and Docker guide document non-root,
missing configuration, static files, liveness and unavailable-DB readiness checks.
SIGTERM completed in 0.374 seconds with exit 0; test containers were retained.
No destructive DB test, real database connection or hosted deployment was used.
Earlier source commit 5f6f291 passed backend/frontend/Docker CI; new PR checks must
be assessed at their own head. Merge/release review remains pending because main
is connected to the hosted preview.

Week 18 preparation keeps the exact integration target guard. Compose requires
a separate, explicitly guarded migration target; existing development/test guards
must not be relaxed to accept a service hostname.

## Docker CI milestone — 9 November

Docker build workflow added at a35af07. Controlled failure f294911 was diagnosed
from the COPY source-path error after successful frontend compilation; recovery
67500f2 passed Docker, backend and frontend CI. See the linked runs in the
[Docker guide](docker.md). This is build verification, not runtime CI or a new
deployment. PostgreSQL integration CI remains subsequent work.

## Earlier local multi-stage milestone — 9 November

The Node build/Python runtime image includes the existing React dist and runs as
UID/GID 10001. Local checks passed for artifact exclusions, Node/npm absence,
denied /app writes, static HTML/JS/CSS/favicon responses and health behavior.
The unavailable database correctly returned readiness 503. A nonexistent frontend
path produced the expected controlled error. SIGTERM shutdown took 0.478 seconds,
exit 0. Unchanged rebuild reused cached layers.

Local regression: Ruff clean, 141 formatted files; 740 backend tests passed,
286 deselected (9.71 seconds); 356 frontend tests passed (16.62 seconds), lint clean.
Browser interaction against this container and real database persistence were
not tested. At this local checkpoint Docker CI was still pending; a new deployment
is not claimed.
See [Docker scope and evidence](docker.md).

## Earlier single-stage milestone — 9 November

A single-stage backend image now builds locally with locked runtime dependencies.
Isolated checks verified imports, missing-secret failure, liveness 200, expected
unavailable-database readiness 503 and SIGTERM shutdown with exit 0. Local Ruff
checks passed (141 formatted files); non-integration pytest reported 740 passed
and 286 deselected in 9.98 seconds. These are local results, not a new CI run.
See [Docker scope and evidence](docker.md).

At this earlier checkpoint, the image did not yet contain the frontend build or a non-root runtime.
Docker CI, successful PostgreSQL readiness and persistence remain unverified for
this image. No new deployment or hosted verification is claimed.

## Published product boundary — 2 November

OpsDesk PR #49 merged normally as `8a633d0` and is deployed on Railway. The
protected real-data flow includes identity, Organizations, Ticket creation and
reads/search/filter/pagination, comments and a role-aware priority action.
The Tailwind/responsive shell, creation modal, success notice and keyboard/
empty/loading/error states are published. The 2 November hosted walkthrough
verified Ticket/Comment/priority persistence through logout and login.

Fresh 2 November local evidence: **281 PostgreSQL data tests**, **5 schema tests**,
no metadata drift, and a successful isolated dump/restore plus previous-version
Ticket-read compatibility rehearsal. Source/test/hosted schema is `84c2f9a17d60`.
Release CI on 1 November passed 740 backend non-integration and 356 frontend tests.
These are separate suites, not one aggregate count. See
[recovery evidence](release-recovery.md) and the dated acceptance section below.

The scoped Month 04 UI/integration is delivered. Full Month 04 operational gates
are not all closed: hosted-export restore evidence, abuse controls, provider audit,
current cost review and development-dependency remediation remain follow-ups.
Assignment/status transitions, membership administration, PostgreSQL CI and AI
remain separately planned product work. The earlier dated checkpoints below
preserve what was known at that time; they do not override this current summary.

## Closed design and implementation issues

GitHub state and merge evidence checked on 25 October. A closed design issue does
not mean all features governed by that design have been implemented.

| Scope | Closed issues | Merge evidence |
| --- | --- | --- |
| Ticket validation/identity design, app foundation, fast CI | #1, #2, #5, #9 | [PR #28](https://github.com/ozdemirr1/opsdesk/pull/28), `64b14eb` |
| Database lifecycle and guarded tests | #6 | [PR #29](https://github.com/ozdemirr1/opsdesk/pull/29), `3f85571` |
| Identity/Organization schema | #7 | [PR #30](https://github.com/ozdemirr1/opsdesk/pull/30), `d5147fe` |
| Shared API errors/logging | #10 | [PR #31](https://github.com/ozdemirr1/opsdesk/pull/31), `c07a48f` |
| Concurrency design | #4 | [PR #32](https://github.com/ozdemirr1/opsdesk/pull/32), `9bf8726` |
| Registration | #11 | [PR #33](https://github.com/ozdemirr1/opsdesk/pull/33), `4d8a9f1` |
| Login | #12 | [PR #34](https://github.com/ozdemirr1/opsdesk/pull/34), `d321e14` |
| Final API contracts | #3 | [PR #35](https://github.com/ozdemirr1/opsdesk/pull/35), `03f689c` |
| Current User | #13 | [PR #36](https://github.com/ozdemirr1/opsdesk/pull/36), `1641bc2` |
| Ticket schema | #8 | [PR #37](https://github.com/ozdemirr1/opsdesk/pull/37), `5151c29` |
| Organization creation | #14 | [PR #38](https://github.com/ozdemirr1/opsdesk/pull/38), `57ae5f1` |
| Organization reads | #15 | [PR #39](https://github.com/ozdemirr1/opsdesk/pull/39), `3355928` |
| Ticket creation | #18 | [PR #40](https://github.com/ozdemirr1/opsdesk/pull/40), `ec418f9` |

Frontend foundations merged in [PR #41](https://github.com/ozdemirr1/opsdesk/pull/41)
(`511715d`, historical squash). Identity integration merged normally in
[PR #42](https://github.com/ozdemirr1/opsdesk/pull/42) (`b0e6cab`). Week 15 preview,
dashboard and display adapter merged normally in
[PR #43](https://github.com/ozdemirr1/opsdesk/pull/43) (`122c052`).

## Open scope and dependencies

| Work | Issue(s) | Next decision / prerequisite |
| --- | --- | --- |
| Ticket list/detail | [F11 #19](https://github.com/ozdemirr1/opsdesk/issues/19) | Backend merged in PR #46 with CI; runtime guards/private UI merged in PR #47; local and hosted browser smoke passed |
| Membership directory/add/reactivation | #16, #17 | Needed before meaningful membership administration UI; estimate at Month 04 handoff |
| Priority/assignment and status workflow | #20, #21 | Priority API/UI shipped in PR #49; assignment and full status transitions remain |
| Role/deactivation and ownership transfer | #22, #23 | Reviewed invariants and overlapping-operation tests |
| Comments | [F14 #24](https://github.com/ozdemirr1/opsdesk/issues/24) | Schema, service/locking, GET/POST and form shipped in PR #49; hosted persistence verified on 2 November |
| PostgreSQL CI | [Q03 #25](https://github.com/ozdemirr1/opsdesk/issues/25) | Dedicated isolated CI database; local passing results do not close this |
| Full backend preview release | [R01 #26](https://github.com/ozdemirr1/opsdesk/issues/26) | Full scoped backend acceptance and operational evidence; the identity preview is narrower |

The 25 October intensive plan aimed at 26 October–1 November, with 42 focused
hours plus 8 contingency hours estimated. Final hosted acceptance and recovery
work continued to 2 November; actual hours were not measured. The scoped UI
and integration are now delivered, while the operational gates listed above
stay explicit. F12 covers priority only. See the
[Month 04 review](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/monthly-reports/month-04.md)
and [Week 16 plan](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/weekly-reports/week-16-plan.md).

## Verification and live recovery

Fresh local baseline on 26 October at `3d0e10b`: backend 506 non-integration
passed/160 deselected; Ruff check and format passed (112 files). Frontend 141
tests/10 files passed with one worker; build/lint passed. The first parallel test
run failed before running tests with ENOSPC; low disk space remains an environment
limitation, not a fixed application bug. These figures describe the pre-change
baseline; the completed read slice has newer backend results below.

The [Ticket read/search contract](api-contract.md#ticket-read-contract--26-october-2026)
and access decision table were prepared and then implemented on 26 October.
Final local results: **583 non-integration tests passed / 181 deselected**,
**178 PostgreSQL data tests passed**, Ruff lint/format passed. The new cases
cover scoped reads, query validation, access changes and count/page consistency.
The three schema tests were not rerun; their last result remains 5 October.
No migration or frontend behavior changed. See the
[F11 evidence](issues/f11.md#week-16-local-implementation--26-october-2026).
These local results do not establish a deployed release. GitHub reports CI and
merge state; the last verified live source is recorded below.

Both [Backend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/40193369253)
and [Frontend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/40193369467)
passed at the Week 15 merge `122c052`. Backend CI does not run PostgreSQL suites.

Railway deployment `e7aa38ac-cb26-46f1-937a-e044241a8405` succeeded on
25 October at 15:19:33 Europe/Istanbul with source
`255f9374a6506e1e50dfec0181f39c0b93fec2f4`. At that checkpoint its file tree
matched `122c052`; subsequent documentation commits do not change the runtime.
The deployment still tracks `feature/week-15-railway-preview`; preserve that
branch until an explicit source-branch change is coordinated.

Independent public liveness/readiness checks returned 200 on 25 October. The
learner confirmed the current live interface; a public browser capture also
confirms the mock table/filter/detail UI. Readiness proves database connectivity,
not all schema privileges or authorization. Today's duplicate-registration,
wrong-password and reload cases were not independently rerun.

Credential rotation was learner-reported on 23 October. Provider audit review,
bounded abuse controls, the stop/export plan and isolated restore/rollback
evidence remain open. Chrome Usage inspection on 26 October showed two services
online, $0.54 current usage ($0.5411 project detail), $4.46 remaining credit and
22 days remaining. The panel showed a $0.00 current bill; no paid upgrade,
configuration change or deployment was made. This balance is a point-in-time
observation, not a cost forecast. Recovery alone does not prove absence of
incident exposure. The conditional Azure migration is no longer needed for the
resolved pause; no paid plan or provider change is implied.

Historical daily evidence is in the
[Week 15 report](https://github.com/ozdemirr1/ai-backend-bootcamp/blob/main/weekly-reports/week-15.md).

## 28 October — Wednesday tasks 1–3: real-flow review

### Publication and hosted boundary

Yesterday's pushes are present on `feature/week-16-api-boundaries`: OpsDesk
`0b28946` and bootcamp `20e26d2`. Neither branch has a PR at this check.
[Backend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/40679546209) and
[Frontend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/40679546235)
succeeded at exactly `0b28946`; these runs do not cover today's uncommitted changes.
No bootcamp workflow run was returned. No merge, push or deployment was performed
during this review.

The hosted preview still exposes the older public mock dashboard and has no
Workspaces navigation after login. A synthetic account was created through the
hosted API, then browser login, session check and sign-out succeeded. Readiness
returned 200, anonymous Organization access and a wrong password returned 401.
This proves the deployed identity flow, not deployment of the new private UI.
The exact currently deployed SHA was not independently retrieved today.

### Actual local PostgreSQL walkthrough

The local API used `opsdesk_product_dev` with the application role; the frontend
used its `/api` proxy. Two new synthetic local users, three Organizations and 22
Tickets were created through APIs/UI; no existing records were deleted and no
destructive test suite targeted development or the hosted demo. One Organization
was created in the browser. Credentials were temporary and outside Git; no real
customer data was used. Account registration was checked through the API, not
claimed as a completed browser registration walkthrough.

- Browser: login, create/select Organization, real table/detail, 20+1 pagination,
  literal `100%_search` plus open-status filter, no-match and clear filters,
  Organization switch to an empty workspace, detail reload/login return and logout.
- API: anonymous list/detail 401, another user's Organization list/detail 403,
  foreign Ticket ID under an owned Organization 404, invalid limit 422,
  non-overlapping page results, literal wildcard search and empty/status results.
- Role/grant changes, inactive Organizations and out-of-order responses remain
  automated test evidence; they were not simulated by changing live accounts.

### Corrections and verification

The root now shows Login when signed out and Workspaces when signed in. Fixture
Tickets remain isolated learning/test components and are no longer mounted by App.
Authenticated navigation uses Workspaces/Account; Login/Register are anonymous
controls. Private deep links retain their login return destination. Registration
success offers Continue to login; password-length guidance and the tab-only session
rule are visible. Backend authorization and in-memory token handling are unchanged.

Frontend: **234 tests / 12 files passed**, build and lint passed. Obsolete public
fixture App scenarios were replaced by entry/registration/navigation cases and
real-dashboard reset checks for logout, 401 and inactive profiles; fixture component
tests remain. The first build caught an unsupported test-selector option; it was
removed and build passed. The backend suites were not rerun wholesale for this
frontend-only change; the real API smoke above is separate evidence.

Remaining gates: publish the reviewed changes, verify CI at the new commit, then
merge/deploy the intended source and repeat hosted Workspaces/Ticket checks.
A new workspace still has no Ticket creation form in this slice. Comments,
role-aware mutations and the full Month 04 UI package remain planned. Today's
requested first three tasks do not mark the whole Wednesday plan complete.


## 28 October — Wednesday close: Comment persistence foundation

Wednesday's scheduled implementation is complete locally: the real-data walkthrough
above and the Comment schema/model/scoped repository. This is not completion of
F14 or the full Month 04 MVP. No Comment HTTP endpoint or form is wired yet.

- Revision `84c2f9a17d60` follows `31be9023cfb2`, adding Comment identity, content,
  creation time and composite Organization/Ticket/author-membership foreign keys.
  The storage CHECK bounds content to 1..10000 code points. Parent deletion is
  restricted; deactivating an author preserves historical attribution.
- The scoped reader reuses Ticket visibility: active User/membership/Organization,
  customer-owned Tickets or staff visibility. Access, parent visibility, total and
  ordered page come from one SQL statement. A hidden parent is distinguished from
  a visible Ticket with no comments; ordering is `created_at, comment_id` ascending.
- The insert primitive flushes without committing. Its future service must derive
  the author, normalize/validate content, acquire cooperating locks, recheck access
  and reject posting to closed Tickets. Database tenant FKs do not implement those
  application rules. No edit/delete repository operation was added.
- Guarded cleanup now deletes Comments before Tickets and checks the new head.
  Predecessor upgrade/downgrade cycles preserve existing identity/Ticket rows and
  restore the head even after an injected test failure. Alembic metadata check
  reports no drift. Destructive verification used only `opsdesk_product_test`.

Fresh 28 October results: **589 backend non-integration tests passed** (209 database
cases deselected); **204 PostgreSQL data tests and 5 schema tests passed** in one
209-case run. Ruff lint and format passed. The frontend result remains **234 tests
across 12 files**, with build and lint passed. These are separate test groups.

Only the test database was migrated to `84c2f9a17d60`. The development database
used for the browser walkthrough remains at `31be9023cfb2`; no hosted migration,
deployment, commit or push was performed. Yesterday's CI covers `0b28946`, not
these uncommitted changes. No new dependency or daily report file was introduced.

Thursday 29 October: finish Comment service/API authorization, content rules,
posting/closing contention and rollback tests, then CommentForm/list integration
and the scheduled priority boundary. Publication needs review and new-commit CI;
hosted private-workspace verification and Month 04 learning/handoff gates remain.


## 29 October — release verification closing the 28 October work

The interruption left hosted smoke and publication records unfinished, not another
implementation task. This check was completed on 29 October (Europe/Istanbul).
The interrupted registration result was not recovered; a new synthetic account
was registered through the browser and its success message was verified.

- Product [PR #47](https://github.com/ozdemirr1/opsdesk/pull/47) merged normally as
  `2013248`; bootcamp [PR #11](https://github.com/ozdemirr1/ai-backend-bootcamp/pull/11)
  merged as `e94c0a9`. Daily commits were preserved.
- Product merge-commit [Backend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/40728800136)
  and [Frontend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/40728800380)
  passed. PostgreSQL results remain the separate local 28 October runs; this
  closure does not claim a fresh destructive database test run.
- Railway now follows `main`, replacing `feature/week-15-railway-preview`.
  Deployment `524bd101-54ed-4c3c-a1b3-41c59c8f8dcf` succeeded for `2013248`.
  Its guarded hosted pre-deploy migration upgraded `31be9023cfb2` to
  `84c2f9a17d60`. The development database was not migrated during this closure.
- Hosted browser: anonymous root shows Login without fixture Tickets; register,
  Continue to login, login, empty directory, workspace creation/selection, real
  Ticket table/detail, combined literal `100%_search`/open filter, session check,
  private-detail reload, login return and sign-out passed.
- Hosted API: live/ready returned 200; scoped reads and two non-overlapping
  one-item pages passed; anonymous Organization/list/detail and wrong-password
  login returned 401. Cross-tenant and inactive-state cases retain their prior
  local/automated evidence; they were not repeated against other hosted accounts.
- One synthetic user and one workspace were created in this completion check.
  Two synthetic Tickets were created through the API because the UI does not yet
  offer Ticket creation. No existing records were deleted. The browser was signed
  out and temporary credential material was removed after verification.

The 28 October release-verification gate is closed. Comment service/API/form,
posting-state checks and cooperating locks, priority actions, Ticket creation UI,
and the remaining Month 04 UI/learning gates remain open. Earlier dated pending
statements in this report describe their original checkpoint, not current release
status. No new daily report was added.


## 29 October — Comment service and API, tasks 1–3

Implemented locally: POST and GET
`/organizations/{organization_id}/tickets/{ticket_id}/comments`.
The authenticated User supplies the actor; the service derives the author from
current active Organization membership. Customers can comment on their own
requested Tickets; agent/admin/owner can comment on visible same-Organization
Tickets. Closed Tickets reject posting with `409 state_conflict` but remain
readable. Hidden Tickets return 404 and foreign Organizations return 403.

Content is a strict string: normalize CRLF/CR to LF, reject C0 controls other than
LF/TAB before trimming, trim boundaries and accept 1–10,000 Unicode code points.
Internal whitespace and Unicode remain intact; extra body fields are rejected.
GET validates limit/offset, rejects unknown/duplicate query keys and returns a
chronological page with its authorized total. Public Comment fields are limited
to ID, author membership ID, content and creation time.

Writes reuse the ordered Organization → User → membership locks, then lock and
refresh the scoped Ticket. Commit precedes the response; failures roll back.
PostgreSQL tests observe actual blocking through `pg_blocking_pids` on independent
connections. Closure-first rejects the waiting comment; comment-first preserves
the comment after closure. Closure is a cooperating test transaction, **not a new
status endpoint**. A timeout returns the safe busy error, rolls back, and does not
block an independent Organization from progressing.

Fresh checks: **702 backend non-integration tests passed** (242 database/schema
cases deselected), **237 PostgreSQL data integration tests passed** exclusively
on guarded `opsdesk_product_test`; Ruff lint/format and diff whitespace checks
passed. This adds 113 non-integration and 33 data integration cases. No migration
changed; the 5 schema tests retain their 28 October result. Frontend remains
unchanged; its 234-test/build/lint result also retains its 28 October date.

This increment is local and uncommitted; no push, PR or deployment was performed.
The live preview remains the previously verified release. CommentForm/list,
priority actions and the remaining Month 04 UI tasks are still pending. Only the
requested first three Thursday tasks are complete; the entire day/week is not
marked complete. No separate daily report was created.


## 30 October — completion of Thursday 29 October tasks 4–6

The first three Thursday tasks were committed/pushed by the learner as product
`7a3bb04` and bootcamp `98f4cda` on `feature/week-16-comment-api`; local tracking
branches agree. This checkpoint adds local uncommitted work to that same branch,
not a claim of merge, current-head CI or a new Railway release.

1. **Comment list/form:** the protected real Ticket detail now reads and posts
   persisted comments through validated adapters. The list has chronological
   pagination, empty/loading/error states and plain-text multiline rendering.
   Closed Tickets have readable history without a form. Sending locks out duplicate
   submissions; success clears the draft and refreshes the list. Validation/conflict
   failures retain the draft; ambiguous writes are never automatically retried and
   explicitly tell the user to check history before sending again. Session,
   Organization or Ticket changes discard drafts/history and ignore late results.
   401 expires the session, 403 clears workspace access, and a missing Comment
   route offers manual Ticket refresh rather than an automatic reload loop.
2. **Priority backend subset:** PUT
   `/organizations/{organization_id}/tickets/{ticket_id}/priority` accepts only a
   valid priority. Fresh active actor/membership/Organization, scoped visibility,
   staff role and open/in_progress state are checked under ordered locks before
   mutation or no-op. Customer attempts are denied; resolved/closed changes fail.
   A real change updates priority and `updated_at` in one SQL statement; an
   authorized repeat leaves all fields unchanged. Failure rolls back. PostgreSQL
   tests verify waiting requests observe a cooperating closure, role demotion or
   membership deactivation before deciding. Assignment/status endpoints remain
   outside this subset; issue #20 is not claimed complete.
3. **Verification and record:** 740 backend non-integration tests passed (286
   database/schema cases deselected); 281 PostgreSQL data integration tests passed
   exclusively on guarded `opsdesk_product_test`; 278 frontend tests across 14 files
   passed. Frontend build/lint, backend Ruff lint/format and diff checks passed.
   No schema changed; the 5 schema cases retain their 28 October evidence.
   Frontend checks used real adapters with synthetic HTTP responses; backend
   integration used real PostgreSQL. No new authenticated browser or hosted smoke
   is claimed for this increment.

Thursday's requested implementation is complete locally. The next Friday package
still includes the role-aware priority UI, Tailwind primitives and responsive
shell/sidebar. Ticket creation UI and remaining Month 04 gates also stay open.
No publish, paid service change, new migration or separate daily report was made.


## 30 October — Friday tasks 1–3: priority control

- GitHub review: product `acb5a57` has successful [Backend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/41082922607)
  and [Frontend CI](https://github.com/ozdemirr1/opsdesk/actions/runs/41082922744).
  Neither repository has a PR for `feature/week-16-comment-api`; the bootcamp
  branch has no workflow runs. Thursday's continuation is pushed as product
  `acb5a57` and bootcamp `25f3a23`.
- Real Ticket detail now exposes the priority form only to agent/admin/owner,
  using API membership context. Resolved/closed Tickets cannot be changed;
  backend authorization remains authoritative. PUT responses are checked for
  matching organization, Ticket, priority, state and valid response structure.
- Pending submissions prevent duplicate sends. Successful responses update the
  detail without discarding a comment draft; an authorized no-op reports unchanged
  priority. Unauthorized/missing resources clear private content. Uncertain writes
  and state conflicts require an explicit refresh before another attempt.
- Ticket, organization and session changes abort pending writes and ignore late
  responses. Tests cover role/state visibility, successful/no-op writes, error
  handling, malformed responses, duplicate prevention and scope cleanup.
- Fresh frontend verification: **309 tests across 15 files**, build and lint pass.
  Tests use the real App/adapters with synthetic HTTP responses. Earlier 30 October
  backend evidence remains 740 non-integration and 281 PostgreSQL data tests; no
  backend/schema change or rerun was needed. Schema evidence remains 5 tests from
  28 October. No new manual browser or hosted smoke is claimed.

These Friday changes are local and uncommitted; the successful CI above applies
only to `acb5a57`. Review/publication, Tailwind/responsive shell, Ticket creation UI
and the remaining Month 04 acceptance gates are still pending.


## 31 October — completion of Friday 30 October tasks 4–6

- Added Tailwind CSS 4.3.3 and its Vite plugin using the
  [official Vite integration](https://tailwindcss.com/docs/installation/using-vite).
  Shared theme tokens cover colors, typography and radii; base styles unify
  buttons, fields, focus and disabled/error states. Semantic component styles
  remain in App.css. Explicit source scanning and static tokens keep utilities
  and CSS variable consumers consistent.
- AppShell separates public login/register presentation from authenticated
  navigation. Desktop uses a sidebar; narrow screens use a compact top navigation.
  The same controls remain available without a modal or hidden navigation state.
  No session persistence, role rules or API contracts changed.
- Workspace cards, Ticket filters/table/detail, priority controls and comments
  share spacing and surfaces. Tables scroll within their labelled region;
  long descriptions wrap. Keyboard users can skip to main content without
  changing the hash route. Reduced-motion preferences are respected.
- Verification: **311 frontend tests across 16 files passed on 30 October**,
  including two new shell accessibility/session-cleanup tests; build and lint
  passed. After the interrupted work resumed on 31 October, the final theme
  adjustment passed build/lint again. Both repositories pass diff checks.
- Browser checks covered login/register, workspace selection, Ticket table and
  detail at desktop and narrow layouts. Observed narrow viewport widths included
  355 and 433 CSS pixels; page scroll width matched viewport width while the
  table retained its own horizontal scroll. Authenticated visual checks used
  the real components in an isolated temporary harness with synthetic responses,
  not the production API. The harness was stopped; no hosted smoke or deployment
  is claimed. Existing behavior tests cover permissions and request cancellation.
- Installation initially failed certificate validation; using the system CA
  bundle resolved it without disabling TLS verification. npm audit reports four
  existing development-dependency findings (two moderate, two high): Vitest /
  @vitest/mocker, undici and zod. Their versions are unchanged from HEAD;
  dependency remediation remains a separate follow-up, not a clean-audit claim.

Friday's six requested implementation tasks are complete locally. All Friday
changes remain uncommitted; CI evidence above still belongs to `acb5a57`.
Ticket creation modal, toast, fuller empty states/accessibility, final integrated
release checks and publication remain Month 04 work. No new daily report was made.


## 31 October — Saturday tasks 1–3: Ticket creation UI

- Added New ticket to the authenticated workspace list, including an empty
  workspace. All active member roles can create; backend membership/organization
  checks remain authoritative. The native dialog focuses the title on opening,
  makes the background inert and restores the opener on cancellation. Escape and
  explicit close work while idle; closing is disabled during the bounded request.
- The adapter sends only normalized title, description and priority to the
  existing POST endpoint. Requester/creator remain server-derived. Client limits
  match backend code-point limits; responses require 201 and matching workspace,
  submitted content and creation invariants. There is no backend/schema change.
- A request guard prevents duplicate submits. 422 keeps the draft editable;
  401 expires the session and 403/404 discard workspace access. Network, malformed
  and server failures, including a 30-second client timeout, explain that creation
  is uncertain and offer an unfiltered list check rather than automatic retry.
  Route/organization/session changes abort requests and discard late results;
  cancellation does not imply a server write was rolled back.
- Confirmed creation navigates to the returned Ticket ID and fetches its canonical
  detail. A dismissible live-region success notice stays until dismissal or
  navigation; Back/Forward cannot revive it. Returning to the list fetches again.
- Verification: **347 frontend tests across 17 files**, production build and lint
  pass. The previous backend evidence is unchanged (740 non-integration and 281
  PostgreSQL data tests on 30 October; 5 schema tests on 28 October).
- Browser checks used actual components/adapters with synthetic HTTP responses in
  an isolated local harness: initial focus, native modal background exclusion,
  keyboard navigation, Escape/focus return, creation/detail/notice dismissal and
  updated list. Desktop and 355-CSS-pixel narrow layout showed no horizontal
  overflow. This is not an end-to-end PostgreSQL or hosted smoke result.

Friday's design/priority changes are now committed as product `19dfaff`, matching
its local origin tracking ref. Today's creation work remains uncommitted.
No new CI, PR, merge or deployment is claimed. Railway is deliberately left for
an evening check by the learner; the supplied screenshot shows a queued build.
Saturday's broader empty-state/accessibility review and final integrated release
checks remain open. This increment closes only the requested first three tasks.


## 1 November — completion of Saturday 31 October tasks 4–6

- Empty states now distinguish an empty workspace, no matching Tickets and a
  page emptied by changing results. Recovery actions open Ticket creation,
  reset search/status or return to the first page while preserving filters.
  Empty Organization and Comment states guide focus to their existing forms;
  closed Tickets do not invite new comments. Empty later Organization/Comment
  pages also offer a return to page one.
- Shared loading surfaces announce progress with a polite status region and
  use a static indicator. Read failures remain alerts with bounded recovery
  choices, never successful-empty states. Existing response/session guards stay
  authoritative. Pagination controls now have navigation landmarks.
- The Ticket modal announces validation failures, focuses the first invalid
  field, and contains overscroll. Native Escape restores its actual opener when
  idle; pending writes cannot be hidden by Escape. Resetting filters restores
  focus to search. Existing focus styles, labelled controls and text-based status
  badges are retained; this is a bounded accessibility review, not a WCAG audit.
- Verification on **1 November**: **356 frontend tests across 17 files**, production
  build and lint pass. Nine additional tests cover recovery/focus behavior,
  loading/error separation, closed empty comments and a combined authenticated
  create → detail → comment → priority update → logout flow using real frontend
  adapters with synthetic HTTP responses. Backend/schema were not changed or
  rerun; historical backend evidence retains its original dates.
- Browser review used the same application in an isolated synthetic-response
  harness. Empty-state layouts at **1280, 700 and 320 CSS pixels** had page scroll
  widths equal to their viewport widths. At 320px, the modal's client/scroll
  widths both measured 280px; longer validation content scrolls vertically.
  Keyboard Enter, invalid-field focus, Escape/opener return, failed-read Retry
  and filter-reset focus were checked. The temporary server/tab were closed.

Saturday's six implementation/UI-check tasks are complete locally. This does not
close Sunday's full PostgreSQL/persistence, cross-identity, exact-head CI,
publication, hosted smoke, operational recovery or Month 04 retrospective gates.
Creation and this continuation remain uncommitted. No commit, push, merge or
Railway action was performed; the manual deployment instructions remain a release
step after the intended source is published. No new daily file was introduced.


## 2 November — live flow and authorization acceptance

Scope: the two requested Week 16 checks, not the full Month 04 closure.
Runtime source `8a633d0` was merged in OpsDesk PR #49 and deployed successfully
as Railway deployment `3215ab49-07c6-4b91-9372-59c14d63f47e` on 1 November.
The release-head CI passed 740 backend non-integration and 356 frontend tests;
these are separate from the focused checks below.

### Hosted browser evidence

Using the synthetic account registered on 1 November, the browser completed
login, Organization creation, Ticket creation, canonical detail navigation,
priority change to high, Comment posting, sign-out and sign-in back to the
protected detail. Ticket #3 in Organization #2 retained its title, description,
high priority and one Comment after signing in again. Browser Back after logout
showed Login without private content. Reloading the detail also required login.
No real customer/support data was entered and no hosted data was deleted.

The first Comment GET returned 500. Read-only inspection confirmed that
`opsdesk_app` had neither SELECT nor INSERT on `public.comments`. Using the
existing guarded hosted migration connection, after checking database, role and
revision `84c2f9a17d60`, granted only SELECT/INSERT on that table and USAGE on
`public.comments_comment_id_seq`. No role membership, ownership, UPDATE/DELETE,
schema-wide privileges or application-code change was added. Retry then loaded
the empty list; posting and re-reading the Comment succeeded. A healthy readiness
endpoint alone had not detected this missing table permission.

### Isolated authorization and session evidence

- Fresh real-PostgreSQL run on guarded `opsdesk_product_test`:
  `tests/integration/test_ticket_reads.py`, `test_comment_api.py` and
  `test_ticket_priority.py`: **98 passed**. Coverage includes customer/staff
  scope, hidden/foreign resources, closed-Ticket comments, current-role/state
  rechecks, rollback and cooperating-operation contention.
- Fresh frontend run of `src/WorkspaceFlow.test.tsx` and
  `src/components/Comments.test.tsx`: **88 passed**. Synthetic-response tests
  verify invalid-session cleanup, role visibility, logout/history protection,
  filter/draft reset and ignored late responses. This is not a new full-suite run.
- Separate real local browser/API walkthrough used Alpha and Beta Organizations
  with two synthetic identities: one customer in Alpha/owner in Beta, one staff
  owner in Alpha without Beta membership. Customer saw only its one Alpha Ticket
  and no priority control; staff saw both Alpha Tickets. Switching to Beta showed
  only its Ticket and owner controls, with the Alpha comment draft cleared.
- Direct FastAPI-to-PostgreSQL checks on these fixtures returned 404 for a hidden
  Ticket, 403 for a foreign Organization, 403 for customer priority modification,
  and 401 for missing/invalid tokens. The rejected priority write left the full
  Ticket response unchanged. Other staff roles are covered by the automated matrix;
  no hosted customer membership was fabricated.

Both requested checks are complete with the environment boundaries above.
The temporary local server is stopped. Full backup/restore and rollback evidence,
broader operational review, README/release publication cleanup and the Month 04
retrospective/learner handoff remain separate work. No new daily report was created.

## 2 November — recovery and documentation closure

The [recovery record](release-recovery.md) matches runtime/schema evidence to
PR #49, documents successful local restore/rollback-read checks, and records
remaining operational limits. Product/frontend READMEs now describe the published
creation/comment/priority UI and include the actual hosted screenshot. No product
behavior, database migration or dependency version changed in this documentation
follow-up. The Month 04 review and learner explanations live in the bootcamp repo.
