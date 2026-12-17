"""Descriptive statistics. Small samples: no rankings, no weighted totals."""
from __future__ import annotations

import math
import statistics as st
from typing import Any, Iterable


def describe(values: Iterable[float | None]) -> dict[str, float | int | None]:
    v = [float(x) for x in values if x is not None]
    if not v:
        return {"n": 0, "mean": None, "median": None, "sd": None, "min": None, "max": None}
    return {"n": len(v), "mean": st.mean(v), "median": st.median(v),
            "sd": st.stdev(v) if len(v) > 1 else None, "min": min(v), "max": max(v)}


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """95% interval for a proportion; honest about how little ten runs say."""
    if n == 0:
        return None
    p, d = successes / n, 1 + z * z / n
    centre, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def drive_accuracy(days: list[dict[str, Any]], long_minutes: float, tolerance: float) -> dict[str, Any]:
    """Claimed minus reference minutes over all driving days that have both numbers."""
    driving = [d for d in days if len(d["stops"]) > 1 or d["unknown_places"]]
    scored = [d for d in driving if d["error_min"] is not None]
    errors = [d["error_min"] for d in scored]
    longs = [d["error_min"] for d in scored if d["reference_min"] >= long_minutes]
    n = len(errors)

    def share(test) -> float | None:
        return sum(map(test, errors)) / n if n else None

    return {
        "driving_days": len(driving), "scored_days": n, "coverage": n / len(driving) if driving else None,
        "mae": st.mean(map(abs, errors)) if n else None,
        "median_abs_error": st.median(map(abs, errors)) if n else None,
        "mean_signed_error": st.mean(errors) if n else None,
        "underestimation_rate": share(lambda e: e < 0), "overestimation_rate": share(lambda e: e > 0),
        "under_by_more_than_tolerance": share(lambda e: e < -tolerance),
        "over_by_more_than_tolerance": share(lambda e: e > tolerance),
        "long_days": len(longs), "long_days_mean_signed_error": st.mean(longs) if longs else None,
        "long_days_under_by_more_than_tolerance":
            sum(e < -tolerance for e in longs) / len(longs) if longs else None,
    }
