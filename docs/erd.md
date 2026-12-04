# Relational ERD

Design baseline: Week 09 Wednesday, 9 September 2026.

This diagram shows physical table identities and relationship columns. The
[relational model](relational-model.md) supplies the remaining fields, composite
key groups, deletion behavior, and limits of database enforcement.
Implementation checkpoint, 28 October: Users, Organizations,
OrganizationMemberships, Tickets and Comments are implemented through source head
`84c2f9a17d60`, verified on the guarded test database and applied to the hosted
deployment (release verified 29 October). The last verified development schema
remains `31be9023cfb2`. Comment service/API and Attachment
storage remain planned.
See [project status](project-status.md) for implementation evidence.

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
    TICKETS ||..o{ ATTACHMENTS : has
    ORGANIZATION_MEMBERSHIPS ||..o{ ATTACHMENTS : uploads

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
    ATTACHMENTS {
        bigint attachment_id PK
        bigint organization_id FK
        bigint ticket_id FK
        bigint uploader_membership_id FK
    }
```

## Reading the Diagram

- Every table has its own surrogate primary key; relationship lines are dashed.
- Each membership has exactly one User and one Organization. The diagram shows
  the general FK cardinality of zero or more memberships per Organization; the
  stronger rule requiring an active Organization to have one active owner is
  conditional and is documented separately.
- Each Ticket has exactly one Organization, requester, and creator, and zero or
  one current assignee. A membership may participate in many Tickets in each role.
- Every Comment and Attachment has exactly one Ticket and one attributed membership.
- Repeated FK markers do not define composite groups. All participant relationships
  include the same organization_id as the record's parent context.

## Composite Groups

| Table | UNIQUE group | Purpose |
| --- | --- | --- |
| organization_memberships | (user_id, organization_id) | One membership per User-Organization pair across states |
| organization_memberships | (organization_id, membership_id) | Target for organization-scoped participant FKs |
| tickets | (organization_id, ticket_id) | Target for organization-scoped child FKs |

The last two groups are structural FK targets, not new business uniqueness rules.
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
