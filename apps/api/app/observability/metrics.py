from __future__ import annotations

from collections import defaultdict
import threading


_ALLOWED_LABEL_KEYS: frozenset[str] = frozenset(
    {"method", "route", "status_class", "job_type", "status", "category", "provider"}
)

_HTTP_DURATION_BUCKETS: tuple[float, ...] = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0)


def _escape_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")[:64]


def _format_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    joined = ",".join(f'{k}="{_escape_label_value(v)}"' for k, v in labels)
    return "{" + joined + "}"


def _validate_labels(labels: dict[str, str] | None) -> tuple[tuple[str, str], ...]:
    if not labels:
        return ()
    cleaned: list[tuple[str, str]] = []
    for k, v in sorted(labels.items()):
        if k not in _ALLOWED_LABEL_KEYS:
            raise ValueError(
                f"Metric label {k!r} rejected to prevent high-cardinality Prometheus series."
            )
        cleaned.append((k, str(v)))
    return tuple(cleaned)


class MetricsCollector:
    """Thread-safe in-process Prometheus text-exposition metrics registry with low-cardinality labels."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._hist_counts: dict[tuple[str, tuple[tuple[str, str], ...]], list[int]] = {}
        self._hist_sums: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._hist_totals: dict[tuple[str, tuple[tuple[str, str], ...]], int] = defaultdict(int)
        self._descriptions: dict[str, tuple[str, str]] = {
            "cia_http_requests_total": ("counter", "Total HTTP API requests by method, route, and status class."),
            "cia_http_request_duration_seconds": ("histogram", "HTTP request latency distribution in seconds."),
            "cia_jobs_dispatched_total": ("counter", "Total background worker jobs dispatched by job_type."),
            "cia_cost_usd_recorded_total": ("counter", "Estimated USD recorded into workspace cost ledger."),
            "cia_rate_limited_total": ("counter", "Total requests rejected by API rate limiting."),
            "cia_active_db_pool_checked_out": ("gauge", "Approximate checked-out DB connections."),
        }

    def inc_counter(self, name: str, amount: float = 1.0, labels: dict[str, str] | None = None) -> None:
        if amount < 0:
            raise ValueError("Counter increment must be non-negative.")
        label_tuple = _validate_labels(labels)
        with self._lock:
            self._counters[(name, label_tuple)] += float(amount)

    def set_gauge(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        label_tuple = _validate_labels(labels)
        with self._lock:
            self._gauges[(name, label_tuple)] = float(value)

    def observe_histogram(
        self, name: str, value_seconds: float, labels: dict[str, str] | None = None
    ) -> None:
        label_tuple = _validate_labels(labels)
        val = max(0.0, float(value_seconds))
        with self._lock:
            key = (name, label_tuple)
            counts = self._hist_counts.get(key)
            if counts is None:
                counts = [0] * (len(_HTTP_DURATION_BUCKETS) + 1)
                self._hist_counts[key] = counts
            for idx, upper in enumerate(_HTTP_DURATION_BUCKETS):
                if val <= upper:
                    counts[idx] += 1
            counts[-1] += 1  # +Inf cumulative bucket
            self._hist_sums[key] += val
            self._hist_totals[key] += 1

    def record_http_request(self, method: str, route: str, status_code: int, duration_seconds: float) -> None:
        status_class = f"{max(1, min(5, status_code // 100))}xx"
        labels = {"method": method.upper(), "route": route, "status_class": status_class}
        self.inc_counter("cia_http_requests_total", 1.0, labels)
        self.observe_histogram("cia_http_request_duration_seconds", duration_seconds, {"method": method.upper(), "route": route})

    def prometheus_format(self) -> str:
        lines: list[str] = []
        with self._lock:
            emitted_headers: set[str] = set()

            def _ensure_header(metric_name: str, default_type: str) -> None:
                if metric_name in emitted_headers:
                    return
                mtype, help_text = self._descriptions.get(metric_name, (default_type, metric_name))
                lines.append(f"# HELP {metric_name} {help_text}")
                lines.append(f"# TYPE {metric_name} {mtype}")
                emitted_headers.add(metric_name)

            for (name, labels), value in sorted(self._counters.items()):
                _ensure_header(name, "counter")
                lines.append(f"{name}{_format_labels(labels)} {value}")

            for (name, labels), value in sorted(self._gauges.items()):
                _ensure_header(name, "gauge")
                lines.append(f"{name}{_format_labels(labels)} {value}")

            for (name, labels), counts in sorted(self._hist_counts.items()):
                _ensure_header(name, "histogram")
                base_labels = dict(labels)
                for idx, upper in enumerate(_HTTP_DURATION_BUCKETS):
                    b_labels = tuple(sorted({**base_labels, "le": str(upper)}.items()))
                    lines.append(f"{name}_bucket{_format_labels(b_labels)} {counts[idx]}")
                inf_labels = tuple(sorted({**base_labels, "le": "+Inf"}.items()))
                lines.append(f"{name}_bucket{_format_labels(inf_labels)} {counts[-1]}")
                lines.append(f"{name}_sum{_format_labels(labels)} {self._hist_sums[(name, labels)]:.6f}")
                lines.append(f"{name}_count{_format_labels(labels)} {self._hist_totals[(name, labels)]}")

        return "\n".join(lines) + ("\n" if lines else "")
