import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from opsdesk.db.config import IntegrationDatabaseSettings
from opsdesk.db.connection import create_integration_engine

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("OPSDESK_RUN_SCHEMA_TESTS") != "1",
        reason="Requires guarded schema run",
    ),
]


def test_dispatch_migration_preserves_existing_event_and_result(request):
    engine = create_integration_engine(IntegrationDatabaseSettings())
    config = Config("alembic.ini")
    event_id = uuid4()
    tables = [
        "analysis_outbox",
        "analysis_jobs",
        "ticket_suggestions",
        "notification_results",
        "notification_events",
        "comments",
        "tickets",
        "organization_memberships",
        "users",
        "organizations",
    ]
    entered = False
    try:
        with engine.connect() as c:
            assert tuple(
                c.execute(
                    text(
                        "SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()"
                    )
                ).one()
            ) == (
                "opsdesk_product_test",
                "opsdesk_product_test_runner",
                "127.0.0.1",
                5432,
            )
            assert (
                c.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == "d12026d00104"
            )
            for table in tables:
                assert (
                    c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
                )
        entered = True
        command.downgrade(config, "a72026d00101")
        with engine.begin() as c:
            user = c.execute(
                text(
                    "INSERT INTO users(email,password_hash) VALUES ('dispatch-migration@example.com','synthetic') RETURNING user_id"
                )
            ).scalar_one()
            org = c.execute(
                text(
                    "INSERT INTO organizations(name) VALUES ('Migration') RETURNING organization_id"
                )
            ).scalar_one()
            member = c.execute(
                text(
                    "INSERT INTO organization_memberships(user_id,organization_id,role) VALUES (:u,:o,'owner') RETURNING membership_id"
                ),
                dict(u=user, o=org),
            ).scalar_one()
            ticket = c.execute(
                text(
                    "INSERT INTO tickets(organization_id,requester_membership_id,creator_membership_id,title,description) VALUES (:o,:m,:m,'Synthetic','Migration') RETURNING ticket_id"
                ),
                dict(o=org, m=member),
            ).scalar_one()
            c.execute(
                text(
                    "INSERT INTO notification_events(event_id,organization_id,ticket_id) VALUES (:e,:o,:t)"
                ),
                dict(e=event_id, o=org, t=ticket),
            )
            c.execute(
                text("INSERT INTO notification_results(event_id) VALUES (:e)"),
                dict(e=event_id),
            )
            before = tuple(
                c.execute(
                    text(
                        "SELECT e.event_id,e.organization_id,e.ticket_id,e.created_at,r.completed_at FROM notification_events e JOIN notification_results r USING(event_id)"
                    )
                ).one()
            )
        command.upgrade(config, "head")
        with engine.connect() as c:
            assert (
                tuple(
                    c.execute(
                        text(
                            "SELECT e.event_id,e.organization_id,e.ticket_id,e.created_at,r.completed_at FROM notification_events e JOIN notification_results r USING(event_id)"
                        )
                    ).one()
                )
                == before
            )
            assert tuple(
                c.execute(
                    text(
                        "SELECT dispatch_state,attempts,total_attempts,replay_count,claim_token,lease_until,published_at FROM notification_events"
                    )
                ).one()
            ) == ("pending", 0, 0, 0, None, None, None)
        command.downgrade(config, "a72026d00101")
        with engine.connect() as c:
            assert (
                tuple(
                    c.execute(
                        text(
                            "SELECT e.event_id,e.organization_id,e.ticket_id,e.created_at,r.completed_at FROM notification_events e JOIN notification_results r USING(event_id)"
                        )
                    ).one()
                )
                == before
            )
    finally:
        if entered:
            try:
                command.upgrade(config, "head")
                with engine.begin() as c:
                    for table in tables:
                        c.execute(text(f"DELETE FROM {table}"))
                command.check(config)
            except Exception:
                request.session.shouldstop = "Dispatch migration restoration failed"
                raise
        engine.dispose()
