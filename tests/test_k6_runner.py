import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from pulsecheck.k6_runner import (
    K6RunError,
    RunMetrics,
    RunSettings,
    build_command,
    parse_k6_summary,
    run_k6,
    validate_settings,
)


class K6RunnerTests(unittest.TestCase):
    def test_parse_k6_v2_summary(self) -> None:
        summary = {
            "metrics": {
                "http_reqs": {"count": 5, "rate": 1.0},
                "http_req_duration": {"avg": 2.2, "p(95)": 3.1},
                "http_req_failed": {"value": 0.0},
            }
        }

        self.assertEqual(
            parse_k6_summary(summary),
            RunMetrics(
                requests=5,
                avg_response_time_ms=2.2,
                p95_response_time_ms=3.1,
                failed_request_rate=0.0,
            ),
        )

    def test_parse_nested_k6_summary_values(self) -> None:
        summary = {
            "metrics": {
                "http_reqs": {"values": {"count": 2}},
                "http_req_duration": {"values": {"avg": 1.5, "p(95)": 2.5}},
                "http_req_failed": {"values": {"rate": 0.0}},
            }
        }

        metrics = parse_k6_summary(summary)
        self.assertEqual(metrics.requests, 2)
        self.assertEqual(metrics.failed_request_rate, 0.0)

    def test_settings_are_bounded(self) -> None:
        for settings in (
            RunSettings(0, 5),
            RunSettings(4, 5),
            RunSettings(1, 0),
            RunSettings(1, 31),
        ):
            with self.subTest(settings=settings):
                with self.assertRaises(K6RunError):
                    validate_settings(settings)

    def test_command_has_only_fixed_script_and_bounded_values(self) -> None:
        command = build_command(
            "k6",
            RunSettings(2, 10),
            Path("summary.json"),
        )

        self.assertIn("VUS=2", command)
        self.assertIn("DURATION=10s", command)
        self.assertTrue(command[-1].endswith("local-health-check.js"))
        self.assertNotIn("--address", command)

    def test_run_parses_summary_written_by_k6(self) -> None:
        expected = RunMetrics(5, 2.2, 3.1, 0.0)

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            self.assertIs(kwargs["capture_output"], True)
            self.assertIs(kwargs["check"], False)
            self.assertEqual(kwargs["timeout"], 35)
            summary_path = Path(command[command.index("--summary-export") + 1])
            summary_path.write_text(
                json.dumps(
                    {
                        "metrics": {
                            "http_reqs": {"count": 5},
                            "http_req_duration": {"avg": 2.2, "p(95)": 3.1},
                            "http_req_failed": {"value": 0.0},
                        }
                    }
                ),
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.subprocess.run", side_effect=fake_run):
                self.assertEqual(run_k6(RunSettings(1, 5)), expected)

    def test_k6_nonzero_exit_is_reported(self) -> None:
        failed_run = subprocess.CompletedProcess(["k6"], 1, "", "threshold failed")
        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.subprocess.run", return_value=failed_run):
                with self.assertRaisesRegex(K6RunError, "threshold failed"):
                    run_k6(RunSettings(1, 5))


if __name__ == "__main__":
    unittest.main()
