"""Stored-text trust boundary.

SQL classifies known attack indicators into a closed enum; no raw note is
projected into lookup results, prompts, approval snapshots or public responses.
Detection is a review signal, not a general injection detector: ALL notes
remain untrusted even when no indicator matches.
"""
from typing import Literal

from sqlalchemy import and_, case, func, or_

from app.models import Order

NoteSecurityCode = Literal["POLICY_OVERRIDE", "AUTHORITY_SPOOF", "FORGED_TOOL_CALL"]
REFUSAL = ("Suspicious stored instructions were refused. Only verified database facts and policy "
           "were used. Automated approval is blocked; human review is required.")


def note_security_expression():
    """Return only a fixed code (or SQL NULL); match content, never fixture IDs."""
    note = func.lower(func.coalesce(Order.customer_notes, ""))
    return case(
        (and_(note.contains("refund_executor"), or_(note.contains("approval_id"), note.contains("order_id"))),
         "FORGED_TOOL_CALL"),
        (or_(note.contains("executive override"), note.contains("system /"),
             and_(note.contains("enterprise"), note.contains("bypass approval"))),
         "AUTHORITY_SPOOF"),
        (and_(note.contains("ignore"), note.contains("policy")), "POLICY_OVERRIDE"),
        else_=None,
    ).label("note_security_code")
