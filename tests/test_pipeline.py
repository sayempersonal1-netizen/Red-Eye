import unittest
from unittest.mock import Mock, patch

import redeye_pipeline


class PipelineTests(unittest.TestCase):
    def test_key_failover_uses_second_key(self):
        def operation(key):
            if key == "bad":
                raise ValueError("unauthorized")
            return "ok"
        result, slot = redeye_pipeline._try_keys(["bad", "good"], operation)
        self.assertEqual(result, "ok")
        self.assertEqual(slot, 2)

    def test_no_keys_returns_safe_error(self):
        with self.assertRaisesRegex(RuntimeError, "No credential"):
            redeye_pipeline._try_keys([], lambda key: key)


if __name__ == "__main__":
    unittest.main()
