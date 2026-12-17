"""./bench — check, pilot, run, score."""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
from typing import Any

import httpx

from . import places
from .config import ROOT, Benchmark, ConfigError, Model, load_benchmark, load_models, load_server
from .evaluator import evaluate
from .omlx import OMLX, SettingsGuard
from .pilot import run_pilot
from .routes import RouteTable
from .runner import SUCCESS, QuotaExhausted, Runner, free_gb, gateway_paused, model_ready

log = logging.getLogger("bench")
BACKUP = ROOT / "results" / "work" / "omlx-settings-backup.json"


def doctor(bench: Benchmark, models: list[Model]) -> list[str]:
    """Everything that must be true before a run. Returns the problems found."""
    problems = []
    if not shutil.which("docker"):
        problems.append("Docker is not installed")
    elif subprocess.run(["docker", "info"], capture_output=True).returncode:
        problems.append("Docker is not running")
    elif subprocess.run(["docker", "image", "inspect", bench.raw["hermes"]["image"]], capture_output=True).returncode:
        problems.append(f"Hermes image missing: docker pull {bench.raw['hermes']['image']}")
    if free_gb() < 10:
        problems.append(f"only {free_gb():.0f} GB of disk space left")
    for server in {m.server for m in models}:
        key = server.api_key()
        if server.key_env and not key:
            problems.append(f"no API key: set {server.key_env}")
            continue
        try:
            r = httpx.get(f"{server.base_url}/models", timeout=20, headers={"Authorization": f"Bearer {key}"} if key else {})
            if r.status_code != 200:
                problems.append(f"{server.base_url}: HTTP {r.status_code}")
        except httpx.HTTPError as exc:
            problems.append(f"{server.base_url}: not reachable ({type(exc).__name__})")
    return problems


def resolve(name: str, models: dict[str, Model]) -> Model:
    """A configured id, or any model id the default server lists."""
    if name in models:
        return models[name]
    server = load_server("default")
    key = server.api_key()
    r = httpx.get(f"{server.base_url}/models", timeout=20, headers={"Authorization": f"Bearer {key}"} if key else {})
    r.raise_for_status()
    served = [m["id"] for m in r.json()["data"]]
    hits = [s for s in served if s == name or s == name.split("/")[-1]]
    if len(hits) != 1:
        raise ConfigError(f"unknown model {name!r}. Configured: {', '.join(models)}. Served: {', '.join(served)}")
    return Model(hits[0].lower(), hits[0], "local", server, hits[0])


def cmd_run(args: argparse.Namespace, bench: Benchmark, models: dict[str, Model]) -> int:
    chosen = [resolve(n, models) for n in args.models] if args.models else list(models.values())
    problems = doctor(bench, chosen)
    if problems:
        print("\n".join(f"✗ {p}" for p in problems))
        return 1
    gaz, routes, runner, code = places.load(), RouteTable(places.load(), online=True), Runner(bench), 0
    with gateway_paused(args.pause_container):
        for model in chosen:
            key = model.server.api_key()
            try:
                with model_ready(model, key, BACKUP) as omlx:
                    pilot = run_pilot(runner, model, key, omlx, gaz, routes)
                    print(json.dumps({k: v for k, v in pilot.items() if k != "notes"}, ensure_ascii=False), flush=True)
                    if args.pilot or not pilot["offline_trials"]:
                        code = code or (0 if pilot["offline_trials"] else 3)
                        continue
                    for name in args.groups or bench.groups:
                        group = bench.groups[name]
                        target = group.trials_for(model)
                        if args.quick:
                            target = min(3, target) if name == "offline_zh" else 0
                        elif name.startswith("offline"):
                            target = min(target, pilot["offline_trials"])
                        if target:
                            print(model.id, name, runner.run_group(model, group, target, key, omlx, args.quick), flush=True)
            except QuotaExhausted as exc:
                log.warning("%s; run again later to resume", exc)
                code = 4
            except Exception:   # one model's failure must not stop the others
                log.exception("%s failed", model.id)
                code = 5
    return code


def cmd_show(args: argparse.Namespace, bench: Benchmark, models: dict[str, Model]) -> int:
    """Score one saved attempt and print every day."""
    record: dict[str, Any] = json.loads(open(args.file, encoding="utf-8").read())
    gaz = places.load()
    score = evaluate(record["answer"], gaz, RouteTable(gaz, online=True), bench.rubric)
    print(record["run_id"], record["status"], score.level1, score.level2, score.level3,
          [k for k, v in score.checks.items() if not v], score.unknown_places, score.flags)
    for d in score.days:
        print(f"  {d.date} {'>'.join(d.stops):50s} {d.claimed_min} {d.reference_min} {d.error_min} {d.drive_limit} {d.accuracy}")
    return 0 if record["status"] == SUCCESS else 1


def cmd_score(args: argparse.Namespace, bench: Benchmark, models: dict[str, Model]) -> int:
    from .report import write_report   # matplotlib is slow to import
    from .score import score_all
    results = ROOT / "results" / "pilot" if args.pilot else ROOT / "results"
    data = score_all(bench, models, use_google=args.google, results=results)
    print("report:", write_report(bench, models, data, results, "试跑样例" if args.pilot else "正式测试"))
    return 0


def cmd_perf(args: argparse.Namespace, bench: Benchmark, models: dict[str, Model]) -> int:
    from .perf import run_perf
    model = models[args.model]
    with gateway_paused(args.pause_container):
        print("saved:", run_perf(bench, model, model.server.api_key(), BACKUP, args.runs))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="bench", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check Docker, keys and servers")
    sub.add_parser("list", help="list configured models")
    run = sub.add_parser("run", help="pilot, then the formal runs; re-run to resume")
    run.add_argument("models", nargs="*", help="model ids (default: all configured)")
    run.add_argument("--pilot", action="store_true", help="pilot only")
    run.add_argument("--quick", action="store_true", help="3 offline runs, marked as preview")
    run.add_argument("--groups", nargs="+", choices=["offline_zh", "offline_en", "online_zh"])
    run.add_argument("--pause-container", metavar="NAME", help="stop this container during the runs, then start it again")
    show = sub.add_parser("show", help="score one saved result")
    show.add_argument("file")
    score = sub.add_parser("score", help="score everything saved so far; write CSV, charts and the report")
    score.add_argument("--google", action="store_true", help="re-check borderline days with the Google Routes API")
    score.add_argument("--pilot", action="store_true", help="use the pilot runs (sample report)")
    perf = sub.add_parser("perf", help="engine speed comparison (oMLX only)")
    perf.add_argument("model", nargs="?", default="qwen4-35b-4bit")
    perf.add_argument("--runs", type=int, default=5)
    perf.add_argument("--pause-container", metavar="NAME")
    sub.add_parser("restore", help="put oMLX settings back after a crash")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        bench, models = load_benchmark(), load_models()
        if args.command == "doctor":
            problems = doctor(bench, list(models.values()))
            print("\n".join(f"✗ {p}" for p in problems) or "everything is ready")
            return bool(problems)
        if args.command == "list":
            for m in models.values():
                print(f"{m.id:26s}{m.role:7s}{m.engine}")
            return 0
        if args.command == "restore":
            server = load_server("default")
            print("restored:", SettingsGuard(OMLX(server.base_url, server.api_key()), BACKUP).restore() or "nothing to do")
            return 0
        commands = {"run": cmd_run, "show": cmd_show, "score": cmd_score, "perf": cmd_perf}
        return commands[args.command](args, bench, models)
    except (ConfigError, httpx.HTTPError) as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
