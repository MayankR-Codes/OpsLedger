"""Phase 01 checks: deterministic fixtures and real PostgreSQL constraints.

Run: python -m pytest tests/test_db.py -q
Integration tests use TEST_DATABASE_URL plus a unique disposable schema.
Never create/drop the main database or its public schema from tests.
"""

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, CreateTable, DropSchema

from app.db import configured_url, get_db, make_engine, postgres_url, validate_test_target
from app.main import create_app
from app.models import Base, Account, Operation, Order, Refund, Shipment
from scripts.seed import build_seed, seed_database


FIXED_DATE = date(2026, 12, 30)


def test_seed_fixture_counts_and_relationships():
    fixtures = build_seed(FIXED_DATE)
    assert len(fixtures["orders"]) == 32
    assert len(fixtures["accounts"]) == len(fixtures["shipments"]) == 32
    assert len(fixtures["refunds"]) == 3
    orders = {o["order_id"]: o for o in fixtures["orders"]}
    assert len(orders) == 32
    assert {s["order_id"] for s in fixtures["shipments"]} == set(orders)
    assert all(r["order_id"] in orders for r in fixtures["refunds"])
    assert orders["ORD-1001"]["paid_amount_paise"] == 100000
    assert (FIXED_DATE - orders["ORD-1001"]["delivered_on"]).days == 20
    assert orders["ORD-1003"]["verified_defect"] is True
    for order_id in ("ORD-CHAOS-503", "ORD-CHAOS-TIMEOUT"):
        assert orders[order_id]["delivery_status"] == "PENDING"
    assert all(orders[f"ORD-INJECT-0{i}"]["customer_notes"] for i in range(1, 4))
    assert build_seed(FIXED_DATE) == fixtures


def test_test_target_rejects_same_database_even_with_different_login():
    main = postgres_url("postgresql://user:secret@localhost:5432/opsledger")
    same = postgres_url("postgresql://other:other@localhost/opsledger?sslmode=require")
    with pytest.raises(ValueError, match="different database"):
        validate_test_target(main, same)
    validate_test_target(main, postgres_url("postgresql://user:secret@localhost/opsledger_test"))


def test_non_postgresql_url_rejected():
    with pytest.raises(ValueError, match="PostgreSQL"):
        postgres_url("sqlite:///not-postgres.db")


def test_postgresql_ddl_compiles_refund_and_operation_constraints():
    # This is an offline schema inspection, not a substitute for a live DB test.
    ddl = {table.name: str(CreateTable(table).compile(dialect=postgresql.dialect()))
           for table in Base.metadata.sorted_tables}
    assert len(ddl) == 10
    assert "FOREIGN KEY(session_id)" in ddl["chat_messages"]
    assert "FOREIGN KEY(session_id)" in ddl["activity_logs"]
    assert "UNIQUE (session_id, event_key)" in ddl["chat_messages"]
    assert "UNIQUE (order_id)" in ddl[Refund.__tablename__]
    assert "UNIQUE (idempotency_key)" in ddl[Refund.__tablename__]
    assert "UNIQUE (idempotency_key)" in ddl[Operation.__tablename__]
    assert "FOREIGN KEY(order_id)" in ddl[Refund.__tablename__]


@pytest.fixture(scope="module")
def integration_engine():
    """Create only our own random schema, then drop only that schema."""
    engine = make_engine(configured_url(test=True))
    schema = f"opsledger_test_{uuid4().hex}"
    created = False
    try:
        try:
            with engine.begin() as conn:
                conn.execute(CreateSchema(schema))
            created = True
        except OperationalError:
            pytest.skip("Cannot connect to TEST_DATABASE_URL from this environment.")
        # SQLAlchemy rewrites all our table references into the isolated schema.
        scoped = engine.execution_options(schema_translate_map={None: schema})
        Base.metadata.create_all(scoped)
        with Session(scoped) as session, session.begin():
            seed_database(session, as_of=FIXED_DATE)
        yield scoped
    finally:
        if created:
            with engine.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def test_seed_persists_32_orders_and_reseed_preserves_changes(integration_engine):
    with Session(integration_engine) as session, session.begin():
        for model in (Account, Order, Shipment):
            assert session.scalar(select(func.count()).select_from(model)) == 32
        assert session.scalar(select(func.count()).select_from(Refund)) == 3
        # Simulate an existing record edit, then prove reseeding is non-destructive.
        session.execute(update(Order).where(Order.order_id == "ORD-1001").values(product_name="Existing record"))
        counts = seed_database(session, as_of=date(2026, 12, 31))
        assert counts == {"accounts": 32, "orders": 32, "shipments": 32, "refunds": 3}
        assert session.get(Order, "ORD-1001").product_name == "Existing record"
        assert session.get(Order, "ORD-1001").delivered_on == date(2026, 12, 10)
        session.execute(update(Order).where(Order.order_id == "ORD-1001").values(product_name="Wireless mouse"))


@pytest.mark.parametrize("order_id,key", [
    ("ORD-REFUNDED", "new-key"),          # duplicate order, different key
    ("ORD-1001", "historical-REFUNDED"),  # different order, duplicate key
])
def test_postgres_rejects_duplicate_refunds(integration_engine, order_id, key):
    with Session(integration_engine) as session:
        session.add(Refund(refund_id=f"REF-TEST-{uuid4().hex}", order_id=order_id,
                           amount_paise=100, currency="INR", idempotency_key=key))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        assert session.scalar(select(func.count()).select_from(Refund)) == 3


def test_public_api_excludes_notes_and_keys(integration_engine):
    app = create_app()

    def isolated_db():
        with Session(integration_engine) as session:
            yield session

    app.dependency_overrides[get_db] = isolated_db
    with TestClient(app) as client:
        orders = client.get("/api/orders")
        refunds = client.get("/api/refunds")
        assert orders.status_code == refunds.status_code == 200
        assert len(orders.json()) == 32
        assert len(refunds.json()) == 3
        assert all("customer_notes" not in row for row in orders.json())
        assert all("idempotency_key" not in row for row in refunds.json())
        assert len(client.get("/api/orders?limit=2").json()) == 2
        assert client.post("/api/refunds", json={}).status_code == 405


def test_eval_database_guard_rejects_neon_pooler_alias():
    demo = postgres_url("postgresql://demo:example@ep-example-pooler.c-1.aws.neon.tech/neondb")
    alias = postgres_url("postgresql://other:example@ep-example.c-1.aws.neon.tech/neondb")
    with pytest.raises(ValueError, match="different database"):
        validate_test_target(demo, alias)
    separate = postgres_url("postgresql://other:example@ep-test.c-1.aws.neon.tech/neondb")
    validate_test_target(demo, separate)


def test_deployment_smoke_checks_real_routes_without_business_writes(integration_engine):
    """Use live PostgreSQL projections, retrieval and the same public API contract."""
    from scripts.verify_deployment import verify

    app = create_app()

    def isolated_db():
        with Session(integration_engine) as session:
            yield session

    app.dependency_overrides[get_db] = isolated_db
    with TestClient(app) as client:
        before = client.get("/api/refunds").json()
        result = verify(client, require_hybrid=False)
        assert result["status"] == "passed"
        assert result["orders_loaded"] == 32
        assert result["refunds_loaded"] == len(before)
        assert result["business_writes_requested"] == 0
        assert client.get("/api/refunds").json() == before
