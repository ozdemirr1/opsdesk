# Ticket suggestion contract · v1

The [Pydantic model](../src/opsdesk/tickets/suggestion.py) requires five fields.
The [development cases](../evals/ticket_summaries/v1.json) provide the label examples.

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

OpsDesk owns review status. Every new
suggestion starts as `pending`, including when `needs_human_review` is false.
An authorized reviewer can accept or reject it. Only acceptance can apply
the proposed priority to the ticket.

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

## Category vocabulary

Choose the operation where the user reports the problem or requests a change.
Use downstream consequences to assess impact.

| Category | Scope | Development examples |
| --- | --- | --- |
| `authentication` | Sign-in and session access. A sign-in failure can prevent ticket creation. | TR-003 |
| `account_preferences` | Personal settings such as display language and signature. | EN-002 |
| `notifications` | Message frequency, delivery and confirmation emails, including digest preferences. | TR-001, EN-004 |
| `ticket_management` | Listing, filtering, assigning, replying, merging and managing watchers. | TR-002, EN-001, EN-003, TR-004 |

Keep the filter name in the summary or reason. Revisit a separate
`ticket_filtering` category if it would change routing or support a distinct
reporting need. Overlapping labels make the same case harder to label consistently.

## Evidence for priority and review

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
