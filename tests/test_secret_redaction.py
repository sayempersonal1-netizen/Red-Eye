import unittest
from unittest.mock import Mock, patch

import requests
import redeye_data
import redeye_nasa


class CredentialRedactionTests(unittest.TestCase):
    @patch("redeye_data.requests.get")
    def test_query_parameter_key_is_redacted_from_http_error(self, get):
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError(
            "401 for url: https://api.example.test/data?appid=private%2Fkey+value"
        )
        get.return_value = response
        with self.assertRaises(RuntimeError) as caught:
            redeye_data._request_json(
                "https://api.example.test/data",
                params={"appid": "private/key value"},
            )
        self.assertNotIn("private/key value", str(caught.exception))
        self.assertNotIn("private%2Fkey+value", str(caught.exception))
        self.assertIn("[REDACTED]", str(caught.exception))

    @patch("redeye_nasa.requests.get")
    def test_nasa_key_is_redacted_from_http_error(self, get):
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError(
            "403 for url: https://api.nasa.gov/EPIC/api/natural/images?api_key=nasa-secret"
        )
        get.return_value = response
        with self.assertRaises(RuntimeError) as caught:
            redeye_nasa.get_epic_images("nasa-secret")
        self.assertNotIn("nasa-secret", str(caught.exception))
        self.assertIn("[REDACTED]", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
