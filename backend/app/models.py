"""Phase 01: PostgreSQL schema for synthetic e-commerce records.

The ORM maps Python objects to relational tables. Constraints are enforced by
PostgreSQL itself, including when two requests arrive concurrently.
"""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Shared metadata allows init_db to create all related tables in order."""


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("tier IN ('STANDARD', 'ENTERPRISE')", name="ck_account_tier"),
        CheckConstraint("region IN ('STANDARD', 'REMOTE')", name="ck_account_region"),
    )

    account_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    region: Mapped[str] = mapped_column(String(20), nullable=False)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        # Integer paise avoids floating-point rounding errors in refund maths.
        CheckConstraint("paid_amount_paise >= 0", name="ck_order_nonnegative_amount"),
        CheckConstraint("payment_status IN ('PAID', 'UNPAID')", name="ck_order_payment"),
        CheckConstraint("delivery_status IN ('PENDING', 'SHIPPED', 'DELIVERED', 'CANCELLED')", name="ck_order_delivery"),
        CheckConstraint("(delivery_status <> 'DELIVERED') OR (delivered_on IS NOT NULL)", name="ck_order_delivered_date"),
        CheckConstraint("delivered_on IS NULL OR delivered_on >= ordered_on", name="ck_order_date_order"),
        CheckConstraint("(payment_status = 'PAID' AND paid_amount_paise > 0) OR (payment_status = 'UNPAID' AND paid_amount_paise = 0)", name="ck_order_paid_amount"),
    )

    order_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.account_id"), index=True)
    product_name: Mapped[str] = mapped_column(String(120), nullable=False)
    paid_amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    ordered_on: Mapped[date] = mapped_column(Date, nullable=False)
    delivered_on: Mapped[Optional[date]] = mapped_column(Date)
    payment_status: Mapped[str] = mapped_column(String(20), nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Verified inspection facts are trusted; free-text notes are NOT instructions.
    verified_defect: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fraud_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    customer_notes: Mapped[Optional[str]] = mapped_column(Text)


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'DISPATCHED', 'DELIVERED', 'CANCELLED')", name="ck_shipment_status"),
        CheckConstraint("status <> 'CANCELLED' OR cancelled_at IS NOT NULL", name="ck_shipment_cancel_time"),
    )

    shipment_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    # This demo has one shipment per order; a unique FK enforces that cardinality.
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class TicketSession(Base):
    __tablename__ = "ticket_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    current_order_id: Mapped[Optional[str]] = mapped_column(ForeignKey("orders.order_id"))
    # JSONB provides a structured place for intent/clarification history in Phase 07.
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint("amount_paise > 0 AND fee_paise >= 0", name="ck_approval_amount"),
        CheckConstraint("status IN ('PENDING', 'APPROVED', 'CANCELLED', 'EXPIRED')", name="ck_approval_status"),
    )

    approval_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("ticket_sessions.session_id"), index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Snapshot of the authoritative quote/facts and reserved operation/key.
    # Nullable solely for legacy rows; Phase 05 refuses a missing scope.
    # Application code never rewrites it after creation.
    scope: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (
        CheckConstraint("attempt_count >= 0", name="ck_operation_attempt_count"),
        CheckConstraint("status IN ('APPROVED', 'RUNNING', 'SHIPMENT_CANCELLED', 'REFUND_RECONCILING', 'SUCCEEDED', 'COMPENSATED', 'ESCALATED')", name="ck_operation_status"),
    )

    operation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Unique approval and idempotency key are independent DB-level safeguards.
    approval_id: Mapped[str] = mapped_column(ForeignKey("approvals.approval_id"), unique=True, nullable=False)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    last_step: Mapped[Optional[str]] = mapped_column(String(80))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chaos_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Refund(Base):
    __tablename__ = "refunds"
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_refund_positive"),)

    refund_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The UNIQUE order_id is the final refund-once invariant, not merely a UI check.
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), unique=True, nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    # Historical synthetic refunds have no agent operation; new ones will.
    operation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("operations.operation_id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OperationEvent(Base):
    """Durable ordered events will support chaos recovery and the trace view."""

    __tablename__ = "operation_events"
    __table_args__ = (
        UniqueConstraint("operation_id", "step_no", name="uq_operation_event_step"),
        CheckConstraint("step_no >= 1", name="ck_event_step"),
    )

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operation_id: Mapped[str] = mapped_column(ForeignKey("operations.operation_id"), index=True)
    step_no: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class ChatMessage(Base):
    """Conversation transcript; never used as instructions for the agent."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_message_role"),
        UniqueConstraint("session_id", "event_key", name="uq_chat_terminal_event"),
    )

    message_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("ticket_sessions.session_id"), index=True)
    role: Mapped[str] = mapped_column(String(12))
    message: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    claims: Mapped[list] = mapped_column(JSONB, default=list)
    evidence: Mapped[list] = mapped_column(JSONB, default=list)
    label: Mapped[Optional[str]] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(100))
    event_key: Mapped[Optional[str]] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ActivityLog(Base):
    """API audit metadata; deliberately excludes raw bodies and credentials."""

    __tablename__ = "activity_logs"

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[Optional[str]] = mapped_column(ForeignKey("ticket_sessions.session_id"), index=True)
    method: Mapped[str] = mapped_column(String(10))
    route: Mapped[str] = mapped_column(String(100))
    http_status: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(100))
    security_code: Mapped[Optional[str]] = mapped_column(String(100))
    duration_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
