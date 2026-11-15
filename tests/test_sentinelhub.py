import unittest
from datetime import date
from unittest.mock import Mock, patch

import redeye_sentinelhub as sentinel


class SentinelHubTests(unittest.TestCase):
    @patch("redeye_sentinelhub.requests.post")
    def test_access_token_uses_oauth_client_credentials(self, post):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"access_token": "temporary-token"}
        post.return_value = response
        self.assertEqual(sentinel.access_token("client", "secret"), "temporary-token")
        self.assertEqual(post.call_args.kwargs["data"]["grant_type"], "client_credentials")

    @patch("redeye_sentinelhub.requests.post")
    def test_fetch_rgb_returns_image_and_provenance(self, post):
        from io import BytesIO
        from PIL import Image
        buffer = BytesIO()
        Image.new("RGB", (64, 64), (20, 30, 40)).save(buffer, format="PNG")
        response = Mock()
        response.status_code = 200
        response.content = buffer.getvalue()
        post.return_value = response
        image, metadata = sentinel.fetch_rgb(
            "token", [90.0, 23.0, 90.1, 23.1], date(2026, 1, 10),
            window_days=3, width=64, height=64,
        )
        self.assertEqual(image.size, (64, 64))
        self.assertEqual(metadata["search_start"], "2026-01-07")
        self.assertEqual(metadata["search_end"], "2026-01-13")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer token")

    @patch("redeye_sentinelhub.requests.post")
    def test_auth_failure_is_clear(self, post):
        response = Mock()
        response.status_code = 401
        post.return_value = response
        with self.assertRaises(PermissionError):
            sentinel.access_token("bad", "bad")


if __name__ == "__main__":
    unittest.main()
