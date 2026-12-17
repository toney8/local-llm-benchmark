"""Ground-truth driving times.

Primary source: Valhalla over OpenStreetMap (storable, ODbL). Borderline days are re-checked with
the Google Routes API; only the yes/no verdict is kept, never Google's duration.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import httpx
import yaml

from .places import DATASETS, Gazetteer

log = logging.getLogger(__name__)
VALHALLA = "https://valhalla1.openstreetmap.de/route"
GOOGLE = "https://routes.googleapis.com/directions/v2:computeRoutes"


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def closed_points(path: Path = DATASETS / "closures.yaml") -> list[dict[str, float]]:
    """Points on closed roads, which Valhalla is told to avoid."""
    closures = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else []
    return [{"lat": lat, "lon": lon} for c in closures or [] for lat, lon in c["avoid"]]


@dataclass
class RouteTable:
    """Cached leg durations, keyed "origin>destination". Each leg is fetched at most once."""
    gazetteer: Gazetteer
    path: Path = DATASETS / "routes.json"
    online: bool = False
    min_interval_s: float = 1.1
    legs: dict[str, dict] = field(default_factory=dict)
    missing: set[str] = field(default_factory=set)
    _last: float = 0.0

    def __post_init__(self) -> None:
        if self.path.exists():
            self.legs = json.loads(self.path.read_text(encoding="utf-8"))["legs"]

    def minutes(self, origin: str, destination: str) -> float | None:
        if origin == destination:
            return 0.0
        key = f"{origin}>{destination}"
        if key not in self.legs and self.online:
            self._fetch(key, origin, destination)
        if key not in self.legs:
            self.missing.add(key)
            return None
        return self.legs[key]["minutes"]

    def path_minutes(self, stops: Sequence[str]) -> float | None:
        total = 0.0
        for a, b in zip(stops, stops[1:]):
            leg = self.minutes(a, b)
            if leg is None:
                return None
            total += leg
        return total

    def _fetch(self, key: str, origin: str, destination: str) -> None:
        points = [self.gazetteer.coords[p] for p in (origin, destination)]
        body = {"locations": [{"lat": a, "lon": b} for a, b in points], "costing": "auto", "units": "kilometers"}
        if closed := closed_points():
            body["exclude_locations"] = closed
        for attempt in range(4):
            time.sleep(max(0.0, self.min_interval_s - (time.monotonic() - self._last)))
            self._last = time.monotonic()
            try:
                response = httpx.post(VALHALLA, json=body, timeout=40,
                                      headers={"User-Agent": "local-llm-benchmark/1.0"})
                if response.status_code == 200:
                    summary = response.json()["trip"]["summary"]
                    self.legs[key] = {
                        "origin": origin, "destination": destination,
                        "minutes": round(summary["time"] / 60, 1), "km": round(summary["length"], 1),
                        "source": "Valhalla (valhalla1.openstreetmap.de), OpenStreetMap data, ODbL",
                        "traffic": "none (free-flow profile)", "queried_at": _now()}
                    _save(self.path, {"schema": 1, "legs": self.legs})
                    return
                log.warning("valhalla %s: HTTP %s", key, response.status_code)
            except httpx.HTTPError as exc:
                log.warning("valhalla %s: %s", key, exc)
            time.sleep(5 * (attempt + 1))


@dataclass
class GoogleChecker:
    """Answers "over 5 h?" and "claim within tolerance?" for one day. Stores verdicts only."""
    gazetteer: Gazetteer
    api_key: str | None
    path: Path = DATASETS / "google_verdicts.json"
    daily_cap: int = 100
    total_cap: int = 200
    data: dict = field(default_factory=lambda: {"schema": 1, "requests": {}, "verdicts": {}})
    _session: dict[str, float] = field(default_factory=dict)   # memory only, never written

    def __post_init__(self) -> None:
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    @staticmethod
    def key(stops: Sequence[str], claimed: float | None) -> str:
        return ">".join(stops) + f"|{'' if claimed is None else round(claimed)}"

    def lookup(self, stops: Sequence[str], claimed: float | None) -> dict | None:
        return self.data["verdicts"].get(self.key(stops, claimed))

    def budget_left(self) -> int:
        used = self.data["requests"]
        today = dt.date.today().isoformat()
        return min(self.daily_cap - used.get(today, 0), self.total_cap - sum(used.values()))

    def check(self, stops: Sequence[str], claimed: float | None, limit: float, tolerance: float) -> dict | None:
        found = self.lookup(stops, claimed)
        if found:
            return found
        minutes = self._query(tuple(stops))
        if minutes is None:
            return None
        verdict = {"over_limit": minutes > limit, "checked_at": _now(),
                   "within_tolerance": None if claimed is None else abs(claimed - minutes) <= tolerance}
        self.data["verdicts"][self.key(stops, claimed)] = verdict
        _save(self.path, self.data)
        return verdict

    def _query(self, stops: tuple[str, ...]) -> float | None:
        cached = self._session.get(">".join(stops))
        if cached is not None:
            return cached
        if not self.api_key or self.budget_left() <= 0:
            return None

        def point(pid: str) -> dict:
            lat, lon = self.gazetteer.coords[pid]
            return {"location": {"latLng": {"latitude": lat, "longitude": lon}}}

        today = dt.date.today().isoformat()
        self.data["requests"][today] = self.data["requests"].get(today, 0) + 1
        _save(self.path, self.data)
        try:
            response = httpx.post(GOOGLE, timeout=30, headers={
                "X-Goog-Api-Key": self.api_key, "X-Goog-FieldMask": "routes.duration"}, json={
                "origin": point(stops[0]), "destination": point(stops[-1]),
                "intermediates": [point(p) for p in stops[1:-1]],
                "travelMode": "DRIVE", "routingPreference": "TRAFFIC_UNAWARE"})
            if response.status_code != 200:
                log.warning("google routes: HTTP %s", response.status_code)
                return None
            minutes = float(response.json()["routes"][0]["duration"].rstrip("s")) / 60
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            log.warning("google routes: %s", type(exc).__name__)
            return None
        self._session[">".join(stops)] = minutes
        return minutes
