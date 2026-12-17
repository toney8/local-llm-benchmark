"""Speed comparison, kept apart from plan quality: one model, two engine setups, two prompt languages.

The request is the one Hermes sends (captured once), replayed straight to oMLX. A random marker at
the start of the system prompt keeps every run out of the prompt cache.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from .config import ROOT, Benchmark, Model
from .metrics import describe
from .omlx import OMLX, SettingsGuard
from .proxy import CallRecord, StreamParser
from .runner import summarize_call, wait_until_idle

log = logging.getLogger(__name__)
# Splash always loads its DFlash2 draft, whatever dflash_enabled says, so it has no "no draft" setup.
SETUPS = {
    "native_f16": {"external_engine": None, "dflash_enabled": False, "activation_fp16_enabled": True},
    "splash_dflash2": {"external_engine": "splash", "dflash_enabled": True},
}


def captured_messages(bench: Benchmark, model: Model, group: str, results: Path) -> list[dict[str, str]]:
    """The exact messages of a formal run, taken from the local request archive."""
    path = results / "work" / "requests" / f"{group}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def one_run(base_url: str, key: str | None, model: Model, messages: list[dict[str, str]],
            generation: dict[str, Any]) -> dict[str, Any]:
    marked = [dict(m) for m in messages]
    marked[0]["content"] = f"[run {uuid.uuid4().hex}]\n{marked[0]['content']}"
    body = {"model": model.served_model, "messages": marked, "stream": True,
            "stream_options": {"include_usage": True}, "reasoning_effort": "medium", **generation}
    record = CallRecord(index=0, started_at=time.time(), request={})
    start = time.monotonic()
    parser = StreamParser(record)
    with httpx.stream("POST", f"{base_url}/chat/completions", json=body, timeout=1200,
                      headers={"Authorization": f"Bearer {key}"} if key else {}) as response:
        record.status = response.status_code
        response.raise_for_status()
        for line in response.iter_lines():
            parser.feed_line(line)
    record.total_s = time.monotonic() - start
    call = summarize_call(record)
    thinking, output = call["reasoning_tokens"], call["output_tokens"]
    ttft, first_text, total = call["ttft_s"], call["first_content_s"], call["total_s"]
    split = bool(thinking and output and first_text and first_text > ttft and total > first_text)
    return {**{k: call[k] for k in ("started_at", "finish_reason", "ttft_s", "first_content_s", "total_s", "prompt_tokens",
                                    "cached_tokens", "output_tokens", "reasoning_tokens", "output_tokens_per_s")},
            "thinking_tokens_per_s": thinking / (first_text - ttft) if split else None,
            "answer_tokens_per_s": (output - thinking) / (total - first_text) if split else None,
            "answer": record.content}


def run_perf(bench: Benchmark, model: Model, key: str | None, backup: Path, runs: int = 5,
             results: Path = ROOT / "results") -> Path:
    out = results / "performance" / f"v{bench.runs_version}" / f"{model.id}.json"
    data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"model": model.describe(), "combos": {}}
    omlx = OMLX(model.server.base_url, key)
    for setup, settings in SETUPS.items():
        todo = [g for g in ("offline_zh", "offline_en") if f"{setup}/{g}" not in data["combos"]]
        if not todo:
            continue
        guard = SettingsGuard(omlx, backup)
        wait_until_idle(omlx)
        omlx.unload_all()
        try:
            guard.apply(model.served_model, settings)
            omlx.load(model.served_model)
            engine = omlx.models()[model.served_model].get("external_engine") or "native"
            for group in todo:
                messages = captured_messages(bench, model, group, results)
                measured = []
                for i in range(runs + 1):
                    wait_until_idle(omlx)
                    before = omlx.total_requests()
                    row = one_run(model.server.base_url, key, model, messages, bench.raw["generation"])
                    row["foreign_requests"] = omlx.total_requests() - before - 1
                    row["warm_up"] = i == 0
                    measured.append(row)
                    log.info("%s/%s run %d: %.1f s, %.1f tok/s", setup, group, i, row["total_s"], row["output_tokens_per_s"] or 0)
                kept = [r for r in measured if not r["warm_up"] and r["foreign_requests"] <= 0]
                keys = ("ttft_s", "total_s", "output_tokens", "output_tokens_per_s", "thinking_tokens_per_s", "answer_tokens_per_s")
                data["combos"][f"{setup}/{group}"] = {
                    "engine": engine, "settings": settings, "omlx_version": omlx.status().get("version"),
                    "runs": measured, "stats": {k: describe(r[k] for r in kept) for k in keys}}
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        finally:
            omlx.unload_all()
            guard.restore()
    return out
