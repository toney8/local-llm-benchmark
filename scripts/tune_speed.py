"""Find the fastest engine settings for one model on this Mac. Speed only; plan quality is the benchmark's job.

Two tests per setup, each request with a fresh marker so nothing comes from the prompt cache:
  short  the offline Chinese request Hermes sends (generation speed over a full answer)
  long   the same request plus about 16k tokens of saved web pages (prefill speed, as in web runs)

  PYTHONPATH=. uv run python scripts/tune_speed.py SETUPS.json OUT.json [--short 3] [--long 2]

SETUPS.json maps a setup name to {"model": served model id, "settings": oMLX model settings}.
Finished setups in OUT.json are skipped, so the script can be run again. oMLX settings are put back.
"""
from __future__ import annotations

import argparse
import glob
import json
import logging
from pathlib import Path

from benchmark.config import ROOT, load_benchmark, load_server
from benchmark.metrics import describe
from benchmark.omlx import OMLX, SettingsGuard
from benchmark.perf import one_run
from benchmark.runner import gateway_paused, wait_until_idle

log = logging.getLogger("tune")
BACKUP = ROOT / "results" / "work" / "omlx-settings-backup.json"
PAGES = "v1.0__muse-glimmer-30b-4bit__online_zh__t01__a01.json"   # local only, third-party text


class Target:
    def __init__(self, served_model: str) -> None:
        self.served_model = served_model


def long_messages(base: list[dict], chars: int) -> list[dict]:
    pages = json.loads((ROOT / "results" / "web" / PAGES).read_text(encoding="utf-8"))
    text, used = [], 0
    for p in pages:
        if used >= chars:
            break
        text.append(p["content"][: chars - used])
        used += len(text[-1])
    user = dict(base[-1])
    user["content"] = "下面是搜索到的资料，供参考：\n\n" + "\n\n---\n\n".join(text) + "\n\n" + base[-1]["content"]
    return [*base[:-1], user]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("setups", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--short", type=int, default=3, help="measured short runs (plus one warm-up)")
    ap.add_argument("--long", type=int, default=2, help="measured long runs")
    ap.add_argument("--long-chars", type=int, default=30000)
    ap.add_argument("--long-max-tokens", type=int, default=1024)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    bench, server = load_benchmark(), load_server("default")
    key = server.api_key()
    omlx = OMLX(server.base_url, key)
    base = json.loads((ROOT / "results" / "work" / "requests" / "offline_zh.json").read_text(encoding="utf-8"))
    tests = {"short": (base, bench.raw["generation"], args.short + 1),
             "long": (long_messages(base, args.long_chars), {**bench.raw["generation"], "max_tokens": args.long_max_tokens}, args.long)}
    data = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else {}
    setups = json.loads(args.setups.read_text(encoding="utf-8"))
    with gateway_paused("hermes"):
        for name, spec in setups.items():
            if name in data:
                continue
            guard = SettingsGuard(omlx, BACKUP)
            wait_until_idle(omlx)
            omlx.unload_all()
            entry: dict = {"model": spec["model"], "settings": spec["settings"], "omlx_version": omlx.status().get("version")}
            try:
                guard.apply(spec["model"], spec["settings"])
                entry["load_s"] = omlx.load(spec["model"])
                info = omlx.models().get(spec["model"], {})
                entry["engine"] = info.get("external_engine") or "native"
                for test, (messages, generation, n) in tests.items():
                    rows = []
                    for i in range(n):
                        wait_until_idle(omlx)
                        before = omlx.total_requests()
                        row = one_run(server.base_url, key, Target(spec["model"]), messages, generation)
                        row["foreign_requests"] = omlx.total_requests() - before - 1
                        row["warm_up"] = test == "short" and i == 0
                        row["prefill_tokens_per_s"] = row["prompt_tokens"] / row["ttft_s"] if row["ttft_s"] else None
                        row["answer"] = (row["answer"] or "")[:400]
                        rows.append(row)
                        log.info("%s %s %d: ttft %.1f s, %d prompt tok, %.1f tok/s, %d out, %s", name, test, i, row["ttft_s"] or 0,
                                 row["prompt_tokens"] or 0, row["output_tokens_per_s"] or 0, row["output_tokens"] or 0, row["finish_reason"])
                    kept = [r for r in rows if not r["warm_up"] and r["foreign_requests"] <= 0]
                    entry[test] = {"runs": rows, "stats": {k: describe(r[k] for r in kept) for k in (
                        "ttft_s", "total_s", "prompt_tokens", "output_tokens", "output_tokens_per_s",
                        "thinking_tokens_per_s", "answer_tokens_per_s", "prefill_tokens_per_s")}}
            except Exception as exc:   # a setup that cannot load or answer is a result too
                entry["error"] = f"{type(exc).__name__}: {exc}"[:500]
                log.warning("%s failed: %s", name, entry["error"])
            finally:
                omlx.unload_all()
                guard.restore()
            data[name] = entry
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
