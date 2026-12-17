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
as `text_format` to `responses.parse`. It returns the parsed suggestion only
for a completed response. The request uses `store=False` and a 1,024-token
output cap. The provider factory sets a 20-second timeout and disables SDK retries.

## Review policy

OpsDesk owns review status. Every new
suggestion starts as `pending`, including when `needs_human_review` is false.
An authorized reviewer can accept or reject it. Only acceptance can apply
the proposed priority to the ticket.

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
