"""Read authoritative order/account/shipment/refund facts in one SQL query.

Only explicit columns and a fixed SQL-derived note indicator enter the tool context. Stored customer notes and
approval/idempotency credentials never enter the model's data boundary.
"""

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Account, Operation, Order, Refund, Shipment
from app.security import note_security_expression
from app.tools.contracts import LookupError, LookupResult, LookupSuccess, OrderFacts, OrderLookupInput


def order_lookup(session: Session, request: OrderLookupInput, *, account_scope: str | None = None) -> LookupResult:
    """Read-only lookup; optional account scope must come from trusted server context.

    The public demo has synthetic records and no account authentication yet.
    A supplied server scope deliberately returns the same not-found result as
    an unknown order, rather than leaking another account's existence.
    """
    # A prior non-compensated operation must be reconciled, not treated as a
    # fresh refund opportunity. Use EXISTS to avoid duplicating order rows.
    blocking_operation = (select(Operation.operation_id)
                          .where(Operation.order_id == Order.order_id, Operation.status != "COMPENSATED")
                          .correlate(Order).exists().label("has_blocking_operation"))
    stmt = (select(Order.order_id, Order.account_id, Order.product_name, Account.tier, Account.region,
                   Order.paid_amount_paise, Order.currency, Order.ordered_on, Order.delivered_on,
                   Order.payment_status, Order.delivery_status, Order.verified_defect, Order.fraud_hold,
                   Shipment.shipment_id, Shipment.status.label("shipment_status"), Refund.refund_id,
                   blocking_operation, note_security_expression())
            .join(Account, Account.account_id == Order.account_id)
            .outerjoin(Shipment, Shipment.order_id == Order.order_id)
            .outerjoin(Refund, Refund.order_id == Order.order_id)
            .where(Order.order_id == request.order_id))
    if account_scope is not None:
        stmt = stmt.where(Order.account_id == account_scope)
    try:
        row = session.execute(stmt).mappings().one_or_none()
        if row is None:
            return LookupError(code="ORDER_NOT_FOUND", message="Order not found in the available account scope.")
        return LookupSuccess(order=OrderFacts.model_validate(dict(row)))
    except ValidationError:
        return LookupError(code="INVALID_ORDER_FACTS", message="Order facts are incomplete or invalid; human review is required.")
    except SQLAlchemyError:
        # Do not expose SQL, connection details, or customer data in errors.
        return LookupError(code="DATABASE_UNAVAILABLE", message="Order database is temporarily unavailable; human review is required.")
