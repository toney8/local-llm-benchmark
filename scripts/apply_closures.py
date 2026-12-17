"""Re-route every saved leg around the roads in datasets/closures.yaml.

Only legs that today's map would take over a closed road are replaced; all other times stay as they were.

  PYTHONPATH=. uv run python scripts/apply_closures.py
"""
import json
import time

import httpx

from benchmark.places import DATASETS, load
from benchmark.routes import VALHALLA, _now, _save, closed_points

PATH = DATASETS / "routes.json"


def route(client: httpx.Client, points: list[tuple[float, float]], avoid: list[dict]) -> dict:
    body = {"locations": [{"lat": a, "lon": b} for a, b in points], "costing": "auto", "units": "kilometers",
            **({"exclude_locations": avoid} if avoid else {})}
    for attempt in range(5):
        time.sleep(1.1 + 5 * attempt)
        try:
            r = client.post(VALHALLA, json=body)
            if r.status_code == 200:
                s = r.json()["trip"]["summary"]
                return {"minutes": round(s["time"] / 60, 1), "km": round(s["length"], 1)}
        except httpx.HTTPError:
            pass
    raise SystemExit("Valhalla does not answer; nothing was saved")


def main() -> None:
    coords, avoid = load().coords, closed_points()
    legs = json.loads(PATH.read_text(encoding="utf-8"))["legs"]
    with httpx.Client(timeout=40, headers={"User-Agent": "local-llm-benchmark/1.0"}) as client:
        for key, leg in sorted(legs.items()):
            points = [coords[leg["origin"]], coords[leg["destination"]]]
            around = route(client, points, avoid)
            if abs(around["minutes"] - leg["minutes"]) < 0.5:
                continue
            through = route(client, points, [])
            if around["minutes"] - through["minutes"] >= 1:
                print(f"{key}: {leg['minutes']} -> {around['minutes']}", flush=True)
                legs[key] = {**leg, **around, "avoids_closures": True, "queried_at": _now()}
            else:
                print(f"{key}: kept {leg['minutes']} (map or router changed, not the closure: {around['minutes']})", flush=True)
    _save(PATH, {"schema": 1, "legs": legs})


if __name__ == "__main__":
    main()
