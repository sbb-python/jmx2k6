import os
import unittest
from unittest.mock import patch

from pulsecheck.telemetry import create_telemetry


class TelemetryTests(unittest.TestCase):
    def test_metrics_can_be_recorded_without_an_exporter(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            telemetry = create_telemetry()
        try:
            telemetry.record_http_request("GET", "/health", 200, 0.01)
            telemetry.record_run("k6", "COMPLETED", 2, 10, 5, 2.0, 3.0, 0.0)
        finally:
            telemetry.shutdown()

    def test_shared_otlp_endpoint_is_expanded_for_each_signal(self) -> None:
        with patch.dict(
            os.environ,
            {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318/"},
            clear=True,
        ):
            with (
                patch("pulsecheck.telemetry.OTLPSpanExporter") as span_exporter,
                patch("pulsecheck.telemetry.OTLPMetricExporter") as metric_exporter,
                patch("pulsecheck.telemetry.OTLPLogExporter") as log_exporter,
            ):
                telemetry = create_telemetry()
                telemetry.shutdown()

        span_exporter.assert_called_once_with(
            endpoint="http://collector:4318/v1/traces"
        )
        metric_exporter.assert_called_once_with(
            endpoint="http://collector:4318/v1/metrics"
        )
        log_exporter.assert_called_once_with(
            endpoint="http://collector:4318/v1/logs"
        )


if __name__ == "__main__":
    unittest.main()
