import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field


@dataclass
class Sample:
    timestamp_ms: float
    elapsed_ms: float
    success: bool
    status: str


@dataclass
class SampleCollector:
    samples: list[Sample] = field(default_factory=list)

    def add(self, sample: Sample) -> None:
        if not math.isfinite(sample.timestamp_ms) or not math.isfinite(sample.elapsed_ms):
            raise ValueError("Sample contains a non-finite value.")
        if sample.timestamp_ms < 0 or sample.elapsed_ms < 0:
            raise ValueError("Sample contains a negative value.")
        self.samples.append(sample)

    def summarize(self, duration_seconds: int) -> dict:
        if not self.samples:
            raise ValueError("No request samples were recorded.")
        ordered = sorted(sample.elapsed_ms for sample in self.samples)

        def percentile(values: list[float], quantile: float) -> float:
            return values[math.ceil(quantile * len(values)) - 1]

        buckets: dict[int, list[Sample]] = defaultdict(list)
        errors: Counter[str] = Counter()
        for sample in self.samples:
            buckets[int(sample.timestamp_ms // 1000)].append(sample)
            if not sample.success:
                errors[sample.status] += 1
        return {
            "p90_response_time_ms": percentile(ordered, 0.90),
            "p95_response_time_ms": percentile(ordered, 0.95),
            "p99_response_time_ms": percentile(ordered, 0.99),
            "throughput_per_second": len(ordered) / duration_seconds,
            "error_breakdown": dict(sorted(errors.items())),
            "time_series": [
                {
                    "timestamp": second,
                    "requests": len(samples),
                    "failed_requests": sum(not sample.success for sample in samples),
                    "avg_response_time_ms": sum(sample.elapsed_ms for sample in samples) / len(samples),
                    "p95_response_time_ms": percentile(
                        sorted(sample.elapsed_ms for sample in samples), 0.95
                    ),
                }
                for second, samples in sorted(buckets.items())
            ],
        }


def evaluate_thresholds(thresholds: dict | None, metrics: dict) -> dict:
    configured = {key: value for key, value in (thresholds or {}).items() if value is not None}
    if not configured:
        return {"status": "NOT_CONFIGURED", "checks": []}
    fields = {
        "max_p90_ms": ("p90_response_time_ms", "max"),
        "max_p95_ms": ("p95_response_time_ms", "max"),
        "max_p99_ms": ("p99_response_time_ms", "max"),
        "max_error_rate": ("failed_request_rate", "max"),
        "min_throughput_per_second": ("throughput_per_second", "min"),
    }
    checks = []
    for name, limit in configured.items():
        metric, direction = fields[name]
        actual = metrics.get(metric)
        passed = None if actual is None else (
            actual <= limit if direction == "max" else actual >= limit
        )
        checks.append({"threshold": name, "limit": limit, "actual": actual, "passed": passed})
    status = (
        "FAILED" if any(check["passed"] is False for check in checks)
        else "INCOMPLETE" if any(check["passed"] is None for check in checks)
        else "PASSED"
    )
    return {"status": status, "checks": checks}
