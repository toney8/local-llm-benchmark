"""Score all saved trials and write CSV/JSON summaries. Raw files are only read."""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from . import places
from .config import ROOT, Benchmark, Model, read_key
from .evaluator import PASS, PENDING, evaluate
from .metrics import describe, drive_accuracy, wilson
from .routes import GoogleChecker, RouteTable
from .runner import FINISHED, SUCCESS, settled


def load_attempts(results: Path, version: str) -> list[dict[str, Any]]:
    return [settled(json.loads(p.read_text(encoding="utf-8")))
            for p in sorted((results / "raw" / f"v{version}").glob("*/*/t*.a*.json"))]


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["empty"])
        writer.writeheader()
        writer.writerows(rows)


def google_checks(attempts: list[dict[str, Any]], gaz, routes, rubric, google: GoogleChecker) -> None:
    """Spend the small Google budget where a verdict can still change a run's level."""
    for want in ("level2", "level3"):
        for a in attempts:
            if a["status"] != SUCCESS:
                continue
            for _ in range(20):
                e = evaluate(a["answer"], gaz, routes, rubric, google)
                if getattr(e, want) != PENDING or google.budget_left() <= 0:
                    break
                before = len(google.data["verdicts"])
                evaluate(a["answer"], gaz, routes, rubric, google, use_google_api=True)
                if len(google.data["verdicts"]) == before:
                    break


