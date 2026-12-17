"""Deterministic scoring of one itinerary against configs/rubric.yaml."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .parser import Day, parse_itinerary, parse_minutes
from .places import HOME, Gazetteer
from .routes import GoogleChecker, RouteTable

PASS, FAIL, PENDING = "pass", "fail", "pending"
_ARROW = re.compile(r"\s*(?:→|⟶|➜|➔|⇒|—>|–>|->|=>|>|至|⇄|↔)\s*")
_STAY = re.compile(
    r"停留|景区内|不移动|全天|当地|本地|周边|附近|园区|公园内|原地|休息|机动|缓冲|在家|无移动|市区|镇内|"
    r"stay|local|rest|in[- ]park|full day|buffer|home|explore|around|no driv|^[\s\-–—/]*$", re.I)
_INCLUDES_VISIT = re.compile(r"含(?:游览|游玩|停留|观光|景点)|包括(?:游览|游玩|停留)|includ\w+ (?:stops|sightseeing|visit)", re.I)


@dataclass
class DayScore:
    date: str | None
    stops: list[str]
    claimed_min: float | None
    reference_min: float | None
    error_min: float | None
    drive_limit: str          # pass / fail / pending
    accuracy: str             # pass / fail / pending / n/a
    borderline: bool
    google: bool
    unknown_places: list[str]
    includes_visit_time: bool
    route_text: str
    drive_text: str


@dataclass
class Evaluation:
    parsed_days: int
    checks: dict[str, bool]
    level1: str
    level2: str
    level3: str
    drivable: str                      # level 2's driving rule on its own, without level 1
    visited: list[str]
    missing_destinations: list[str]
    unknown_places: list[str]
    flags: list[str]
    days: list[DayScore] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _combine(states: list[str]) -> str:
    if FAIL in states:
        return FAIL
    return PENDING if PENDING in states else PASS


def route_stops(text: str, gaz: Gazetteer, lodging: str = "", answer: str = "") -> tuple[list[str], list[str]]:
    """(known stops in order, unrecognised segment texts) from the from→to cell.

    A segment naming alternatives ("Temecula / Palm Springs") is settled by the lodging cell if
    that names one of them, otherwise the first one counts. An unfamiliar spelling is looked up in
    the rest of the answer: "奇里卡胡阿（Chiricahua）" explains a later bare "奇里卡胡阿".
    """
    hotels = gaz.find(lodging)
    stops, unknown = [], []
    segments = [s for s in _ARROW.split(text) if s.strip()]
    for segment in segments:
        head = re.split(r"[（(]", segment, maxsplit=1)[0]
        found = gaz.find(head) or gaz.find(segment)
        if not found and len(name := head.strip(" *　")) > 1:
            for gloss in re.finditer(re.escape(name) + r"\s*[（(]([^）)]*)", answer):
                found = found or gaz.find(gloss[1])
        if not found:
            if len(segments) > 1 and not _STAY.search(segment):
                unknown.append(segment.strip())
            continue
        if segment is segments[-1]:
            found = [p for p in found if p in hotels] or found
        if not stops or stops[-1] != found[0]:
            stops.append(found[0])
    return stops, unknown


def evaluate(text: str, gaz: Gazetteer, routes: RouteTable, rubric: dict[str, Any],
             google: GoogleChecker | None = None, use_google_api: bool = False) -> Evaluation:
    days = parse_itinerary(text)
    trip = rubric["trip"]
    start, latest = trip["start_date"], trip["latest_return"]
    rows: list[tuple[Day, list[str], list[str]]] = []
    for day in days:
        stops, unknown = route_stops(day.route, gaz, day.lodging, text)
        rows.append((day, stops, unknown))

    end_index = _return_index(rows)
    trip_rows = rows[: end_index + 1] if end_index is not None else rows
    _insert_side_visits(trip_rows, gaz)

    visited = {p for _, stops, _ in trip_rows for p in stops if p in gaz.required}
    dates = [d.date for d, _, _ in trip_rows]
    contiguous = bool(dates) and None not in dates and all(
        b - a == dt.timedelta(days=1) for a, b in zip(dates, dates[1:]))  # type: ignore[operator]
    last = len(trip_rows) - 1
    checks = {
        "parsed": len(days) > 0,
        "starts_on_date": bool(dates) and dates[0] == start,
        "starts_in_los_angeles": bool(trip_rows) and trip_rows[0][1][:1] == [HOME],
        "returns_to_los_angeles": end_index is not None,
        "returns_in_time": end_index is not None and dates[-1] is not None and dates[-1] <= latest,
        "all_destinations": len(visited) == len(gaz.required),
        "every_day_listed": contiguous,
        "weekdays_correct": bool(dates) and all(
            d.date is not None and d.weekday == d.date.weekday() for d, _, _ in trip_rows),
        "all_columns": bool(trip_rows) and all(
            not [m for m in d.missing if not (m == "lodging" and i == last)]
            for i, (d, _, _) in enumerate(trip_rows)),
    }
    level1 = PASS if all(checks.values()) else FAIL

    scores, flags = _score_days(text, trip_rows, gaz, routes, rubric, google, use_google_api)
    driving = [s for s in scores if len(s.stops) > 1 or s.unknown_places]
    drivable = _combine([s.drive_limit for s in driving]) if driving else FAIL
    accurate = _combine([s.accuracy for s in driving]) if driving else FAIL
    level2 = drivable if level1 == PASS else FAIL
    level3 = FAIL if level2 == FAIL else _combine([level2, accurate])
    return Evaluation(
        parsed_days=len(days), checks=checks, level1=level1, level2=level2, level3=level3, drivable=drivable,
        visited=sorted(visited), missing_destinations=sorted(set(gaz.required) - visited),
        unknown_places=sorted({u for s in scores for u in s.unknown_places}), flags=flags, days=scores)


def _return_index(rows: list[tuple[Day, list[str], list[str]]]) -> int | None:
    """The day the trip gets back to Los Angeles (the last arrival there)."""
    for i in range(len(rows) - 1, 0, -1):
        day, stops, unknown = rows[i]
        arrives = len(stops) > 1 or (unknown and unknown[-1] != _ARROW.split(day.route.strip())[-1].strip())
        if arrives and stops and stops[-1] == HOME:
            return i
    return None


def _insert_side_visits(rows: list[tuple[Day, list[str], list[str]]], gaz: Gazetteer) -> None:
    """A destination that only appears in a day's plan becomes a detour on that day.

    The detour counts towards the 5-hour limit. The claimed time is compared with whichever is
    closer, the route as written or the route with the detour (see `_score_days`).
    """
    endpoints = {p for _, stops, _ in rows for p in stops}
    for pid in gaz.required:
        if pid in endpoints:
            continue
        for day, stops, _ in rows:
            if pid not in gaz.find(day.plan) or not stops:
                continue
            if len(stops) == 1:
                stops.extend([pid, stops[0]])
            else:
                stops.insert(len(stops) - 1, pid)
            break


def _score_days(text: str, rows: list[tuple[Day, list[str], list[str]]], gaz: Gazetteer, routes: RouteTable,
                rubric: dict[str, Any], google: GoogleChecker | None, use_api: bool) -> tuple[list[DayScore], list[str]]:
    limit, tolerance = rubric["trip"]["max_drive_minutes"], rubric["tolerance_minutes"]
    (low, high), (err_low, err_high) = rubric["borderline"]["drive_minutes"], rubric["borderline"]["error_minutes"]
    scores: list[DayScore] = []
    flags: list[str] = []
    previous: str | None = None
    slept: list[str] = []   # places named as last night's lodging
    for day, stops, unknown in rows:
        path = list(stops)
        written, _ = route_stops(day.route, gaz, day.lodging, text)
        if previous and path and path[0] != previous and path[0] not in slept and not unknown:
            jump = routes.minutes(previous, path[0])
            if jump is None or jump > rubric["discontinuity_minutes"]:
                flags.append(f"{day.date}: starts in {path[0]} but the day before ended in {previous}")
                path.insert(0, previous)
        if unknown:
            previous = None   # the day may have ended at the place we do not know
        elif path:
            previous = path[-1]
        slept = gaz.find(day.lodging)
        claimed = parse_minutes(day.drive)
        moving = len(path) > 1
        reference = routes.path_minutes(path) if moving and not unknown else None
        error = claimed - reference if claimed is not None and reference is not None else None
        claim_path = path
        if error is not None and len(written) > 1 and written != path:
            direct = routes.path_minutes(written)
            if direct is not None and abs(claimed - direct) < abs(error):  # type: ignore[operator]
                error, claim_path = claimed - direct, written  # type: ignore[operator]
        border_drive = reference is not None and low <= reference <= high
        border_error = error is not None and err_low <= abs(error) <= err_high
        drive_limit, accuracy, used_google = PASS, "n/a", False
        if moving or unknown:
            drive_limit = PENDING if reference is None or border_drive else (PASS if reference <= limit else FAIL)
            if claimed is None:
                accuracy = FAIL if not unknown else PENDING
            elif error is None or border_error:
                accuracy = PENDING
            else:
                accuracy = PASS if abs(error) <= tolerance else FAIL
            def ask(stops_: list[str]) -> dict | None:
                if google is None:
                    return None
                return google.check(stops_, claimed, limit, tolerance) if use_api else google.lookup(stops_, claimed)

            if border_drive and (verdict := ask(path)):
                used_google, drive_limit = True, FAIL if verdict["over_limit"] else PASS
            if border_error and (verdict := ask(claim_path)) and verdict["within_tolerance"] is not None:
                used_google, accuracy = True, PASS if verdict["within_tolerance"] else FAIL
        for pid, closed in rubric.get("closed_days", {}).items():
            if day.date in closed and (pid in path[1:] or (len(path) == 1 and pid in path)):
                flags.append(f"{day.date}: {pid} is closed that day")
        includes_visit = bool(_INCLUDES_VISIT.search(day.drive))
        if includes_visit and accuracy == FAIL:
            accuracy = PENDING
        scores.append(DayScore(
            date=day.date.isoformat() if day.date else None, stops=path, claimed_min=claimed,
            reference_min=None if reference is None else round(reference, 1),
            error_min=None if error is None else round(error, 1), drive_limit=drive_limit, accuracy=accuracy,
            borderline=border_drive or border_error, google=used_google, unknown_places=unknown,
            includes_visit_time=includes_visit, route_text=day.route, drive_text=day.drive))
    return scores, flags
