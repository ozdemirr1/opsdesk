import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from opsdesk.db.config import IntegrationDatabaseSettings
from opsdesk.db.connection import create_integration_engine

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("OPSDESK_RUN_SCHEMA_TESTS") != "1",
        reason="Requires guarded schema run",
    ),
]


@pytest.mark.parametrize(
    ("revision", "removed"),
    [
        ("c92026d00103", {"analysis_jobs", "analysis_outbox"}),
        ("b82026d00102", {"analysis_jobs", "analysis_outbox", "ticket_suggestions"}),
    ],
)
def test_suggestion_migration_round_trip(request, revision, removed):
    engine = create_integration_engine(IntegrationDatabaseSettings())
    config = Config("alembic.ini")
    try:
        with engine.connect() as connection:
            assert tuple(
                connection.execute(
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
                connection.scalar(
                    text("SELECT version_num FROM public.alembic_version")
                )
                == "d12026d00104"
            )
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM public.ticket_suggestions")
                )
                == 0
            )
            assert (
                connection.scalar(text("SELECT count(*) FROM public.analysis_jobs"))
                == 0
            )
            tables = set(inspect(connection).get_table_names(schema="public"))
        try:
            command.downgrade(config, revision)
            with engine.connect() as connection:
                assert (
                    set(inspect(connection).get_table_names(schema="public"))
                    == tables - removed
                )
                assert (
                    connection.scalar(
                        text("SELECT version_num FROM public.alembic_version")
                    )
                    == revision
                )
                assert "uq_memberships_org_membership_user" not in {
                    item["name"]
                    for item in inspect(connection).get_unique_constraints(
                        "organization_memberships"
                    )
                }
        finally:
            try:
                command.upgrade(config, "head")
                with engine.connect() as connection:
                    assert (
                        set(inspect(connection).get_table_names(schema="public"))
                        == tables
                    )
                command.check(config)
            except Exception:
                request.session.shouldstop = "Suggestion migration restoration failed"
                raise
    finally:
        engine.dispose()
