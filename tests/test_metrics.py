import pytest

from benchmark.metrics import describe, drive_accuracy, wilson


def day(reference, error):
    return {"stops": ["a", "b"], "unknown_places": [], "reference_min": reference,
            "error_min": error}


def test_accuracy():
    m = drive_accuracy([day(100, -10), day(300, -100), day(200, 40), day(100, None), {**day(0, 0), "stops": ["a"]}], 240, 30)
    assert m["driving_days"] == 4 and m["scored_days"] == 3 and m["coverage"] == 0.75
    assert m["mae"] == 50 and m["median_abs_error"] == 40 and m["mean_signed_error"] == pytest.approx(-70 / 3)
    assert m["underestimation_rate"] == pytest.approx(2 / 3) and m["under_by_more_than_tolerance"] == pytest.approx(1 / 3)
    assert m["long_days"] == 1 and m["long_days_mean_signed_error"] == -100


def test_describe():
    assert describe([]) ["mean"] is None
    d = describe([1, 2, None, 6])
    assert (d["n"], d["mean"], d["median"], d["min"], d["max"]) == (3, 3, 2, 1, 6)
    assert describe([5])["sd"] is None


def test_wilson():
    low, high = wilson(0, 10)
    assert low == 0 and 0.27 < high < 0.29 and wilson(0, 0) is None
