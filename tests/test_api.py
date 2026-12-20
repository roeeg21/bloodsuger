import os
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

from app import app
from suger_reading import normalize

TOKEN = "x" * 48
DEVICE = "y" * 48


def record(age=0):
    return dict(measured_at=(datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat(),
                glucose_mg_dl=103, trend="steady")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DEXCOM_SYNC_TOKEN": TOKEN,
                                           "DEXCOM_DEVICE_TOKEN": DEVICE}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = app.test_client()

    def test_authentication(self):
        with patch("suger_reading.get_readings") as source:
            for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer "+DEVICE}):
                self.assertEqual(self.client.get("/api/v1/readings", headers=headers).status_code, 401)
            source.assert_not_called()
        self.assertEqual(self.client.get("/").status_code, 401)
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_missing_secrets_fail_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.client.get("/api/v1/readings", headers={"Authorization":"Bearer "+TOKEN}).status_code, 401)

    def test_history_and_freshness(self):
        with patch("suger_reading.get_readings", return_value=[record(300)]):
            response = self.client.get("/api/v1/readings", headers={"Authorization":"Bearer "+TOKEN})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json["fresh"])
            self.assertIn("no-store", response.headers["Cache-Control"])
        with patch("suger_reading.get_readings", return_value=[record(1800)]):
            self.assertFalse(self.client.get("/api/v1/readings", headers={"Authorization":"Bearer "+TOKEN}).json["fresh"])
        with patch("suger_reading.get_readings", return_value=[]):
            self.assertFalse(self.client.get("/api/v1/readings", headers={"Authorization":"Bearer "+TOKEN}).json["fresh"])

    def test_legacy_and_stale(self):
        headers = {"Authorization":"Bearer "+DEVICE}
        with patch("suger_reading.get_glucose_reading", return_value=record()):
            self.assertEqual(self.client.get("/", headers=headers).json["Glucose"], 103)
        with patch("suger_reading.get_glucose_reading", return_value=record(1800)):
            self.assertEqual(self.client.get("/", headers=headers).status_code, 503)

    def test_error_is_sanitized(self):
        with patch("suger_reading.get_readings", side_effect=RuntimeError("sensitive detail")):
            response = self.client.get("/api/v1/readings", headers={"Authorization":"Bearer "+TOKEN})
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("sensitive detail", response.get_data(as_text=True))

    def test_epoch_normalization(self):
        class Reading:
            json = {"WT": "Date(1691455258000)"}
            value = 85
            trend_description = "steady"
        self.assertEqual(normalize(Reading())["measured_at"], "2023-08-08T00:40:58+00:00")


if __name__ == "__main__":
    unittest.main()
