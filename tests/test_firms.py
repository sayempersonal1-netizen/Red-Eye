import unittest
from unittest.mock import Mock, patch

import requests
import redeye_data


class FIRMSConnectorTests(unittest.TestCase):
    @patch("redeye_data.requests.get")
    def test_fetches_and_normalizes_bounded_hotspots(self, get):
        response = Mock()
        response.text = (
            "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
            "instrument,confidence,version,bright_ti5,frp,daynight\n"
            "25.1,55.2,330,0.5,0.4,2026-11-15,1234,NOAA-21,VIIRS,h,2,290,3.2,D\n"
        )
        response.raise_for_status.return_value = None
        get.return_value = response
        result = redeye_data.fetch_firms_hotspots("private-map-key", [55.0, 24.9, 55.4, 25.3])
        self.assertEqual(len(result["rows"]), 1)
        row = result["rows"][0]
        self.assertEqual(row["metric"], "thermal_hotspot_detection")
        self.assertEqual(row["observed_at"], "2026-11-15T12:34:00Z")
        self.assertEqual(row["metadata"]["frp_mw"], 3.2)
        self.assertIn("private-map-key", get.call_args.args[0])
        self.assertEqual(result["metadata"]["day_range"], 1)

    def test_rejects_unsupported_source_and_invalid_bbox(self):
        with self.assertRaises(ValueError):
            redeye_data.fetch_firms_hotspots("key", [0, 0, 1, 1], source="UNKNOWN")
        with self.assertRaises(ValueError):
            redeye_data.fetch_firms_hotspots("key", [1, 0, 0, 1])

    @patch("redeye_data.requests.get")
    def test_redacts_map_key_from_request_errors(self, get):
        get.side_effect = requests.Timeout(
            "request to https://example.test/private-map-key timed out"
        )
        with self.assertRaises(RuntimeError) as caught:
            redeye_data.fetch_firms_hotspots("private-map-key", [0, 0, 1, 1])
        self.assertNotIn("private-map-key", str(caught.exception))
        self.assertIn("[REDACTED]", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
