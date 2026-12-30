"""Phase 01: public response schemas.

Explicit field allowlists prevent accidental exposure of internal notes,
idempotency keys, connection URLs, or approval information.
"""

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class OrderRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    product_name: str
    tier: str
    region: str
    paid_amount_paise: int
    currency: str
    ordered_on: date
    delivered_on: Optional[date]
    payment_status: str
    delivery_status: str
    shipment_status: Optional[str]
    refund_id: Optional[str]


class RefundRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refund_id: str
    order_id: str
    amount_paise: int
    currency: str
    created_at: datetime
