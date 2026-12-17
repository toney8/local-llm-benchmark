"""Geocode datasets/places.yaml with OpenStreetMap Nominatim. Existing entries are kept."""
import datetime as dt
import json
import time
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "datasets" / "places.json"


def main() -> None:
    places = yaml.safe_load((ROOT / "datasets" / "places.yaml").read_text(encoding="utf-8"))
    done = json.loads(OUT.read_text()) if OUT.exists() else {}
    with httpx.Client(headers={"User-Agent": "local-llm-benchmark/1.0"}, timeout=30) as client:
        for pid, spec in places.items():
            if pid in done:
                continue
            for query in filter(None, (spec["query"], spec.get("fallback"))):
                hits = client.get("https://nominatim.openstreetmap.org/search", params={
                    "q": query, "format": "jsonv2", "limit": 1, "countrycodes": "us"}).raise_for_status().json()
                time.sleep(1.1)
                if hits:
                    h = hits[0]
                    done[pid] = {"lat": float(h["lat"]), "lon": float(h["lon"]), "osm": f"{h['osm_type']}/{h['osm_id']}",
                                 "name": h["display_name"], "query": query,
                                 "geocoded_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
                    break
            else:
                print("NOT FOUND", pid)
            OUT.write_text(json.dumps(done, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(len(done), "places")


if __name__ == "__main__":
    main()
