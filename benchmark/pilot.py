"""One trial run per model decides whether, and how often, it enters the formal runs."""
from __future__ import annotations

import json
import logging
from typing import Any

from .config import Model
from .evaluator import evaluate
from .omlx import OMLX
from .runner import QUOTA, SUCCESS, Runner

log = logging.getLogger(__name__)


def decide(durations: list[float], rules: dict[str, Any], full: int) -> tuple[str, int]:
    """(decision, offline trials) from the successful pilot's duration."""
    if not durations:
        return "skipped: no successful pilot", 0
    if durations[-1] <= rules["full_trials_under_s"]:
        return "full", full
    if durations[-1] <= rules["reduced_under_s"]:
        return "reduced: slow", min(full, rules["reduced_trials"])
    return "skipped: too slow", 0


def run_pilot(runner: Runner, model: Model, key: str | None, omlx: OMLX | None, gaz, routes) -> dict[str, Any]:
    path = runner.results / "pilot" / f"v{runner.bench.runs_version}" / f"{model.id}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    pilot = Runner(runner.bench, runner.results / "pilot", runner.hermes)
    group, rules = runner.bench.groups["offline_zh"], runner.bench.raw["pilot"]
    durations, notes, status = [], [], None
    start = len(pilot.attempts(model, group.name))
    for n in range(start + 1, start + rules["max_attempts"] + 1):
        record = pilot.attempt(model, group, 1, n, key, omlx)
        status = record["status"]
        notes.append(f"{status}: {record['reason']}")
        if status == QUOTA:
            return {"model": model.id, "decision": "postponed: quota", "offline_trials": 0, "notes": notes}
        if status == SUCCESS:
            durations.append(record["model_duration_s"])
            score = evaluate(record["answer"], gaz, routes, runner.bench.rubric)
            call = record["calls"][-1]
            limit = runner.bench.raw["generation"]["thinking_budget"]
            thinking = call["reasoning_tokens"]
            decision, trials = decide(durations, rules, group.trials_for(model))
            result = {
                "model": model.id, "decision": decision, "offline_trials": trials, "duration_s": durations[-1],
                "parsed_days": score.parsed_days, "level1": score.level1, "unknown_places": score.unknown_places,
                "reasoning_tokens": thinking, "thinking_budget_kept": None if thinking is None else thinking <= limit * 1.1,
                "engine": record["server"].get("engine"), "output_tokens_per_s": call["output_tokens_per_s"],
                "tools_offered": record["tools_offered"], "notes": notes}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            return result
    result = {"model": model.id, "decision": decide([], rules, 0)[0], "offline_trials": 0, "notes": notes}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
