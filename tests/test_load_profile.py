import re
import unittest

from pydantic import ValidationError

from pulsecheck.k6_runner import K6RunError, RunSettings, validate_settings
from pulsecheck.schemas import CreateRunRequest


class LoadProfileTests(unittest.TestCase):
    def request(self, **profile: object) -> CreateRunRequest:
        return CreateRunRequest(
            tool="k6", virtual_users=5, duration_seconds=10, load_profile=profile
        )

    def test_stages_must_match_users_and_duration(self) -> None:
        def stage(seconds: int, users: int) -> dict:
            return {"duration_seconds": seconds, "target_users": users}

        self.request(stages=[stage(4, 5), stage(6, 0)])
        for stages in ([stage(4, 5)], [stage(10, 4)], [stage(1, 5)] * 11):
            with self.subTest(stages=len(stages)), self.assertRaises(ValidationError):
                self.request(stages=stages)

    def test_think_time_cannot_remove_pacing(self) -> None:
        with self.assertRaises(ValidationError):
            self.request(think_time_ms=0)
        with self.assertRaisesRegex(K6RunError, "Think time"):
            validate_settings(RunSettings(1, 5, think_time_ms=0))


if __name__ == "__main__":
    unittest.main()
