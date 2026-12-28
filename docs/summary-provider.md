# Standalone ticket summary provider

This single-sentence exercise has a separate output limit and retry policy.
For the five-field triage workflow, see [structured suggestions](ticket-suggestions.md).
Run the examples from the repository root after [backend setup](development.md).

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

The [v1 summary cases](../evals/ticket_summaries/v1.json) contain eight synthetic
development tickets in English and Turkish. Each fact includes a quotation
from the ticket. Run `.venv/bin/python scripts/check_summary_cases.py` to
validate the fields, unique case IDs and source quotations. Pass a JSON path
to check another version. Review candidate summaries by hand for changes in
scope, attribution, outcome and cause.

The [v2 evaluation dataset](../evals/ticket_summaries/v2.json) preserves the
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
Preview the [prompt comparison](ticket-suggestions.md#comparing-prompts-on-development-cases)
offline with `.venv/bin/python scripts/evaluate_suggestions.py`.
