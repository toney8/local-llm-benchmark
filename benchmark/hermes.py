"""Run one prompt through a throw-away Hermes Agent container."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)
LABEL = "local-llm-benchmark"


@dataclass
class HermesResult:
    exit_code: int | None
    timed_out: bool
    duration_s: float
    final_text: str
    events: list[dict[str, Any]] = field(default_factory=list)
    stderr_tail: str = ""


def build_config(port: int, context_length: int, base: dict[str, Any]) -> dict[str, Any]:
    """The versioned base config plus the per-run proxy address."""
    config = json.loads(json.dumps(base))
    config["model"] = {
        "default": "bench-model", "provider": "custom", "api_mode": "chat_completions",
        "base_url": f"http://host.docker.internal:{port}/v1",
        "key_env": "BENCH_PROXY_TOKEN", "context_length": context_length,
    }
    return config


def parse_events(stdout: str) -> tuple[list[dict[str, Any]], str]:
    """Parse stream-json output; returns (non-text events, final answer)."""
    events, text, final = [], [], None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "text":
            text.append(event.get("text") or event.get("delta") or "")
            continue
        events.append(event)
        if event.get("type") == "result":
            final = event.get("result") or event.get("text")
    return events, final if isinstance(final, str) and final.strip() else "".join(text)


def run_hermes(*, image: str, prompt: str, port: int, token: str, toolset: str, max_turns: int,
               timeout_s: float, base_config: dict[str, Any], context_length: int,
               extra_docker_args: tuple[str, ...] = ()) -> HermesResult:
    """Start a fresh container with its own empty data volume, ask once, then remove both.

    The data directory is the image's anonymous volume, not a host folder: on macOS a mounted
    folder shows the gateway socket as mode 0777 and Hermes rightly refuses to use it.
    """
    work = Path(tempfile.mkdtemp(prefix="llm-bench-"))
    name = f"llm-bench-{uuid.uuid4().hex[:10]}"
    io = work / "io"
    io.mkdir()
    config = work / "config.yaml"
    config.write_text(
        yaml.safe_dump(build_config(port, context_length, base_config), sort_keys=False))
    (io / "prompt.txt").write_text(prompt, encoding="utf-8")
    command = [
        "docker", "create", "--rm", "--name", name, "--label", LABEL, "--memory", "3g",
        "--security-opt", "no-new-privileges:true", "--add-host", "host.docker.internal:host-gateway",
        "-v", f"{io}:/bench:ro", "-e", "BENCH_PROXY_TOKEN", *extra_docker_args,
        image, "chat", "--query-file", "/bench/prompt.txt", "--format", "stream-json",
        "-t", toolset, "--max-turns", str(max_turns), "--ignore-rules", "--source", "tool",
    ]
    start, timed_out, code = time.monotonic(), False, None
    out = err = ""
    env = {**os.environ, "BENCH_PROXY_TOKEN": token}
    try:
        subprocess.run(command, env=env, capture_output=True, text=True, check=True)
        subprocess.run(["docker", "cp", str(config), f"{name}:/opt/data/config.yaml"], capture_output=True, check=True)
    except subprocess.CalledProcessError as exc:
        subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, check=False)
        shutil.rmtree(work, ignore_errors=True)
        return HermesResult(exc.returncode, False, time.monotonic() - start, "", [], str(exc.stderr)[-4000:])
    proc = subprocess.Popen(["docker", "start", "--attach", name], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    try:
        out, err = proc.communicate(timeout=timeout_s)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, check=False)
        out, err = proc.communicate()
    except BaseException:
        subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, check=False)
        proc.kill()
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    events, final = parse_events(out)
    return HermesResult(code, timed_out, time.monotonic() - start, final, events, err[-4000:])
