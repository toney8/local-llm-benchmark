"""Write the hashes of everything that defines a benchmark version. Run once per version, before the formal runs."""
import datetime as dt
import hashlib
import json
from pathlib import Path

from benchmark.config import ROOT, load_benchmark

bench = load_benchmark()
path = ROOT / "configs" / f"lock-v{bench.version}.json"
if path.exists():
    raise SystemExit(f"{path.name} exists; a changed definition needs a new version")
files = [*sorted((ROOT / "prompts").glob("*.txt")), ROOT / "configs" / "rubric.yaml"]
path.write_text(json.dumps({
    "version": bench.version, "locked_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    "config_hash": bench.config_hash,
    "files": {str(Path(f).relative_to(ROOT)): hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files},
    "reference_minutes": {k: v["minutes"] for k, v in json.loads((ROOT / "datasets/routes.json").read_text())["legs"].items()},
}, indent=1, sort_keys=True) + "\n")
print("locked", path.name)
