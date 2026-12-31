"""Read-only typed tools HTTP surface; confirmation has a separate router."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.tools.contracts import EligibilityDecision, EligibilityInput, LookupResult, OrderLookupInput
from app.tools.eligibility import eligibility_engine
from app.tools.lookup import order_lookup


from app.audit import AuditedRoute

router = APIRouter(route_class=AuditedRoute, prefix="/api/tools", tags=["read-only tools"])


@router.post("/order_lookup", response_model=LookupResult)
def lookup(body: OrderLookupInput, db: Session = Depends(get_db)) -> LookupResult:
    """POST sends a structured query body, not a database mutation."""
    return order_lookup(db, body)


@router.post("/eligibility_engine", response_model=EligibilityDecision)
def eligibility(body: EligibilityInput, db: Session = Depends(get_db)) -> EligibilityDecision:
    """Return a quote/denial; execution requires the separate confirm endpoint."""
    return eligibility_engine(db, body)
