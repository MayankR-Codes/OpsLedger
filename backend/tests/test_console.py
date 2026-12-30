"""Phase 09 FastAPI asset and public route contract smoke.

Browser behavior is separately exercised by tests/browser_console.mjs against
an isolated fixture server. These checks use the actual app routing only.
"""
from html.parser import HTMLParser

from fastapi.testclient import TestClient

from app.main import create_app


class ConsoleMarkup(HTMLParser):
    """Collect explicit IDs and presets to catch missing/duplicate control bindings."""
    def __init__(self):
        super().__init__()
        self.ids = []
        self.presets = []
        self.dialogs = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        if "data-preset" in values:
            self.presets.append(values["data-preset"])
        if tag == "dialog":
            self.dialogs.append(values.get("id"))


def test_console_assets_and_control_contract():
    with TestClient(create_app()) as client:
        response = client.get("/")
        assert response.status_code == 200
        markup = ConsoleMarkup()
        markup.feed(response.text)
        assert len(markup.ids) == len(set(markup.ids))
        assert set(markup.presets) == {"tier", "remote", "retry", "timeout", "inject1", "inject2", "inject3"}
        assert markup.dialogs == ["quote"]
        assert {"chat-form", "refund-form", "confirm-button", "discard-button",
                "orders-body", "refunds-body", "trace", "resume-confirmation",
                "refresh-ledger", "chaos-toggle"} <= set(markup.ids)
        css = client.get("/static/console.css")
        js = client.get("/static/approval.js")
        assert css.status_code == js.status_code == 200
        assert "text/css" in css.headers["content-type"]
        assert "javascript" in js.headers["content-type"]
        # No browser-side model credentials or dynamic HTML sink.
        assert "GEMINI_API_KEY" not in response.text + js.text + css.text
        assert ".innerHTML" not in js.text


def test_console_existing_api_surfaces_remain_separated():
    with TestClient(create_app()) as client:
        paths = client.get("/openapi.json").json()["paths"]
    assert "get" in paths["/api/orders"] and "post" not in paths["/api/orders"]
    assert "get" in paths["/api/refunds"] and "post" not in paths["/api/refunds"]
    assert "post" in paths["/api/approvals/confirm"]
    assert "/api/tools/refund_executor" not in paths


def test_backend_only_boots_without_frontend_assets(monkeypatch):
    """Render must start even when only the backend directory is available."""
    from app import main
    monkeypatch.setattr(main, "FRONTEND_DIR", main.FRONTEND_DIR / "not-present")
    with TestClient(main.create_app()) as client:
        assert client.get("/").json()["service"] == "opsledger"
        assert client.get("/health").status_code == 200
        assert client.get("/static/approval.js").status_code == 404
        assert client.get("/openapi.json").status_code == 200
