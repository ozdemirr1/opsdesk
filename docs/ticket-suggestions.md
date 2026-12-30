# Ticket suggestion contract · v1

The [Pydantic model](../src/opsdesk/tickets/suggestion.py) requires five fields.
The [original cases](../evals/ticket_summaries/v1.json) and the development
examples in the [expanded dataset](../evals/ticket_summaries/v2.json) illustrate the labels.

| Field | Type | Rule |
| --- | --- | --- |
| `summary` | 1–500 characters | Summarize the reported behavior. Keep each duration with the observation it describes. |
| `category` | Enum | Choose one product area from the table below. |
| `priority` | Enum | Use a [ticket priority](../src/opsdesk/tickets/models.py) of `low`, `medium`, `high` or `urgent`. Consider who is affected, which work is blocked and what still works. |
| `reason` | 1–300 characters | Briefly justify the choice with reported facts and identify any uncertainty that affects the decision. |
| `needs_human_review` | Boolean | Set to true when missing or conflicting facts could change the classification or priority. |

Pydantic trims the summary and reason before checking their lengths. It rejects
extra fields and requires a JSON boolean for `needs_human_review`. The
[OpenAI adapter](../src/opsdesk/tickets/openai_suggestion.py) passes the model
as `text_format` to `responses.parse`. Setting `parse_as=None` keeps the strict
request schema and defers local validation until the adapter checks completion
and refusal. This preserves the stop reason even if the JSON ends mid-field.
The request uses `store=False` and a 1,024-token output cap. The provider
factory sets a 20-second timeout and disables SDK retries.

## Response handling

| Observed response | Adapter outcome |
| --- | --- |
| Incomplete with `max_output_tokens`, even with valid JSON | `SuggestionTokenLimitExceeded`, a subtype of `SuggestionIncomplete` |
| Other unfinished response or message, including a content filter stop | `SuggestionIncomplete` |
| Completed response containing a refusal, even alongside valid text | `SuggestionRefused` |
| Missing or multiple final outputs, malformed JSON or a failed field check | `SuggestionInvalidOutput` |
| One completed final output that passes validation, including a request for human review | `TicketSuggestion` |

The adapter ignores commentary text and accepts final answers with an explicit
`final_answer` phase or no phase. For these four failures, catch
`SuggestionError` and use its fixed `user_message` to direct staff to review
the original ticket manually. No suggestion is returned. Avoid replaying
the same request automatically. For repeated output-limit failures, review
the prompt and token budget before another attempt.

## Review policy

Every validated suggestion starts as `pending`, including when
`needs_human_review` is false. The flag describes uncertainty in the
classification. The synchronous workflow ends after storing the suggestion.
The original ticket keeps its priority.

The planned staff workflow has two terminal decisions. Both require an
authorized reviewer and a pending suggestion for the same organization and
ticket. Recheck permissions and ticket state under lock before deciding.

| Transition | Effect on the ticket | Review record |
| --- | --- | --- |
| `pending → accepted` | Apply the proposed priority only if the suggestion is still current. | Save the reviewer membership and time in the same transaction as the priority change. |
| `pending → rejected` | Keep the current priority. | Save the reviewer membership and time. |

A second reviewer must see the existing decision after the first commit.
A provider refusal produces no suggestion to review. Staff decision endpoints
remain future work.

## PostgreSQL storage

[Revision c92026d00103](../migrations/versions/c92026d00103_create_ticket_suggestions.py)
creates `ticket_suggestions` for the [synchronous row model](../src/opsdesk/db/models/ticket_suggestion.py).
The application supplies the job UUID and the priority observed at analysis time.
The job UUID is unique. Separate jobs may analyze the same ticket. The table
keeps the original and suggested priorities together for a later review.

Both the ticket and the optional reviewer membership reference their parent
through `organization_id` and the corresponding ID. These foreign keys restrict
parent deletion. The service must still check access, active membership and role.
A pending row has no reviewer or review time. Accepted and rejected rows require
both. The review check enforces the shape of a row. Staff authorization and
state transitions belong to the review workflow.

The model name and prompt version identify the analysis. Duration is measured
in milliseconds. Missing token counts stay null so reports can distinguish
unknown usage from a measured zero. The history index orders suggestions by
creation time and ID within an organization and ticket.

