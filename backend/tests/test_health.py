import unittest

from fastapi.testclient import TestClient

from app.main import app


class TestScaffold(unittest.TestCase):
    def test_health_is_liveness_only(self):
        response = TestClient(app).get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "service": "opsledger"})

    def test_home_page(self):
        response = TestClient(app).get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("OpsLedger", response.text)
        self.assertIn("text/html", response.headers["content-type"])
