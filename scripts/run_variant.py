"""Run a configured model with a few settings changed, outside the benchmark's own results.

Every trial is attempted once: no make-up runs, so cut-off answers can be counted fairly.
Results go to results/experiments/. Run it again to resume.

  uv run python scripts/run_variant.py qwen3.5-9b-4bit f16-off --set activation_fp16_enabled=false --trials 10
"""
import argparse
import json
import logging
import sys
from dataclasses import replace

from benchmark.config import ROOT, load_benchmark, load_models
from benchmark.runner import FINISHED, GENERATION, Runner, gateway_paused, model_ready, wait_until_idle

BACKUP = ROOT / "results" / "work" / "omlx-settings-backup.json"


def pair(text: str) -> tuple[str, object]:
    name, _, value = text.partition("=")
    try:
        return name, json.loads(value)
    except json.JSONDecodeError:
        return name, value


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("tag", help="name of the variant")
    ap.add_argument("--set", type=pair, action="append", default=[], help="oMLX setting, name=value; null drops the model's own setting")
    ap.add_argument("--request", type=pair, action="append", default=[], help="request field, name=value")
    ap.add_argument("--served-model", help="another model id on the same server")
    ap.add_argument("--server-url", help="OpenAI-compatible server to use instead of oMLX; start and stop it yourself")
    ap.add_argument("--engine", help="engine name to record")
    ap.add_argument("--repo", help="where the weights come from, if not the model's own repo")
    ap.add_argument("--group", default="offline_zh")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--pause-container", metavar="NAME")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    bench, base = load_benchmark(), load_models()[args.model]
    settings = {k: v for k, v in {**base.omlx_settings, **dict(args.set)}.items() if v is not None}
    model = replace(base, id=f"{base.id}--{args.tag}", name=f"{base.name} ({args.tag})", engine=args.engine or f"{base.engine} [variant: {args.tag}]",
                    repo=args.repo or base.repo, draft=None if args.repo else base.draft,
                    served_model=args.served_model or base.served_model,
                    omlx_settings=settings, overrides={**base.overrides, **dict(args.request)})
    if args.server_url:
        model = replace(model, server=replace(base.server, kind="openai", base_url=args.server_url, key_env=None, keychain=None),
                        engine=args.engine or "unspecified", omlx_settings={})
    runner, group, key = Runner(bench, ROOT / "results" / "experiments"), bench.groups[args.group], model.server.api_key()
    with gateway_paused(args.pause_container), model_ready(model, key, BACKUP) as omlx:
        for trial in range(1, args.trials + 1):
            for _ in range(4):   # only transport errors and foreign traffic are repeated
                mine = [a for a in runner.attempts(model, group.name) if a["trial"] == trial]
                if any(a["status"] in (*FINISHED, GENERATION) for a in mine):
                    break
                if omlx:
                    wait_until_idle(omlx)
                runner.attempt(model, group, trial, len(mine) + 1, key, omlx)
    print(model.id, runner.tally(model, group.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
