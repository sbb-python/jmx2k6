import os
import unittest
from unittest.mock import patch

from pulsecheck.config import get_settings


class SettingsTests(unittest.TestCase):
    def test_run_ceilings_are_configurable_with_hard_bounds(self) -> None:
        with patch.dict(
            os.environ,
            {
                "PULSECHECK_MAX_VIRTUAL_USERS": "17",
                "PULSECHECK_MAX_DURATION_SECONDS": "120",
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(settings.max_virtual_users, 17)
        self.assertEqual(settings.max_duration_seconds, 120)

    def test_run_ceiling_outside_hard_bound_is_rejected(self) -> None:
        with patch.dict(
            os.environ,
            {"PULSECHECK_MAX_VIRTUAL_USERS": "51"},
            clear=True,
        ):
            with self.assertRaisesRegex(ValueError, "PULSECHECK_MAX_VIRTUAL_USERS"):
                get_settings()


if __name__ == "__main__":
    unittest.main()
