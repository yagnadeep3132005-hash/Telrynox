
import unittest

from datetime import datetime, timedelta, timezone

from src.website.ssl_status import classify_ssl_expiry


class TestSSLExpiryClassification(unittest.TestCase):

    def setUp(self):
        self.now = datetime(
            2026, 12, 28, 12, 0, 0,
            tzinfo=timezone.utc
        )

    def test_healthy_certificate(self):
        expiry = self.now + timedelta(days=45)

        result = classify_ssl_expiry(expiry, self.now)

        self.assertEqual(result["ssl_status"], "HEALTHY")
        self.assertEqual(result["days_remaining"], 45)

    def test_warning_certificate(self):
        expiry = self.now + timedelta(days=20)

        result = classify_ssl_expiry(expiry, self.now)

        self.assertEqual(result["ssl_status"], "WARNING")
        self.assertEqual(result["days_remaining"], 20)

    def test_critical_certificate(self):
        expiry = self.now + timedelta(days=5)

        result = classify_ssl_expiry(expiry, self.now)

        self.assertEqual(result["ssl_status"], "CRITICAL")
        self.assertEqual(result["days_remaining"], 5)

    def test_expired_certificate(self):
        expiry = self.now - timedelta(days=2)

        result = classify_ssl_expiry(expiry, self.now)

        self.assertEqual(result["ssl_status"], "EXPIRED")
        self.assertEqual(result["days_remaining"], 0)

    def test_unknown_certificate(self):
        result = classify_ssl_expiry(None, self.now)

        self.assertEqual(result["ssl_status"], "UNKNOWN")
        self.assertIsNone(result["days_remaining"])

    def test_naive_expiry_datetime_rejected(self):
        expiry = datetime(2027, 2, 22)

        with self.assertRaises(ValueError):
            classify_ssl_expiry(expiry, self.now)


if __name__ == "__main__":
    unittest.main(verbosity=2)
