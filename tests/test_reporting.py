import unittest

from pulsecheck.reporting import Sample, SampleCollector, evaluate_thresholds


class ReportingTests(unittest.TestCase):
    def test_threshold_boundaries_and_missing_data(self) -> None:
        metrics = {"p95_response_time_ms": 400, "failed_request_rate": 0.005}
        self.assertEqual(
            evaluate_thresholds({"max_p95_ms": 400, "max_error_rate": 0.005}, metrics)["status"],
            "PASSED",
        )
        self.assertEqual(evaluate_thresholds({"max_p95_ms": 399}, metrics)["status"], "FAILED")
        self.assertEqual(evaluate_thresholds({"max_p99_ms": 400}, metrics)["status"], "INCOMPLETE")
        self.assertEqual(evaluate_thresholds(None, metrics)["status"], "NOT_CONFIGURED")

    def test_buckets_and_nearest_rank_percentiles(self) -> None:
        collector = SampleCollector()
        for i in range(1, 101):
            collector.add(Sample(1000 + i * 10, i, i != 100, "503"))
        result = collector.summarize(2)
        self.assertEqual(result["p90_response_time_ms"], 90)
        self.assertEqual(result["p95_response_time_ms"], 95)
        self.assertEqual(result["p99_response_time_ms"], 99)
        self.assertEqual(result["throughput_per_second"], 50)
        self.assertEqual(result["error_breakdown"], {"503": 1})
        self.assertEqual(sum(bucket["requests"] for bucket in result["time_series"]), 100)
