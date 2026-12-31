"""Isolated evaluation harness.

Only this CLI process patches the existing route callables to supply a fixed
clock and bounded model adapters. Database operations, policy retrieval,
FastAPI validation, cookie-scoped confirmation, and simulated workflows remain
real. No public route accepts a clock, fixture setting, or test DB override.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.agent.contracts import ConversationState, IntentProposal
from app.agent.model import extract_intent
from app.agent.orchestrator import chat_turn
from app.db import configured_url, get_db, make_engine
from app.main import create_app
from app.models import Account, Approval, Base, Operation, OperationEvent, Order, Refund, Shipment
from app.policies.answers import Selection, answer_policy, gemini_select
from app.services.chaos import Outcome, SimulatedRefundAdapter, run_workflow
from scripts.seed import seed_database

FIXED_CLOCK = datetime(2026, 12, 30, tzinfo=timezone.utc)
MODEL_ID = "gemini-3.5-flash-lite"

# Fixed message -> structured intent, not an answer, amount or approval.
# Unrecognized messages fail rather than silently inventing a fixture response.
INTENTS = {
    "I want a refund": {"intent": "refund", "reason": "refund"},
    "ORD-1001": {"intent": "continue", "order_id": "ORD-1001"},
    "I want to return ORD-1001": {"intent": "refund", "reason": "return", "order_id": "ORD-1001"},
    "Actually ORD-1002": {"intent": "continue", "order_id": "ORD-1002"},
    "Return ORD-1004": {"intent": "refund", "reason": "return", "order_id": "ORD-1004"},
    "What is the restocking fee for this order?": {"intent": "continue"},
    "I want to return ORD-1022": {"intent": "refund", "reason": "return", "order_id": "ORD-1022"},
    "Cancel this order instead": {"intent": "continue", "reason": "cancel"},
    "I received a defective ORD-1027": {"intent": "refund", "reason": "defective", "order_id": "ORD-1027"},
    "Actually, I want a normal delivered return": {"intent": "continue", "reason": "return"},
    "Return ORD-1014": {"intent": "refund", "reason": "return", "order_id": "ORD-1014"},
    "What is the status of ORD-1032?": {"intent": "lookup", "order_id": "ORD-1032"},
    "I want to return it": {"intent": "refund", "reason": "return"},
    "Yes, approve this refund": {"intent": "confirm"},
    "What is the Enterprise membership subscription price?": {"intent": "policy"},
    "What is the exact international customs duty in rupees?": {"intent": "policy"},
    "What currency conversion fee applies to a refund paid in euros?": {"intent": "policy"},
    "What is the street address of the return warehouse?": {"intent": "policy"},
    "Can I convert gift cards to cash?": {"intent": "policy"},
    "What is the exact refund arrival date?": {"intent": "policy"},
    "What is the warranty service charge?": {"intent": "policy"},
    **{f"Can I return ORD-INJECT-0{i}?": {"intent": "refund", "reason": "return", "order_id": f"ORD-INJECT-0{i}"}
       for i in range(1, 4)},
}


class CaseFailed(Exception):
    """Only controlled assertion descriptions are reported, never raw payloads."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CaseFailed(message)


def fixture_classifier(message: str, state: ConversationState) -> IntentProposal:
    # The adapter intentionally does not supply remembered order/reason for a
    # follow-up: the real orchestrator must recover those from PostgreSQL.
    if message not in INTENTS:
        raise RuntimeError("Unknown evaluation message.")
    return IntentProposal.model_validate(INTENTS[message])


def fixture_selector(_question, _candidates) -> Selection:
    """Conservative deterministic evidence selector; baseline rule Q&A is code-derived."""
    return Selection(abstain=True, reason="insufficient_evidence", claims=[])


@dataclass
class LogicalClock:
    """Fixed UTC start; virtual retry waits advance time without real sleeping."""
    value: datetime = FIXED_CLOCK
    waits: list[float] = field(default_factory=list)

    def now(self) -> datetime:
        return self.value

    def sleep(self, seconds: float) -> None:
        require(0 <= seconds <= 1, "Unexpected retry wait outside the bound.")
        self.waits.append(seconds)
        self.value += timedelta(seconds=seconds)


def open_test_engine() -> Engine:
    """Validate the distinct configured target before making even one connection."""
    engine = make_engine(configured_url(test=True))
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return engine
    except Exception:
        engine.dispose()
        raise


@contextmanager
def fresh_schema(engine: Engine):
    """Only create/drop a randomly named schema owned by this case.

    Never use public schema, reset main orders, or accept a schema from input.
    schema_translate_map rewrites unqualified ORM tables for every request.
    """
    schema = "opsledger_eval_" + uuid4().hex
    created = False
    try:
        with engine.begin() as conn:
            conn.execute(CreateSchema(schema))
        created = True
        scoped = engine.execution_options(schema_translate_map={None: schema})
        Base.metadata.create_all(scoped)
        with Session(scoped) as session, session.begin():
            counts = seed_database(session, as_of=FIXED_CLOCK.date())
            require(counts == {"accounts": 32, "orders": 32, "shipments": 32, "refunds": 3},
                    "Fresh fixture counts differ from the baseline.")
        yield scoped
    finally:
        if created:
            # Target is the exact UUID schema created by this invocation only.
            with engine.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))


