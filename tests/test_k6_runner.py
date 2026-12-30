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
    def write_samples(self, command: list[str], count: int, elapsed: float, success: bool = True) -> None:
        samples_path = Path(command[command.index("--out") + 1][len("json="):])
        points = [
            {"type": "Point", "metric": "http_req_duration", "data": {
                "time": f"2026-01-01T00:00:{second:02d}Z",
                "value": elapsed,
                "tags": {"expected_response": str(success).lower(), "status": "200" if success else "503"},
            }}
            for second in range(count)
        ]
        samples_path.write_text("\n".join(json.dumps(point) for point in points), encoding="utf-8")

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
            RunSettings(51, 5),
            RunSettings(1, 0),
            RunSettings(1, 301),
        ):
            with self.subTest(settings=settings):
                with self.assertRaises(K6RunError):
                    validate_settings(settings)

    def test_higher_run_ceiling_is_accepted(self) -> None:
        validate_settings(RunSettings(50, 300))

    def test_command_uses_validated_target_and_bounded_values(self) -> None:
        command = build_command(
            "k6",
            RunSettings(2, 10, "https://perf.example.internal/health"),
            Path("summary.json"),
        )

        self.assertIn("VUS=2", command)
        self.assertIn("DURATION=10s", command)
        self.assertIn("TARGET_URL=https://perf.example.internal/health", command)
        self.assertTrue(command[-1].endswith("local-health-check.js"))
        self.assertNotIn("--address", command)

    def test_settings_reject_non_health_or_redirectable_targets(self) -> None:
        for target_url in (
            "https://perf.example.internal/health;admin",
            "https://perf.example.internal/health?next=https://other.example",
            "https://user:password@perf.example.internal/health",
            "https://perf.example.internal/../admin",
            "https://perf.example.internal/health&next=other",
        ):
            with self.subTest(target_url=target_url):
                with self.assertRaises(K6RunError):
                    validate_settings(RunSettings(1, 5, target_url))

    def test_run_passes_bearer_token_through_environment_not_arguments(self) -> None:
        token = "sensitive-access-token"
        expected = RunMetrics(1, 2.0, 3.0, 0.0)

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            env = kwargs["env"]
            self.assertIsInstance(env, dict)
            self.assertEqual(env["PULSECHECK_AUTHORIZATION"], f"Bearer {token}")
            self.assertNotIn(token, " ".join(command))
            summary_path = Path(command[command.index("--summary-export") + 1])
            summary_path.write_text(
                json.dumps(
                    {
                        "metrics": {
                            "http_reqs": {"count": 1},
                            "http_req_duration": {"avg": 2.0, "p(95)": 3.0},
                            "http_req_failed": {"value": 0.0},
                        }
                    }
                ),
                encoding="utf-8",
            )
            self.write_samples(command, 1, 2.0)
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.run_process", side_effect=fake_run):
                result = run_k6(RunSettings(1, 5, access_token=token))

        self.assertEqual(result.requests, expected.requests)
        self.assertEqual(result.details["throughput_per_second"], 0.2)

    def test_runner_error_redacts_bearer_token(self) -> None:
        token = "sensitive-access-token"
        failed_run = subprocess.CompletedProcess(
            ["k6"],
            1,
            "",
            f"Authorization: Bearer {token}",
        )
        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.run_process", return_value=failed_run):
                with self.assertRaises(K6RunError) as error:
                    run_k6(RunSettings(1, 5, access_token=token))
        self.assertNotIn(token, str(error.exception))

    def test_run_parses_summary_written_by_k6(self) -> None:
        expected = RunMetrics(5, 2.2, 3.1, 0.0)

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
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
            self.write_samples(command, 5, 2.2)
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.run_process", side_effect=fake_run):
                result = run_k6(RunSettings(1, 5))
                self.assertEqual(result.requests, expected.requests)
                self.assertEqual(result.details["throughput_per_second"], 1.0)

    def test_threshold_exit_preserves_results(self) -> None:
        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            summary_path = Path(command[command.index("--summary-export") + 1])
            summary_path.write_text(json.dumps({"metrics": {
                "http_reqs": {"count": 1},
                "http_req_duration": {"avg": 2, "p(95)": 2},
                "http_req_failed": {"value": 1},
            }}), encoding="utf-8")
            self.write_samples(command, 1, 2.0, success=False)
            return subprocess.CompletedProcess(command, 99, "", "threshold breached")

        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.run_process", side_effect=fake_run):
                self.assertEqual(run_k6(RunSettings(1, 5)).failed_request_rate, 1)

    def test_k6_nonzero_exit_is_reported(self) -> None:
        failed_run = subprocess.CompletedProcess(["k6"], 1, "", "threshold failed")
        with patch("pulsecheck.k6_runner.find_k6_executable", return_value="k6"):
            with patch("pulsecheck.k6_runner.run_process", return_value=failed_run):
                with self.assertRaisesRegex(K6RunError, "threshold failed"):
                    run_k6(RunSettings(1, 5))


if __name__ == "__main__":
    unittest.main()
