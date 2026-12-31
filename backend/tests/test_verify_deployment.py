"""Verify fail-closed origin parsing and liveness/proxy failure handling offline."""
import argparse

import httpx
import pytest

from scripts.verify_deployment import origin, verify


@pytest.mark.parametrize("value", ["http://example.com", "https://user:pass@example.com",
                                  "https://example.com/api", "https://example.com?secret=1"])
def test_origin_rejects_unsafe_targets(value):
    with pytest.raises(argparse.ArgumentTypeError):
        origin(value)


def test_origin_accepts_local_and_https():
    assert origin("https://example.com/") == "https://example.com"
    assert origin("http://127.0.0.1:8000") == "http://127.0.0.1:8000"


def test_bad_health_never_proceeds_to_other_routes():
    seen = []

    def transport(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"status": "ok", "service": "wrong"})

    with httpx.Client(base_url="https://example.com", transport=httpx.MockTransport(transport)) as client:
        with pytest.raises(ValueError, match="health"):
            verify(client)
    assert seen == ["/health"]
