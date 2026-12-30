"""Read-only terminal demo: python -m scripts.check_eligibility ORD-1001 return.

This uses the configured main PostgreSQL database and the server UTC date,
but does not create an approval, cancel a shipment, or write a refund.
"""

import argparse

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.tools.contracts import EligibilityInput
from app.tools.eligibility import eligibility_engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Calculate a read-only refund eligibility quote.")
    parser.add_argument("order_id")
    parser.add_argument("reason", choices=("refund", "return", "defective", "cancel"))
    args = parser.parse_args()
    try:
        request = EligibilityInput(order_id=args.order_id, reason=args.reason)
        with Session(get_engine()) as session:
            decision = eligibility_engine(session, request)
        print(decision.model_dump_json(indent=2))
        return 1 if decision.reason_code == "DATABASE_UNAVAILABLE" else 0
    except (ValidationError, SQLAlchemyError, ValueError, ImportError):
        # Input/configuration failure should not leak a DSN or raw provider error.
        print("Unable to check eligibility. Verify order ID, PostgreSQL connectivity and configuration.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
