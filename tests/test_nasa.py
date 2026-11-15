import unittest
from unittest.mock import Mock, patch
from datetime import date
import redeye_nasa


class NasaEpicTests(unittest.TestCase):
    @patch("redeye_nasa.requests.get")
    def test_latest_epic_uses_api_key_and_returns_metadata(self, get):
        get.return_value = Mock(status_code=200, json=lambda: [{"image": "epic_1b", "date": "2026-11-15 12:00:00"}])
        result = redeye_nasa.get_epic_images("secret")
        self.assertEqual(len(result), 1)
        self.assertEqual(get.call_args.kwargs["params"], {"api_key": "secret"})

    @patch("redeye_nasa.requests.get")
    def test_date_query(self, get):
        get.return_value = Mock(status_code=200, json=lambda: [])
        redeye_nasa.get_epic_images("secret", target_date=date(2026, 11, 15))
        self.assertIn("/natural/date/2026-11-15", get.call_args.args[0])

    def test_requires_key(self):
        with self.assertRaises(ValueError):
            redeye_nasa.get_epic_images("")

    def test_image_url(self):
        url = redeye_nasa.image_url({"image": "earth", "date": "2026-11-15 12:00:00"})
        self.assertEqual(url, "https://epic.gsfc.nasa.gov/archive/natural/2026/11/15/png/earth.png")


if __name__ == "__main__":
    unittest.main()
