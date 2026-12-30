import logging
import os
import time
from dataclasses import dataclass
from typing import Any

from opentelemetry.context import get_current
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import LogRecord, SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


class OpenTelemetryLoggingHandler(logging.Handler):
    def __init__(self, logger_provider: LoggerProvider) -> None:
        super().__init__()
        self._logger_provider = logger_provider

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.CRITICAL:
            severity = SeverityNumber.FATAL
        elif record.levelno >= logging.ERROR:
            severity = SeverityNumber.ERROR
        elif record.levelno >= logging.WARNING:
            severity = SeverityNumber.WARN
        elif record.levelno >= logging.INFO:
            severity = SeverityNumber.INFO
        else:
            severity = SeverityNumber.DEBUG
        exception = record.exc_info[1] if record.exc_info else None
        self._logger_provider.get_logger(record.name).emit(
            LogRecord(
                timestamp=int(record.created * 1_000_000_000),
                observed_timestamp=time.time_ns(),
                context=get_current(),
                severity_text=record.levelname,
                severity_number=severity,
                body=record.getMessage(),
                attributes={
                    "code.file.path": record.pathname,
                    "code.line.number": record.lineno,
                    "logger.name": record.name,
                },
                exception=exception,
            )
        )


def _otlp_endpoint(signal: str) -> str | None:
    signal_endpoint = os.environ.get(
        f"OTEL_EXPORTER_OTLP_{signal.upper()}_ENDPOINT"
    )
    if signal_endpoint:
        return signal_endpoint
    base_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if base_endpoint:
        return f"{base_endpoint.rstrip('/')}/v1/{signal.lower()}"
    return None


@dataclass
class Telemetry:
    tracer: Any
    request_counter: Any
    request_duration: Any
    run_counter: Any
    run_duration: Any
    run_vus: Any
    run_requests: Any
    run_average_latency: Any
    run_p95_latency: Any
    run_failure_rate: Any
    trace_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider
    log_handler: OpenTelemetryLoggingHandler | None
    app_logger: logging.Logger

    def record_http_request(
        self,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        attributes = {
            "http.request.method": method,
            "http.route": route,
            "http.response.status_code": status_code,
        }
        self.request_counter.add(1, attributes)
        self.request_duration.record(duration_seconds, attributes)

    def record_run(
        self,
        tool: str,
        status: str,
        virtual_users: int,
        duration_seconds: int,
        requests: int | None = None,
        average_latency_ms: float | None = None,
        p95_latency_ms: float | None = None,
        failed_request_rate: float | None = None,
    ) -> None:
        attributes = {"pulsecheck.engine": tool, "pulsecheck.run.status": status}
        self.run_counter.add(1, attributes)
        if status != "COMPLETED" or requests is None:
            return
        run_attributes = {"pulsecheck.engine": tool}
        self.run_duration.record(duration_seconds, run_attributes)
        self.run_vus.record(virtual_users, run_attributes)
        self.run_requests.add(requests, run_attributes)
        if average_latency_ms is not None:
            self.run_average_latency.record(average_latency_ms, run_attributes)
        if p95_latency_ms is not None:
            self.run_p95_latency.record(p95_latency_ms, run_attributes)
        if failed_request_rate is not None:
            self.run_failure_rate.record(failed_request_rate, run_attributes)

    def shutdown(self) -> None:
        if self.log_handler is not None:
            self.app_logger.removeHandler(self.log_handler)
            self.log_handler.close()
        self.logger_provider.shutdown()
        self.meter_provider.shutdown()
        self.trace_provider.shutdown()


def create_telemetry() -> Telemetry:
    resource = Resource.create(
        {
            "service.name": os.environ.get("OTEL_SERVICE_NAME", "pulsecheck"),
            "service.version": "0.3.0",
        }
    )

    trace_provider = TracerProvider(resource=resource)
    trace_endpoint = _otlp_endpoint("traces")
    if trace_endpoint:
        trace_provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=trace_endpoint))
        )

    metric_readers = []
    metric_endpoint = _otlp_endpoint("metrics")
    if metric_endpoint:
        metric_readers.append(
            PeriodicExportingMetricReader(
                OTLPMetricExporter(endpoint=metric_endpoint)
            )
        )
    meter_provider = MeterProvider(resource=resource, metric_readers=metric_readers)

    logger_provider = LoggerProvider(resource=resource)
    log_handler = None
    log_endpoint = _otlp_endpoint("logs")
    app_logger = logging.getLogger("pulsecheck")
    if log_endpoint:
        logger_provider.add_log_record_processor(
            BatchLogRecordProcessor(OTLPLogExporter(endpoint=log_endpoint))
        )
        log_handler = OpenTelemetryLoggingHandler(logger_provider)
        app_logger.addHandler(log_handler)

    meter = meter_provider.get_meter("pulsecheck")
    return Telemetry(
        tracer=trace_provider.get_tracer("pulsecheck"),
        request_counter=meter.create_counter(
            "pulsecheck.http.server.requests",
            unit="{request}",
        ),
        request_duration=meter.create_histogram(
            "pulsecheck.http.server.duration",
            unit="s",
        ),
        run_counter=meter.create_counter(
            "pulsecheck.load.runs",
            unit="{run}",
        ),
        run_duration=meter.create_histogram(
            "pulsecheck.load.run.duration",
            unit="s",
        ),
        run_vus=meter.create_histogram(
            "pulsecheck.load.run.virtual_users",
            unit="{user}",
        ),
        run_requests=meter.create_counter(
            "pulsecheck.load.requests",
            unit="{request}",
        ),
        run_average_latency=meter.create_histogram(
            "pulsecheck.load.response.average",
            unit="ms",
        ),
        run_p95_latency=meter.create_histogram(
            "pulsecheck.load.response.p95",
            unit="ms",
        ),
        run_failure_rate=meter.create_histogram(
            "pulsecheck.load.request.failure_rate",
            unit="1",
        ),
        trace_provider=trace_provider,
        meter_provider=meter_provider,
        logger_provider=logger_provider,
        log_handler=log_handler,
        app_logger=app_logger,
    )
