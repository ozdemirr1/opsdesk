# Relational ERD

The diagram shows the ten application tables through Alembic revision
`d12026d00104`. It covers keys and relationships in source. See the
[relational model](relational-model.md) for column rules and
[project status](project-status.md) for dated environment checks.
Attachment metadata remains a [design proposal](relational-model.md#attachments).

```mermaid
erDiagram
    USERS ||..o{ ORGANIZATION_MEMBERSHIPS : has
    ORGANIZATIONS ||..o{ ORGANIZATION_MEMBERSHIPS : contains
    ORGANIZATIONS ||..o{ TICKETS : owns
    ORGANIZATION_MEMBERSHIPS ||..o{ TICKETS : "requests (requester)"
    ORGANIZATION_MEMBERSHIPS ||..o{ TICKETS : "creates (creator)"
    ORGANIZATION_MEMBERSHIPS |o..o{ TICKETS : "is assigned to (assignee)"
    TICKETS ||..o{ COMMENTS : has
    ORGANIZATION_MEMBERSHIPS ||..o{ COMMENTS : authors
    TICKETS ||..o{ NOTIFICATION_EVENTS : emits
    NOTIFICATION_EVENTS ||--o| NOTIFICATION_RESULTS : records
    TICKETS ||..o{ ANALYSIS_JOBS : targets
    ORGANIZATION_MEMBERSHIPS ||..o{ ANALYSIS_JOBS : requests
    ANALYSIS_JOBS ||..o| ANALYSIS_OUTBOX : schedules
    TICKETS ||..o{ TICKET_SUGGESTIONS : receives
    ORGANIZATION_MEMBERSHIPS |o..o{ TICKET_SUGGESTIONS : reviews

    USERS {
        bigint user_id PK
    }
    ORGANIZATIONS {
        bigint organization_id PK
    }
    ORGANIZATION_MEMBERSHIPS {
        bigint membership_id PK
        bigint user_id FK
        bigint organization_id FK
    }
    TICKETS {
        bigint ticket_id PK
        bigint organization_id FK
        bigint requester_membership_id FK
        bigint creator_membership_id FK
        bigint assignee_membership_id FK "Nullable"
    }
    COMMENTS {
        bigint comment_id PK
        bigint organization_id FK
        bigint ticket_id FK
        bigint author_membership_id FK
    }
    NOTIFICATION_EVENTS {
        uuid event_id PK
        bigint organization_id FK
        bigint ticket_id FK
    }
    NOTIFICATION_RESULTS {
        uuid event_id PK, FK
    }
    ANALYSIS_JOBS {
        uuid job_id PK
        bigint organization_id FK
        bigint ticket_id FK
        bigint user_id FK
        bigint requested_by_membership_id FK
        text idempotency_key
    }
    ANALYSIS_OUTBOX {
        uuid outbox_id PK
        bigint organization_id FK
        uuid job_id FK, UK
    }
    TICKET_SUGGESTIONS {
        bigint suggestion_id PK
        bigint organization_id FK
        bigint ticket_id FK
        uuid job_id UK
        text review_status
        bigint reviewer_membership_id FK "Nullable"
    }
```

## Reading the Diagram

- The solid line marks the shared primary key of a notification result and
  its event. Other relationships use independent row identities.
- Each membership has exactly one User and one Organization. The diagram shows
  the general FK cardinality of zero or more memberships per Organization; the
  stronger rule requiring an active Organization to have one active owner is
  conditional and is documented separately.
- Each Ticket has exactly one Organization, requester, and creator, and zero or
  one current assignee. A membership may participate in many Tickets in each role.
- Each comment has a ticket and an author membership.
- Each suggestion belongs to one ticket. A pending row has no reviewer or
  review time. Accepted and rejected rows require both. The schema supports
  these states while the current service stops at pending storage.
- The unique job UUID limits stored rows to one per job. It is supplied by
  the synchronous caller. The suggestion UUID has no foreign key to analysis jobs.
  See the [suggestion contract](ticket-suggestions.md#postgresql-storage).
- Repeated FK markers do not define composite groups. All participant relationships
  include the same organization_id as the record's parent context.

## Composite Groups

| Table | UNIQUE group | Purpose |
| --- | --- | --- |
| organization_memberships | (user_id, organization_id) | One membership per User-Organization pair across states |
| organization_memberships | (organization_id, membership_id) | Target for organization-scoped participant FKs |
| tickets | (organization_id, ticket_id) | Target for organization-scoped child FKs |
| organization_memberships | (organization_id, membership_id, user_id) | Requesting user and membership must match |
| analysis_jobs | (organization_id, user_id, idempotency_key) | Deduplicate a request across tickets |
| analysis_jobs | (organization_id, job_id) | Target for the outbox FK |

The composite keys containing a primary key support scoped foreign keys.
See the [foreign key inventory](relational-model.md#foreign-key-inventory) for the
exact source/target column pairs. Every listed FK uses ON DELETE RESTRICT.

The owner partial unique index, role/status CHECKs, active-state checks, operation
permissions, immutable application fields, and transaction protocol are not encoded
by the relationship lines. An ERD alone is not the complete authorization design.


## 3 December 2026 — notification persistence addition

Revision `a72026d00101` follows the Comment schema. `notification_events` has a
UUID event primary key and a composite `(organization_id, ticket_id)` foreign key
to Tickets, with RESTRICT deletion. `notification_results` uses the event UUID as
both primary key and RESTRICT foreign key, recording completion time. One event
has zero or one result; one Ticket can have multiple distinct events. There is
no separately committed completion marker or external email side effect.
See [background jobs](background-jobs.md) for transactional behavior and evidence.
Earlier checkpoints above are historical, not current hosted-state assertions.


Revision `b82026d00102` (planned 28 November) adds dispatch lifecycle metadata to
notification_events without changing its relationship to Tickets or results.
Claim tokens/leases fence stale updates, while attempts/replay counts support
bounded recovery. See the dispatcher section in [background jobs](background-jobs.md).


## Historical design baseline — 28 October 2026

The 9 September design included attachment metadata. By 28 October, revision
`84c2f9a17d60` included comment storage on the guarded test database.
The 29 October hosted release verified that schema. At the October checkpoint,
the comment service and form were pending. See the
[November release evidence](project-status.md#historical-verification--november-release).
