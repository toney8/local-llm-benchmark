"""Trials: run, classify, save, resume. Results are append-only; nothing is ever overwritten."""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import platform
import shutil
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from .config import ROOT, Benchmark, Group, Model, sha256
from .hermes import HermesResult, run_hermes
from .omlx import OMLX, SettingsGuard
from .proxy import CallRecord, ProxySettings, RecordingProxy

log = logging.getLogger(__name__)
SUCCESS, NO_ANSWER = "success", "no_answer"           # both count as a finished trial
GENERATION, TRANSPORT = "generation_failure", "transport_failure"
INTERFERENCE, QUOTA = "interference", "quota"
FINISHED = (SUCCESS, NO_ANSWER)
BROKEN_OFF = "the server broke off the reply (no finish reason)"


class QuotaExhausted(RuntimeError):
    pass


@dataclass(frozen=True)
class Outcome:
    status: str
    reason: str


def classify(result: HermesResult, calls: list[CallRecord], online: bool) -> Outcome:
    """Separate "the pipe broke" from "the model did not answer"."""
    last = calls[-1] if calls else None
    if any(c.status == 429 for c in calls) and not (last and last.status == 200 and result.final_text.strip()):
        return Outcome(QUOTA, "HTTP 429 from the model server")
    if last is None:
        return Outcome(TRANSPORT, f"the agent made no model call (exit {result.exit_code})")
    if last.status is None or last.status >= 400 or (last.error and not result.timed_out):
        return Outcome(TRANSPORT, f"HTTP {last.status}: {(last.error or '')[:300]}")
    if result.timed_out:
        return Outcome(NO_ANSWER if online else GENERATION, "time limit reached")
    if last.finish_reason is None:
        return Outcome(TRANSPORT, BROKEN_OFF + (f": {last.stray[:300]}" if last.stray else ""))
    if any(c.finish_reason == "length" for c in calls):
        # Hermes asks the model to continue after a cut-off; the answer still went over the limit
        return Outcome(GENERATION, "answer cut off at max_tokens")
    if not result.final_text.strip() or not last.content.strip():
        return Outcome(NO_ANSWER if online else GENERATION, "no answer text")
    if last.finish_reason == "tool_calls":
        return Outcome(NO_ANSWER if online else GENERATION, "stopped at the turn limit while still calling tools")
    return Outcome(SUCCESS, "answered")


def settled(record: dict[str, Any]) -> dict[str, Any]:
    """A reply without a finish reason was cut by the connection: a transport failure, whatever it says.

    Raw files are never edited, so records saved before this rule are corrected when they are read.
    """
    last = (record.get("calls") or [{}])[-1]
    if record["status"] == SUCCESS and last.get("http_status") == 200 and last.get("finish_reason") is None:
        return {**record, "status": TRANSPORT, "reason": BROKEN_OFF}
    return record


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat(timespec="milliseconds")


def summarize_call(call: CallRecord) -> dict[str, Any]:
    usage = call.usage or {}
    prompt = usage.get("prompt_tokens")
    output = usage.get("completion_tokens")
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    hidden = (usage.get("total_tokens") or 0) - (prompt or 0) - (output or 0)
    if reasoning is None and prompt and output and hidden > 0:
        # Gemini bills hidden thinking only in the total; it happens before the first token
        reasoning, output = hidden, output + hidden
    else:
        hidden = 0
    generating = None if hidden or call.total_s is None or call.ttft_s is None else call.total_s - call.ttft_s
    return {
        "index": call.index, "started_at": _iso(call.started_at), "http_status": call.status, "error": call.error,
        "finish_reason": call.finish_reason, "ttft_s": call.ttft_s, "first_content_s": call.first_content_s,
        "total_s": call.total_s, "prompt_tokens": prompt, "output_tokens": output,
        "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
        "reasoning_tokens": reasoning,
        "output_tokens_per_s": output / generating if output and generating else None,
        "tool_results_truncated": call.tool_results_truncated,
        "tool_calls": [{"name": t["name"], "arguments": t["arguments"]} for t in call.tool_calls],
        "reasoning": call.reasoning, "content": call.content, "server_usage": usage,
    }