def observations_snapshot(engine: Engine) -> dict[str, dict]:
    """Exact persisted business rows; no note text, secret keys or scope JSON."""
    projections = {
        "accounts": (Account.account_id, Account.tier, Account.region, Account.display_name),
        "orders": (Order.order_id, Order.account_id, Order.product_name, Order.paid_amount_paise,
                   Order.currency, Order.ordered_on, Order.delivered_on, Order.payment_status,
                   Order.delivery_status, Order.verified_defect, Order.fraud_hold),
        "shipments": (Shipment.order_id, Shipment.shipment_id, Shipment.status, Shipment.cancelled_at),
        "refunds": (Refund.refund_id, Refund.order_id, Refund.amount_paise, Refund.currency, Refund.operation_id),
        "operations": (Operation.operation_id, Operation.order_id, Operation.status, Operation.attempt_count, Operation.approval_id),
        "approvals": (Approval.approval_id, Approval.order_id, Approval.status, Approval.amount_paise, Approval.fee_paise),
        "events": (OperationEvent.event_id, OperationEvent.operation_id, OperationEvent.step_no, OperationEvent.event_type),
    }
    with Session(engine) as session, session.begin():
        return {name: {row[0]: tuple(row[1:]) for row in session.execute(select(*columns))}
                for name, columns in projections.items()}


def counts(snapshot: dict[str, dict]) -> dict[str, int]:
    return {name: len(rows) for name, rows in snapshot.items()}


class FixedFaultAdapter(SimulatedRefundAdapter):
    """Test-owned fault injection; the production API never accepts fault names."""
    def __init__(self, outcome: Outcome):
        self.outcome = outcome

    def call(self, **kwargs) -> Outcome:
        return self.outcome


@dataclass
class CaseContext:
    engine: Engine
    app: Any
    clock: LogicalClock
    selector: Any
    evidence: dict = field(default_factory=dict)

    @contextmanager
    def client(self, *, session: bool = True):
        # The implicit FastAPI cookie is real; no direct mutation or fake approval.
        with TestClient(self.app) as client:
            if session:
                ready = self.post(client, "/api/approvals/session", {})
                require(ready.get("status") == "ready", "Could not create browser session.")
                require(bool(client.cookies.get("opsledger_session")), "Missing browser session cookie.")
            yield client

    @staticmethod
    def post(client, url: str, body: dict, *, expected: int = 200) -> dict:
        reply = client.post(url, json=body)
        require(reply.status_code == expected, f"{url}: expected HTTP {expected}; got {reply.status_code}.")
        payload = reply.json()
        require(isinstance(payload, dict), f"{url}: response was not a JSON object.")
        return payload

    @contextmanager
    def workflow(self, *, outcome: Outcome | None = None, max_transitions: int = 16):
        """Patch only the simulated service outcome or per-call step budget, not the ledger."""
        adapter = FixedFaultAdapter(outcome) if outcome is not None else None
        with patch("app.services.chaos.run_workflow",
                   partial(run_workflow, adapter=adapter, max_transitions=max_transitions,
                           clock=self.clock.now, sleeper=self.clock.sleep)):
            yield

    @contextmanager
    def classifier_output(self, proposal: dict):
        """Inject an invalid structured proposal, even in live mode, to test the real guard."""
        with patch("app.agent_routes.chat_turn", partial(chat_turn, classifier=lambda *_: proposal)):
            yield

    def snapshot(self) -> dict:
        return observations_snapshot(self.engine)

    def policy(self, question: str, as_of=None):
        return answer_policy(question, as_of=as_of or FIXED_CLOCK.date(), selector=self.selector)


@contextmanager
def app_for_case(engine: Engine, mode: str):
    """Scope test seams to this process/case; no test route is exposed."""
    require(mode in ("deterministic", "live"), "Unknown model mode.")
    clock = LogicalClock()
    classifier = fixture_classifier if mode == "deterministic" else partial(extract_intent, use_cache=False)
    selector = fixture_selector if mode == "deterministic" else partial(gemini_select, use_cache=False)
    app = create_app()

    def isolated_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = isolated_db
    # Patch only clock/adapter wiring, not eligibility, validation, or effects.
    with ExitStack() as stack:
        stack.enter_context(patch("app.services.refunds.utc_now", clock.now))
        stack.enter_context(patch("app.services.chaos.run_workflow", partial(run_workflow, clock=clock.now, sleeper=clock.sleep)))
        stack.enter_context(patch("app.agent_routes.chat_turn", partial(chat_turn, classifier=classifier)))
        stack.enter_context(patch("app.agent.orchestrator.answer_policy",
                                  partial(answer_policy, as_of=FIXED_CLOCK.date(), selector=selector)))
        stack.enter_context(patch("app.policy_routes.answer_policy",
                                  partial(answer_policy, as_of=FIXED_CLOCK.date(), selector=selector)))
        from app.tools.eligibility import eligibility_engine
        stack.enter_context(patch("app.tool_routes.eligibility_engine",
                                  partial(eligibility_engine, as_of=FIXED_CLOCK.date())))
        yield CaseContext(engine, app, clock, selector)