With the [guarded test settings](development.md) configured, run the suites
one at a time on the empty local product test database. The schema suite
exercises downgrade and upgrade. The data suite checks mismatched references,
review combinations, repeated jobs, text limits and usage constraints.

```sh
.venv/bin/python scripts/ci/run_postgresql.py schema
.venv/bin/python scripts/ci/run_postgresql.py data
```

## Analysis request API

An active agent, admin or owner can request analysis of a visible ticket
in an active organization. Both endpoints require bearer authentication,
accept no body or query parameters and return `Cache-Control: no-store`
on success. The [HTTP tests](../tests/integration/test_analysis_api.py)
run against PostgreSQL without a broker or model call.

Send `POST /organizations/{organization_id}/tickets/{ticket_id}/analysis-jobs`
with one `Idempotency-Key` header containing 1–128 visible ASCII characters.
Generate a fresh key per user intent and reuse it after a lost response.
The server assigns a separate diagnostic `X-Request-ID` per HTTP attempt.
Missing, duplicate or malformed keys produce 422.

The [service](../src/opsdesk/tickets/analysis.py) locks the organization before
checking access and looking up the key. A matching retry returns the current
job even after ticket closure or quota exhaustion. Reusing that key on another
accessible ticket returns 409. New jobs require an open or in-progress ticket.
The [repository](../src/opsdesk/db/repositories/analysis.py) counts new jobs
over the last hour using PostgreSQL time. All job states count. Limits apply
per user within the organization (`OPSDESK_ANALYSIS_USER_HOURLY_LIMIT`, default 5)
and across the organization (`OPSDESK_ANALYSIS_ORG_HOURLY_LIMIT`, default 20).
Exhaustion returns 429. A database lock timeout returns 503.

A new request commits the job and outbox row before returning 202.
The receipt includes `job_id`, `organization_id`, `ticket_id`, `created_at`
and `status`. A replay returns 202 for queued or running jobs and 200 for
completed or failed jobs. The `Location` header points to
`GET /organizations/{organization_id}/tickets/{ticket_id}/analysis-jobs/{job_id}`.
That route checks current staff visibility and returns 404 for inaccessible
or mismatched jobs. A successful read returns 200 even for a failed job.
It adds start and finish times, a safe error on failure and the current
review state when a completed job has a matching suggestion.

