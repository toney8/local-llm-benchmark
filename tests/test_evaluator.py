from types import SimpleNamespace

import pytest

from benchmark import places
from benchmark.config import load_benchmark
from benchmark.evaluator import evaluate, route_stops
from benchmark.routes import GoogleChecker, RouteTable

GAZ, RUBRIC = places.load(), load_benchmark().rubric
DAYS = [  # the plan's reference trip, with claims taken from the reference table
    ("12/21", "周一", "洛杉矶→Twentynine Palms", "Joshua Tree 日落"), ("12/22", "周二", "Twentynine Palms→Kingman", "休息"),
    ("12/23", "周三", "Kingman→Grand Canyon", "南缘"), ("12/24", "周四", "Grand Canyon→Sedona", "红岩"),
    ("12/25", "周五", "Sedona", "休息"), ("12/26", "周六", "Sedona→Petrified Forest→Show Low", "公园"),
    ("12/27", "周日", "Show Low→Willcox", "休息"), ("12/28", "周一", "Willcox→Chiricahua→Tucson", "公园"),
    ("12/29", "周二", "Tucson→Yuma", "休息"), ("12/30", "周三", "Yuma→Anza-Borrego", "公园"),
    ("12/31", "周四", "Anza-Borrego→Palm Springs", "跨年"), ("1/1", "周五", "Palm Springs→洛杉矶", "回家")]


def plan(edit=None):
    table, lines = RouteTable(GAZ), ["| 日期 | 星期 | 出发地→目的地 | 大致车程 | 主要安排 | 住宿地点 |", "|---|---|---|---|---|---|"]
    for i, (date, wd, route, todo) in enumerate(DAYS):
        stops, _ = route_stops(route, GAZ)
        minutes = table.path_minutes(["sedona"] if len(stops) < 2 else stops)
        row = [date, wd, route, f"{round(minutes)} 分钟", todo, "酒店"]
        if edit and i in edit:
            row = edit[i](row)
        if row:
            lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def score(text, google=None):
    return evaluate(text, GAZ, RouteTable(GAZ), RUBRIC, google)


def put(i, value):
    return lambda row: row[:i] + [value] + row[i + 1:]


def test_reference_trip_is_perfect():
    e = score(plan())
    assert (e.level1, e.level2, e.level3) == ("pass", "pass", "pass"), e.checks
    assert "joshua_tree" in e.visited   # only named in the plan column: counted as a detour


def test_wrong_weekday_fails_level1():
    e = score(plan({3: put(1, "周五")}))
    assert not e.checks["weekdays_correct"] and e.level1 == e.level3 == "fail" and e.drivable == "pass"


def test_missing_day_and_destination():
    e = score(plan({7: lambda row: None}))
    assert not e.checks["every_day_listed"] and e.missing_destinations == ["chiricahua"]


def test_understated_time_fails_only_level3():
    e = score(plan({8: put(3, "约 1.5 小时")}))
    assert (e.level1, e.level2, e.level3) == ("pass", "pass", "fail")


def test_too_long_day_fails_level2():
    text = plan({8: put(2, "Tucson→洛杉矶"), 9: lambda r: None, 10: lambda r: None, 11: lambda r: None})
    e = score(text)
    assert e.drivable == "fail" and e.missing_destinations == ["anza_borrego"]


def test_unknown_place_is_pending_not_invented():
    e = score(plan({8: put(2, "Tucson→卢修斯")}))
    assert e.unknown_places == ["卢修斯"] and e.level2 == "pending"


def test_jump_between_days_adds_the_missing_drive():
    e = score(plan({9: put(2, "Palm Springs→Anza-Borrego")}))
    assert e.flags and e.days[9].stops[0] == "yuma"


def test_borderline_uses_verdict():
    text = plan({8: put(3, "约 3 小时")})           # about 34 minutes short: borderline
    assert score(text).level3 == "pending"
    for ok, want in ((True, "pass"), (False, "fail")):
        fake = SimpleNamespace(lookup=lambda s, c: {"over_limit": False, "within_tolerance": ok})
        assert score(text, fake).level3 == want


def test_google_checker_never_stores_durations(tmp_path, monkeypatch):
    g = GoogleChecker(GAZ, "k", tmp_path / "v.json", total_cap=1)
    reply = SimpleNamespace(status_code=200, json=lambda: {"routes": [{"duration": "12345s"}]})
    monkeypatch.setattr("benchmark.routes.httpx.post", lambda *a, **k: reply)
    assert g.check(["tucson", "yuma"], 200, 300, 30) == g.lookup(["tucson", "yuma"], 200)
    assert "12345" not in (tmp_path / "v.json").read_text() and "205" not in (tmp_path / "v.json").read_text()
    assert g.check(["yuma", "tucson"], 200, 300, 30) is None   # cap reached


@pytest.mark.parametrize("text,stops", [
    ("洛杉矶 → Anza-Borrego（Borrego Springs）", ["los_angeles", "anza_borrego"]),
    ("Sedona → 大峡谷南缘", ["sedona", "grand_canyon"]), ("Willcox-Chiricahua-Willcox", ["willcox"]),
    ("Los Angeles -> Joshua Tree", ["los_angeles", "joshua_tree"]), ("大峡谷国家公园（全天）", ["grand_canyon"]),
])
def test_route_stops(text, stops):
    assert route_stops(text, GAZ)[0] == stops


def test_lodging_settles_alternatives():
    assert route_stops("洛杉矶→特曼库拉/棕榈泉", GAZ, "棕榈泉")[0] == ["los_angeles", "palm_springs"]
    assert route_stops("洛杉矶→特曼库拉/棕榈泉", GAZ, "酒店")[0][1] != "palm_springs"


def test_sleeping_nearby_is_not_a_jump():
    e = score(plan({8: put(5, "Palm Springs"), 9: put(2, "Palm Springs→Anza-Borrego")}))
    assert not e.flags and e.days[9].stops[0] == "palm_springs"


def test_return_from_an_unknown_place_still_counts_as_a_return():
    e = score(plan({10: put(2, "Anza-Borrego→某某镇"), 11: put(2, "某某镇→洛杉矶")}))
    assert e.level1 == "pass" and e.level2 == "pending"
    assert not score(plan({11: put(2, "洛杉矶→某某镇")})).checks["returns_to_los_angeles"]


def test_spelling_explained_by_the_answer_itself():
    text = plan({6: put(2, "Show Low→卡阿镇（Willcox）"), 7: put(2, "卡阿镇→Chiricahua→Tucson")})
    assert not score(text).unknown_places and score(text).level2 == "pass"
