import unittest
from unittest.mock import Mock, patch
import requests
import redeye_opie


class OpieTests(unittest.TestCase):
    @patch("redeye_opie.requests.get")
    def test_ping_sends_documented_auth_header(self, get):
        get.return_value = Mock(status_code=200)
        result = redeye_opie.ping("secret-value")
        self.assertTrue(result["ok"])
        get.assert_called_once_with(redeye_opie.PING_URL, headers={"opie-key": "secret-value"}, timeout=10)

    @patch("redeye_opie.requests.get")
    def test_invalid_key_is_not_exposed(self, get):
        get.return_value = Mock(status_code=401)
        result = redeye_opie.ping("bad-secret")
        self.assertFalse(result["ok"])
        self.assertNotIn("bad-secret", result["message"])

    @patch("redeye_opie.requests.get", side_effect=requests.Timeout())
    def test_network_failure(self, get):
        result = redeye_opie.ping("secret-value")
        self.assertFalse(result["ok"])
        self.assertIn("Timeout", result["message"])


if __name__ == "__main__":
    unittest.main()