class Runner:
    def __init__(self, bench: Benchmark, results: Path = ROOT / "results",
                 hermes: Callable[..., HermesResult] = run_hermes) -> None:
        self.bench, self.results, self.hermes = bench, results, hermes

    # ---- files -------------------------------------------------------------------------------
    def folder(self, model: Model, group: str) -> Path:
        return self.results / "raw" / f"v{self.bench.runs_version}" / model.id / group

    def attempts(self, model: Model, group: str) -> list[dict[str, Any]]:
        files = sorted(self.folder(model, group).glob("t*.a*.json"))
        return [settled(json.loads(p.read_text(encoding="utf-8"))) for p in files]

    def _save(self, model: Model, record: dict[str, Any], web: list[dict[str, Any]]) -> Path:
        folder = self.folder(model, record["group"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"t{record['trial']:02d}.a{record['attempt']:02d}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        os.link(tmp, path)   # fails if the result already exists
        tmp.unlink()
        if web:              # fetched pages are third-party content: kept locally, not in git
            local = self.results / "web" / f"{record['run_id']}.json"
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_text(json.dumps(web, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    # ---- one attempt -------------------------------------------------------------------------
    def attempt(self, model: Model, group: Group, trial: int, attempt: int, key: str | None,
                omlx: OMLX | None, quick: bool = False) -> dict[str, Any]:
        raw = self.bench.raw
        overrides = {**raw["generation"], **model.overrides}
        settings = ProxySettings(
            upstream=model.server.base_url, model=model.served_model, api_key=key, overrides=overrides,
            drop=model.drop, tool_result_tokens=raw["tool_result_tokens"], request_timeout_s=group.timeout_s,
            context_length=raw["hermes"]["context_length"])
        before = omlx.total_requests() if omlx else None
        started = time.time()
        with RecordingProxy(settings) as proxy:
            result = self.hermes(
                image=raw["hermes"]["image"], prompt=group.prompt, port=proxy.port, token=proxy.token,
                toolset=group.toolset, max_turns=group.max_turns, timeout_s=group.timeout_s + 60,
                base_config=raw["hermes"]["config"], context_length=raw["hermes"]["context_length"])
            calls = list(proxy.calls)
        outcome = classify(result, calls, group.online)
        server: dict[str, Any] = {"kind": model.server.kind, "base_url": model.server.base_url}
        if omlx:
            status = omlx.status()
            foreign = int(status["total_requests"]) - (before or 0) - sum(c.status == 200 for c in calls)
            server |= {"version": status.get("version"), "foreign_requests": max(0, foreign),
                       "loaded_models": status["loaded_models"]}
            loaded = omlx.models().get(model.served_model, {})
            server["engine"] = loaded.get("external_engine") or "native"
            server["model_memory_bytes"] = loaded.get("actual_size")
            if foreign > 0 and outcome.status != TRANSPORT:
                outcome = Outcome(INTERFERENCE, f"{foreign} other request(s) reached oMLX during the run")
        first = calls[0].request if calls else {}
        web = [{"tool_call_id": m.get("tool_call_id"), "content": m["content"]}
               for m in (calls[-1].request.get("messages", []) if calls else []) if m.get("role") == "tool"]
        record = {
            "schema": 1, "run_id": f"v{self.bench.runs_version}__{model.id}__{group.name}__t{trial:02d}__a{attempt:02d}",
            "benchmark_version": self.bench.runs_version, "config_hash": self.bench.config_hash,
            "model": model.describe(), "group": group.name, "trial": trial, "attempt": attempt, "preview": quick,
            "status": outcome.status, "reason": outcome.reason,
            "prompt_file": group.prompt_file, "prompt_sha256": sha256(group.prompt),
            "system_prompt_sha256": sha256(str((first.get("messages") or [{}])[0].get("content"))),
            "tools_offered": sorted(t["function"]["name"] for t in first.get("tools") or []),
            "generation": {k: v for k, v in first.items() if k not in ("messages", "tools")},
            "hermes": {"image": raw["hermes"]["image"], "exit_code": result.exit_code, "timed_out": result.timed_out,
                       "stderr_tail": result.stderr_tail[-1500:] if outcome.status != SUCCESS else ""},
            "server": server, "machine": {"platform": platform.platform(), "processor": platform.processor()},
            "started_at": _iso(started), "finished_at": _iso(time.time()),
            "agent_duration_s": result.duration_s, "model_duration_s": sum(c.total_s or 0 for c in calls),
            "answer": result.final_text, "calls": [summarize_call(c) for c in calls],
            "tool_result_sha256": [sha256(w["content"]) for w in web],
        }
        archive = self.results / "work" / "requests" / f"{group.name}.json"
        if first.get("messages") and not archive.exists():   # local only: contains Hermes' system prompt
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_text(json.dumps(first["messages"], ensure_ascii=False), encoding="utf-8")
        self._save(model, record, web)
        log.info("%s: %s (%s) model %.0f s, %d calls", record["run_id"], outcome.status, outcome.reason,
                 record["model_duration_s"], len(calls))
        return record

    # ---- a group of trials --------------------------------------------------------------------
    def run_group(self, model: Model, group: Group, target: int, key: str | None, omlx: OMLX | None,
                  quick: bool = False) -> dict[str, int]:
        """Run until `target` trials are finished or a retry budget is spent. Safe to re-run."""
        limits = self.bench.raw["retries"]
        for trial in range(1, target + 1):
            while True:
                history = self.attempts(model, group.name)
                mine = [a for a in history if a["trial"] == trial]
                if any(a["status"] in FINISHED for a in mine):
                    break
                if sum(a["status"] == TRANSPORT for a in mine) > limits["transport_per_trial"]:
                    log.warning("%s %s trial %d: transport retries used up", model.id, group.name, trial)
                    break
                if any(a["status"] == GENERATION for a in mine) and \
                        makeup_runs(history) >= limits["extra_generation_per_group"]:
                    log.warning("%s %s trial %d failed; no make-up runs left", model.id, group.name, trial)
                    break
                if sum(a["status"] == INTERFERENCE for a in history) > limits["interference_per_group"]:
                    log.warning("%s %s: too much other traffic on the server", model.id, group.name)
                    return self.tally(model, group.name)
                if omlx:
                    wait_until_idle(omlx)
                number = max((a["attempt"] for a in mine), default=0) + 1
                record = self.attempt(model, group, trial, number, key, omlx, quick)
                if record["status"] == QUOTA:
                    raise QuotaExhausted(f"{model.id}: {record['reason']}")
                if record["status"] == TRANSPORT:
                    time.sleep(min(60, 10 * number))
        return self.tally(model, group.name)

    def tally(self, model: Model, group: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self.attempts(model, group):
            counts[a["status"]] = counts.get(a["status"], 0) + 1
        return counts


def makeup_runs(history: list[dict[str, Any]]) -> int:
    """Attempts already spent on repeating a failed generation."""
    last = {}
    for a in history:
        last[a["trial"]] = max(last.get(a["trial"], 0), a["attempt"])
    return sum(a["status"] == GENERATION and a["attempt"] < last[a["trial"]] for a in history)


def wait_until_idle(omlx: OMLX, poll_s: float = 10, limit_s: float = 3600) -> None:
    waited = 0.0
    while omlx.status().get("active_requests", 0) > 0 and waited < limit_s:
        if waited == 0:
            log.info("oMLX is busy with other work; waiting")
        time.sleep(poll_s)
        waited += poll_s


@contextmanager
def model_ready(model: Model, key: str | None, backup: Path) -> Iterator[OMLX | None]:
    """Only this model in memory, with its settings applied; both undone afterwards."""
    if model.server.kind != "omlx":
        yield None
        return
    omlx = OMLX(model.server.base_url, key)
    if model.served_model not in omlx.models():
        wait_until_idle(omlx)
        omlx.rescan()
    if model.served_model not in omlx.models():
        raise RuntimeError(f"oMLX does not list {model.served_model}; download it first")
    wait_until_idle(omlx)
    omlx.unload_all()
    guard = SettingsGuard(omlx, backup)
    try:
        guard.apply(model.served_model, model.omlx_settings)
        log.info("loading %s", model.served_model)
        log.info("loaded in %.0f s", omlx.load(model.served_model))
        yield omlx
    finally:
        try:
            omlx.unload_all()
        finally:
            guard.restore()


@contextmanager
def gateway_paused(name: str | None) -> Iterator[None]:
    """Stop the user's own agent container for the duration; start it again whatever happens."""
    running = bool(name) and subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", name or ""], capture_output=True, text=True).stdout.strip() == "true"
    if running:
        log.info("stopping container %s for the run", name)
        subprocess.run(["docker", "stop", name or ""], capture_output=True, check=True)
    try:
        yield
    finally:
        if running:
            subprocess.run(["docker", "start", name or ""], capture_output=True, check=True)
            log.info("started container %s again", name)


def free_gb(path: Path = ROOT) -> float:
    return shutil.disk_usage(path).free / 1e9
