"""Check the standalone API entry point and the read/write boundary."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_api_only_routes():
    """A backend checkout works without a web build or a database connection."""
    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "opsledger"}
        assert client.get("/").json() == {"service": "opsledger", "docs": "/docs", "health": "/health"}
        assert client.get("/static/approval.js").status_code == 404
        assert client.get("/static/console.css").status_code == 404


def test_records_are_read_only_and_confirmation_is_separate():
    with TestClient(create_app()) as client:
        paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/orders", "/api/refunds", "/api/history"):
        assert set(paths[path]) == {"get"}
    assert "post" in paths["/api/approvals/confirm"]
    assert "/api/tools/refund_executor" not in paths