The [worker test](background-jobs.md#analysis-delivery-test) exercises these
states through Redis with a fake provider. Normal environments still leave
analysis jobs queued. Staff review is planned as
`POST /organizations/{organization_id}/tickets/{ticket_id}/suggestions/{suggestion_id}/decision`
with only an accepted or rejected decision.

## Analysis job storage

[Revision d12026d00104](../migrations/versions/d12026d00104_create_analysis_jobs_and_outbox.py)
adds [analysis jobs and their outbox](../src/opsdesk/db/models/analysis.py).
The current synchronous suggestion service still supplies an independent job UUID.
Existing suggestion rows have no foreign key to the new jobs table.

- Each organization and user pair can use an idempotency key once. Keys contain
  1–128 printable characters without whitespace. A second ticket using the same
  key in that scope also violates the unique constraint. The request handler
  checks current access before distinguishing a retry from a conflict.
- The requesting membership must match both the user and the organization.
  The ticket must belong to the same organization. Active membership, role
  and visibility remain application checks.
- A job starts in `queued`. A completed job requires start and finish times.
  Failure requires a finish time and an allowed code. Dispatch can fail before
  execution starts. Applications can map codes to safe messages.
- A job can have at most one outbox row. The caller must insert both rows in
  one transaction. A fresh session can then read `queued` and `pending`
  together. The outbox tracks claims, leases, publication and up to three
  dispatch attempts. Publication alone gives no evidence of worker completion.

The [storage tests](../tests/integration/test_analysis_jobs.py) exercise direct
writes, independent reads and rollback. To run only these tests, use the
[guarded local test configuration](development.md#database-configuration-and-test-execution)
on the empty, disposable `opsdesk_product_test` database. Run the suite alone.
It clears product test rows.

```sh
PYTEST_ADDOPTS="-v -k 'test_analysis_jobs or test_analysis_api'" .venv/bin/python scripts/ci/run_postgresql.py data
```

## Saving and reading a suggestion

Use [TicketSuggestionService](../src/opsdesk/tickets/suggestion_service.py)
with the [SQLAlchemy repository](../src/opsdesk/db/repositories/ticket_suggestions.py)
and a ticket transaction bound to the same dedicated synchronous Session.

1. Call `prepare` with the authenticated actor, organization, ticket and
   server-generated job UUID. It checks active staff access and requires an
   open or in-progress ticket. It returns a frozen ticket snapshot after
   releasing the transaction and locks. Keep this snapshot inside the backend.
2. Run the provider outside the transaction. Only send the required ticket
   text. Skip persistence on refusal, incomplete output or validation failure.
   The workflow validates the five suggestion fields, measures elapsed time
   and reads the returned model and available usage from the SDK response.
   The backend supplies the prompt version.
3. Call `save_pending` with the original snapshot and validated suggestion.
   The service revalidates the result and checks authorization again under lock.
   A changed ticket, including a changed update timestamp, raises
   `StaleSuggestionError`. A fresh analysis needs a new snapshot.
   The repository flushes the insert. The service commits or rolls back.
   The ticket and its priority remain unchanged.
4. Call `get_for_ticket` with the authenticated actor, organization, ticket
   and suggestion IDs. One query checks active staff visibility and all three
   resource IDs. Missing and unauthorized records both return `None`.
   Staff can read historical suggestions after a ticket closes.

The snapshot covers the ticket row. Related comments have their own lifecycle.
The pending record retains the original priority for later review. Staff
acceptance and rejection remain separate work.

## Analysis worker transactions

The [worker](../src/opsdesk/jobs/analysis.py) owns its transactions. It
shares the synchronous access checks and repository. Calling the synchronous
service's commit inside the worker would make the suggestion visible before
the job could finish.

1. Lock a queued job by UUID. Recheck the user, organization, original
   membership, staff role, ticket visibility and state. Commit either a
   terminal failure or `running` with a start time. Keep a frozen ticket.
2. Close the session. Pass only the title and description to the simulated
   provider. Validate the returned suggestion. A timeout yields
   `outcome_unknown` because the provider might have received the request.
3. Lock the running job in a fresh transaction. Repeat the access checks
   and compare the ticket row, including `updated_at`, with the snapshot.
   On success, flush the pending suggestion and commit it together with
   `completed`. On revocation or a stale ticket, discard the result.
   A persistence error rolls back both writes before the worker attempts
   to record `internal_error` in a fresh transaction.

The [transaction tests](../tests/integration/test_analysis_worker.py)
change access from a second session during a call and inject an error after
the insert flush. A stopped worker can still strand a running job. Recovery
and concurrent delivery need separate checks.

The [service tests](../tests/test_ticket_suggestion_service.py) exercise
permission changes and validation. The [PostgreSQL tests](../tests/integration/test_ticket_suggestion_service.py)
cover scoped access, intervening updates, duplicate jobs and a failure between
flush and commit. Run the guarded data suite described above.

## Reproduce the suggestion workflow

The [synchronous workflow](../src/opsdesk/tickets/suggestion_workflow.py)
connects preparation, provider validation and storage. The
[ten integration cases](../tests/integration/test_ticket_suggestion_workflow.py)
use the real SDK with an in-memory HTTP transport. The transport checks that
the writer has released its transaction and receives only the ticket title
and description as case input. No live provider credentials are required.

Use the [test settings](development.md#database-configuration-and-test-execution)
for the dedicated, disposable local `opsdesk_product_test` database. The test
fixture clears product tables before and after each case. Run the suite alone.

```sh
env -u OPENAI_API_KEY -u OPENAI_MODEL PYTEST_ADDOPTS="-vv -s -k test_suggestion_workflow" .venv/bin/python scripts/ci/run_postgresql.py data
```

- A, B and J commit one pending suggestion each. A separate session checks
  the initial priority, model and usage, review fields and scoped staff read.
- C rejects an invalid priority and H handles refusal before an insert.
- D through G deny the request before any provider call.
- I observes the flushed row inside the writer transaction, then raises an
  application error before commit. A new session finds zero rows after rollback.

Each case starts independently and compares all ticket fields after the run.
The printed IDs come from the database. The data suite also runs Alembic
schema comparison. The demo does not start a worker or accept a suggestion.

## Comparing prompts on development cases

Run the offline preview and the synthetic scoring tests from the repository root.

```sh
.venv/bin/python scripts/evaluate_suggestions.py
.venv/bin/python -m pytest -q tests/test_suggestion_evaluation.py
```

The [runner](../scripts/evaluate_suggestions.py) uses the product instructions
as V1. The V2 candidate adds guidance on current impact, hypothetical actions,
quoted interface text and priority thresholds. Each of the 24 development
tickets supplies the same input to both prompts. The six held-out IDs remain
reserved. Keep the dataset and prompt revision with any measured report.

For a separately budgeted live comparison, configure `OPENAI_MODEL` and
`OPENAI_API_KEY` locally and pass `--live --max-calls 48` to the runner.
A full comparison makes 48 attempts with SDK retries disabled. The limit
counts calls. Actual cost depends on the model and token usage. HTTP 400,
401, 402, 403, 404 or 429 stops the comparison early. A second run starts
from the beginning and can incur additional charges.

The JSON report includes case IDs, decisions and outcomes. Each prompt has
a mean and nearest-rank p95 duration for the SDK request and local validation.
Usage totals include reported values on unsuccessful outputs. Missing values
have separate counts. Cached tokens are a subset of input tokens.

For manual review, add `--save-local` to the same live command. Each run
creates a private subdirectory under the Git-ignored `.eval-results/` directory.
The runner appends one record per attempt to `attempts.jsonl`. It includes
validated summaries and reasons for TR-010, EN-005, EN-011 and EN-012 only.
Check whether each summary preserves the current impact, speaker, time and
hypothetical actions. Review these four pairs separately from label scores.
A completed run writes `report.json` with the decisions and prints aggregate
scores and changes. The runner leaves the ticket database untouched. Keep
local files out of version control.

The [scorer](../scripts/score_suggestions.py) includes missing predictions
in the accuracy denominator for every field. A missing prediction on an
expected urgent ticket counts as a false negative. Precision uses the number
of predicted urgent tickets. Recall uses all six expected urgent tickets,
including the long and misleading cases. An empty denominator yields JSON
`null`. For pooled precision, sum true positives and false positives across
runs before dividing. Compare each field's improved and regressed IDs even
when totals match. The offline transport test deliberately scripts one of
each to verify that behavior.

## Category vocabulary

Choose the feature the user is trying to use or change. When a symptom
appears on another screen, check which feature is affected and what the
user can still do. In TR-006 the old profile photo appears beside ticket
comments. The user can still comment and manage tickets, so the photo
belongs to `account_preferences`. The report leaves the cause unknown.

| Category | Scope | Development examples |
| --- | --- | --- |
| `authentication` | Sign-in, session access and password changes. | TR-003, EN-005, EN-007, EN-008 |
| `account_preferences` | Personal settings such as display language, signature, time zone and profile photo. | EN-002, TR-005, TR-006 |
| `notifications` | Message frequency, delivery and confirmation emails, including digest preferences. | TR-001, EN-004, EN-006 |
| `ticket_management` | Listing, filtering, assigning, replying, merging and managing watchers. | TR-002, EN-001, EN-003, TR-004, TR-007, TR-008 |

Keep the filter name in the summary or reason. Revisit a separate
`ticket_filtering` category if it would change routing or support a distinct
reporting need. Overlapping labels make the same case harder to label consistently.

## Evidence for priority and review

- **EN-006** · `medium`. Missing assignment emails force manual dashboard
  checks. The user can still find tickets and reply.
- **TR-007** · `high`. The user cannot reply to any assigned ticket and has
  14 requests waiting. Other staff can reply.
- **EN-007** · `low`. The user requests password change instructions after
  signing in successfully and reports no suspicious activity.

- **TR-002** · `medium`, review required. The Open view is empty and records
  reappear after clearing the filter. Ask whether any visible record has Open
  status and who else is affected. An empty result alone cannot establish a defect.
  The validator rejects `super_urgent`. It accepts `urgent`, which conflicts with
  the expected priority for this case.
- **EN-001** · `urgent`, no extra classification review. All 18 agents in one
  organization report a 500 on every assignment or reply attempt. The 25 minutes
  refer only to the absence of new tickets in the queue. The cause is unknown.
- **EN-003** · `medium`, review required. The browser froze before confirmation.
  Verify the merge result before describing either ticket as merged.
