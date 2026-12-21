import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from pulsecheck.jmeter_runner import (
    JMeterRunError,
    build_command,
    parse_jtl,
    run_jmeter,
)
from pulsecheck.k6_runner import RunMetrics, RunSettings


class JMeterRunnerTests(unittest.TestCase):
    def test_build_command_uses_fixed_plan_and_bounded_values(self) -> None:
        command = build_command(
            "jmeter",
            RunSettings(2, 10),
            Path("results.jtl"),
            Path("jmeter.log"),
        )

        self.assertIn("-n", command)
        self.assertIn("-JTHREADS=2", command)
        self.assertIn("-JDURATION=10", command)
        self.assertIn("-Jjmeter.save.saveservice.output_format=csv", command)
        self.assertTrue(command[command.index("-t") + 1].endswith("local-health-check.jmx"))
        self.assertNotIn("-u", command)

    def test_parse_jtl_calculates_normalized_metrics(self) -> None:
        metrics = parse_jtl(
            "timeStamp,elapsed,label,success\n"
            "1,10,GET local health,true\n"
            "2,20,GET local health,false\n"
            "3,30,GET local health,true\n"
        )

        self.assertEqual(
            metrics,
            RunMetrics(
                requests=3,
                avg_response_time_ms=20.0,
                p95_response_time_ms=30.0,
                failed_request_rate=1 / 3,
            ),
        )

    def test_parse_jtl_rejects_missing_columns_and_empty_samples(self) -> None:
        for content, message in (
            ("elapsed,label\n10,health\n", "missing the elapsed or success"),
            ("elapsed,success\n", "without recording any samples"),
        ):
            with self.subTest(content=content):
                with self.assertRaisesRegex(JMeterRunError, message):
                    parse_jtl(content)

    def test_run_parses_jtl_written_by_jmeter(self) -> None:
        expected = RunMetrics(1, 12.0, 12.0, 0.0)

        def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            self.assertIs(kwargs["capture_output"], True)
            self.assertIs(kwargs["check"], False)
            self.assertEqual(kwargs["timeout"], 35)
            results_path = Path(command[command.index("-l") + 1])
            results_path.write_text(
                "elapsed,success\n12,true\n",
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch(
            "pulsecheck.jmeter_runner.find_jmeter_executable",
            return_value="jmeter",
        ):
            with patch("pulsecheck.jmeter_runner.subprocess.run", side_effect=fake_run):
                self.assertEqual(run_jmeter(RunSettings(1, 5)), expected)

    def test_jmeter_nonzero_exit_is_reported(self) -> None:
        failed_run = subprocess.CompletedProcess(["jmeter"], 1, "", "test plan failed")
        with patch(
            "pulsecheck.jmeter_runner.find_jmeter_executable",
            return_value="jmeter",
        ):
            with patch(
                "pulsecheck.jmeter_runner.subprocess.run",
                return_value=failed_run,
            ):
                with self.assertRaisesRegex(JMeterRunError, "test plan failed"):
                    run_jmeter(RunSettings(1, 5))


if __name__ == "__main__":
    unittest.main()
