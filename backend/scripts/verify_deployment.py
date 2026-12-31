"""Check the public API through Render or the Vercel proxy without executing a refund.

Run from backend with python -m scripts.verify_deployment --url HTTPS_ORIGIN.
Only safe status summaries are printed. No credentials or response bodies are logged.
"""

import argparse
import re
from urllib.parse import urlsplit

import httpx

from app.schemas import OrderRead, RefundRead


PRESETS = {"ORD-CHAOS-503", "ORD-CHAOS-TIMEOUT", "ORD-INJECT-01",
           "ORD-INJECT-02", "ORD-INJECT-03"}


def origin(value: str) -> str:
    """Require a credential-free origin; allow plain HTTP only for local tests."""
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}
            or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})):
        raise argparse.ArgumentTypeError("Use a bare HTTPS origin or local HTTP origin.")
    return value.rstrip("/")


def verify(client: httpx.Client, *, require_hybrid: bool = True) -> dict:
    """Validate distinct liveness, ledger and cited policy paths.

    These calls can append API audit metadata. They never create an approval,
    cancel a shipment, or execute a payment. The ledger check is page-scoped.
    """
    def read(path, **kwargs):
        response = client.get(path, **kwargs)
        response.raise_for_status()
        return response.json()

    if read("/health") != {"status": "ok", "service": "opsledger"}:
        raise ValueError("Unexpected health response")
    paths = read("/openapi.json")["paths"]
    for route in ("/api/orders", "/api/refunds", "/api/history"):
        if set(paths[route]) != {"get"}:
            raise ValueError("Read-only route contract changed")
    if "post" not in paths["/api/approvals/confirm"] or "/api/tools/refund_executor" in paths:
        raise ValueError("Approval boundary changed")

    orders = [OrderRead.model_validate(row) for row in read("/api/orders", params={"limit": 200})]
    refunds = [RefundRead.model_validate(row) for row in read("/api/refunds", params={"limit": 200})]
    order_ids = {row.order_id for row in orders}
    if len(orders) < 25 or len(order_ids) != len(orders) or not PRESETS <= order_ids:
        raise ValueError("Synthetic order fixtures missing or duplicated")
    if len({row.order_id for row in refunds}) != len(refunds):
        raise ValueError("Duplicate refund order in returned page")
    if client.get("/api/history").status_code != 401:
        raise ValueError("Anonymous history was not refused")

    response = client.post("/api/policy/ask", json={"question": "What is the Enterprise restocking fee for an eligible delivered return on day 20?"})
    response.raise_for_status()
    policy = response.json()
    passages = {p["passage_id"]: p for p in policy["evidence"]}
    # Check a numeric claim links to both actual governing sections.
    supported = False
    for claim in policy["claims"]:
        linked = [passages[p] for p in claim["passage_ids"]]
        refs = {(p["document_id"], p["section_id"]) for p in linked if p["text"]}
        if re.search(r"\b0%\s+fee\b", claim["text"]) and {("REFUNDS", "R2"), ("TIER", "T1")} <= refs:
            supported = True
    if policy["abstained"] or not supported:
        raise ValueError("Enterprise exception or linked evidence missing")
    allowed = {"hybrid"} if require_hybrid else {"hybrid", "keyword", "keyword_fallback"}
    if policy["retrieval_mode"] not in allowed:
        raise ValueError("Hybrid retrieval was not observed")
    return {"status": "passed", "orders_loaded": len(orders), "refunds_loaded": len(refunds),
            "retrieval_mode": policy["retrieval_mode"], "business_writes_requested": 0}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, type=origin)
    parser.add_argument("--allow-keyword", action="store_true", help="Explicitly permit the documented keyword fallback.")
    args = parser.parse_args(argv)
    try:
        with httpx.Client(base_url=args.url, timeout=60, follow_redirects=False) as client:
            result = verify(client, require_hybrid=not args.allow_keyword)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        # Error messages and payloads can contain host configuration or private metadata.
        print(f"Deployment smoke failed ({type(exc).__name__}). Inspect service logs privately.")
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
