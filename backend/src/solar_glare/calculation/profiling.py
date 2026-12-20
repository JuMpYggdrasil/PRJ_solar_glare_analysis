from collections import defaultdict
from contextlib import contextmanager
from time import perf_counter
from typing import Iterator


class AnalysisProfiler:
    def __init__(self) -> None:
        self._started_at = perf_counter()
        self._durations: dict[str, float] = defaultdict(float)
        self._calls: dict[str, int] = defaultdict(int)
        self._counters: dict[str, int] = defaultdict(int)
        self._pairs: list[dict] = []

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started_at = perf_counter()
        self._calls[name] += 1
        try:
            yield
        finally:
            self._durations[name] += perf_counter() - started_at

    def increment(self, name: str, amount: int = 1) -> None:
        self._counters[name] += amount

    def record_duration(self, name: str, started_at: float) -> None:
        self._calls[name] += 1
        self._durations[name] += perf_counter() - started_at

    def record_pair(
        self,
        *,
        case: str,
        array_id: str,
        receptor_id: str,
        duration_seconds: float,
        event_count: int,
    ) -> None:
        self._pairs.append(
            {
                "case": case,
                "array_id": array_id,
                "receptor_id": receptor_id,
                "duration_ms": round(duration_seconds * 1000, 3),
                "event_count": event_count,
            }
        )

    def report(self) -> dict:
        stages = {}
        for name, duration in sorted(self._durations.items()):
            call_count = self._calls[name]
            stages[name] = {
                "duration_ms": round(duration * 1000, 3),
                "call_count": call_count,
                "average_ms": round(duration * 1000 / call_count, 6),
            }
        return {
            "schema_version": 1,
            "clock": "time.perf_counter",
            "total_duration_ms": round((perf_counter() - self._started_at) * 1000, 3),
            "stages": stages,
            "counters": dict(sorted(self._counters.items())),
            "pairs": self._pairs,
            "notes": [
                "Stage durations are cumulative and may overlap because pair processing contains narrower stages.",
                "Durations are wall-clock measurements from one process and are intended for local refactoring comparisons, not benchmarks.",
            ],
        }
