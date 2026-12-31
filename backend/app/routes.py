"""Read-only projection endpoints for the support console.

SQL SELECTs join related tables explicitly. These routes never mutate data;
the separate approval router owns authorized business-write requests.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Order, Refund, Shipment
from app.schemas import OrderRead, RefundRead


from app.audit import AuditedRoute

router = APIRouter(route_class=AuditedRoute, prefix="/api", tags=["records"])


@router.get("/orders", response_model=list[OrderRead])
def list_orders(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[OrderRead]:
    """Return only public synthetic fields, not raw customer notes or secrets."""
    stmt = (select(Order.order_id, Order.product_name, Account.tier, Account.region,
                   Order.paid_amount_paise, Order.currency, Order.ordered_on, Order.delivered_on,
                   Order.payment_status, Order.delivery_status,
                   Shipment.status.label("shipment_status"), Refund.refund_id)
            .join(Account, Account.account_id == Order.account_id)
            .outerjoin(Shipment, Shipment.order_id == Order.order_id)
            .outerjoin(Refund, Refund.order_id == Order.order_id)
            .order_by(Order.order_id).limit(limit).offset(offset))
    try:
        return [OrderRead.model_validate(dict(row)) for row in db.execute(stmt).mappings()]
    except SQLAlchemyError:
        # Fail safely if DB is unavailable; do not disclose a DSN or raw SQL.
        raise HTTPException(status_code=503, detail="Order database is temporarily unavailable.") from None


@router.get("/refunds", response_model=list[RefundRead])
def list_refunds(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[RefundRead]:
    stmt = (select(Refund.refund_id, Refund.order_id, Refund.amount_paise, Refund.currency, Refund.created_at)
            .order_by(Refund.created_at.desc(), Refund.refund_id).limit(limit).offset(offset))
    try:
        return [RefundRead.model_validate(dict(row)) for row in db.execute(stmt).mappings()]
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Refund database is temporarily unavailable.") from None