def score_all(bench: Benchmark, models: dict[str, Model], use_google: bool = False,
              results: Path = ROOT / "results") -> dict[str, Any]:
    gaz = places.load()
    routes = RouteTable(gaz, online=True)
    key = read_key("GOOGLE_MAPS_API_KEY", "llm-bench-gmaps") if use_google else None
    google = GoogleChecker(gaz, key)
    attempts = load_attempts(results, bench.runs_version)
    if use_google:
        google_checks(attempts, gaz, routes, bench.rubric, google)
    trials, days = [], []
    for a in attempts:
        calls = a["calls"]
        e = evaluate(a["answer"], gaz, routes, bench.rubric, google) if a["status"] == SUCCESS else None
        acc = drive_accuracy(e.as_dict()["days"], bench.rubric["long_drive_minutes"], bench.rubric["tolerance_minutes"]) if e else {}
        thinking = [c["reasoning_tokens"] for c in calls if c["reasoning_tokens"] is not None]
        budget = bench.raw["generation"]["thinking_budget"]
        row = {
            "run_id": a["run_id"], "model": a["model"]["id"], "group": a["group"], "trial": a["trial"], "attempt": a["attempt"],
            "status": a["status"], "reason": a["reason"], "started_at": a["started_at"],
            "level1": e and e.level1, "level2": e and e.level2, "level3": e and e.level3, "drivable": e and e.drivable,
            "failed_checks": " ".join(k for k, v in e.checks.items() if not v) if e else None,
            "over_limit_days": sum(d.drive_limit == "fail" for d in e.days) if e else None,
            "driving_days": acc.get("driving_days"), "scored_days": acc.get("scored_days"), "mae_min": acc.get("mae"),
            "median_abs_error_min": acc.get("median_abs_error"), "mean_signed_error_min": acc.get("mean_signed_error"),
            "unknown_places": "; ".join(e.unknown_places) if e else None, "flags": "; ".join(e.flags) if e else None,
            "model_s": a["model_duration_s"], "agent_s": a["agent_duration_s"], "calls": len(calls),
            "searches": sum(t["name"] == "web_search" for c in calls for t in c["tool_calls"]),
            "page_reads": sum(t["name"] == "web_extract" for c in calls for t in c["tool_calls"]),
            "first_ttft_s": calls[0]["ttft_s"] if calls else None,
            "last_call_tokens_per_s": calls[-1]["output_tokens_per_s"] if calls else None,
            "output_tokens": sum(c["output_tokens"] or 0 for c in calls),
            "reasoning_tokens": sum(thinking) if thinking else None,
            "thinking_budget_hit": any(t >= budget - 8 for t in thinking) if thinking else None,
        }
        trials.append(row)
        for d in (e.days if e else []):
            days.append({"run_id": a["run_id"], "model": a["model"]["id"], "group": a["group"], **d.__dict__,
                         "stops": ">".join(d.stops), "unknown_places": "; ".join(d.unknown_places)})
    summary = [summarize(m.id, g, [t for t in trials if t["model"] == m.id and t["group"] == g],
                         [d for d in days if d["model"] == m.id and d["group"] == g], bench, g_spec.trials_for(m))
               for g, g_spec in bench.groups.items() for m in models.values() if g_spec.trials_for(m)]
    out = results / "processed" / f"v{bench.version}"
    _write(out / "trials.csv", trials)
    _write(out / "days.csv", days)
    _write(out / "legs.csv", leg_table(days))
    _write(out / "summary.csv", [flatten(s) for s in summary])
    data = {"version": bench.version, "summary": summary, "missing_legs": sorted(routes.missing),
            "unknown_places": Counter(p for t in trials if t["unknown_places"] for p in t["unknown_places"].split("; ")).most_common(),
            "google_requests": google.data["requests"]}
    (out / "summary.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {**data, "trials": trials, "days": days}


def summarize(model: str, group: str, trials: list[dict[str, Any]], days: list[dict[str, Any]], bench: Benchmark,
              planned: int) -> dict[str, Any]:
    finished = [t for t in trials if t["status"] in FINISHED]
    answered = [t for t in trials if t["status"] == SUCCESS]
    n = len(finished)   # a finished run without an itinerary counts against the model

    def level(name: str) -> dict[str, Any]:
        yes = sum(t[name] == PASS for t in answered)
        return {"pass": yes, "pending": sum(t[name] == PENDING for t in answered), "n": n,
                "rate": yes / n if n else None, "ci95": wilson(yes, n)}

    parsed = [{**d, "stops": d["stops"].split(">") if d["stops"] else [],
               "unknown_places": [p for p in d["unknown_places"].split("; ") if p]} for d in days]
    checks = Counter(c for t in answered for c in (t["failed_checks"] or "").split())
    hits = [t["thinking_budget_hit"] for t in answered if t["thinking_budget_hit"] is not None]
    return {
        "model": model, "group": group, "planned": planned, "finished": n, "answered": len(answered),
        "statuses": dict(Counter(t["status"] for t in trials)),
        "level1": level("level1"), "level2": level("level2"), "level3": level("level3"), "drivable": level("drivable"),
        "failed_checks": dict(checks),
        "accuracy": drive_accuracy(parsed, bench.rubric["long_drive_minutes"], bench.rubric["tolerance_minutes"]),
        "mae_per_run": describe(t["mae_min"] for t in answered),
        "model_s": describe(t["model_s"] for t in answered), "ttft_s": describe(t["first_ttft_s"] for t in answered),
        "tokens_per_s": describe(t["last_call_tokens_per_s"] for t in answered),
        "output_tokens": describe(t["output_tokens"] for t in answered),
        "searches": describe(t["searches"] for t in answered),
        "thinking_budget_hit_rate": sum(hits) / len(hits) if hits else None,
    }


def leg_table(days: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every route driven, with what the models claimed for it."""
    seen: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for d in days:
        if d["error_min"] is not None:
            seen.setdefault((d["group"], d["stops"]), []).append(d)
    return [{"group": g, "route": route, "reference_min": rows[0]["reference_min"], "claims": len(rows),
             "claimed_mean_min": round(sum(r["claimed_min"] for r in rows) / len(rows), 1),
             "claimed_low_min": min(r["claimed_min"] for r in rows), "claimed_high_min": max(r["claimed_min"] for r in rows),
             "models": " ".join(sorted({r["model"] for r in rows}))}
            for (g, route), rows in sorted(seen.items(), key=lambda kv: (kv[0][0], -len(kv[1])))]


def flatten(item: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in item.items():
        if isinstance(v, dict) and k not in ("statuses", "failed_checks"):
            out |= flatten(v, f"{prefix}{k}.")
        else:
            out[prefix + k] = json.dumps(v) if isinstance(v, (dict, tuple, list)) else v
    return out
