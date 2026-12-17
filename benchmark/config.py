"""Load and validate the YAML configuration."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Server:
    kind: str
    base_url: str
    key_env: str | None = None
    keychain: str | None = None

    def api_key(self) -> str | None:
        return read_key(self.key_env, self.keychain)


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    role: str
    server: Server
    served_model: str
    engine: str = "unspecified"
    order: int = 50
    repo: str | None = None
    draft: str | None = None
    omlx_settings: dict[str, Any] = field(default_factory=dict)
    overrides: dict[str, Any] = field(default_factory=dict)
    drop: tuple[str, ...] = ()

    def describe(self) -> dict[str, Any]:
        return {k: (v.__dict__ if isinstance(v, Server) else v) for k, v in self.__dict__.items()}


@dataclass(frozen=True)
class Group:
    name: str
    prompt: str
    prompt_file: str
    toolset: str
    max_turns: int
    timeout_s: float
    trials: dict[str, int]
    only: tuple[str, ...] | None

    @property
    def online(self) -> bool:
        return self.name.startswith("online")

    def trials_for(self, model: Model) -> int:
        if self.only is not None and model.id not in self.only:
            return 0
        return self.trials.get(model.role, 0)


@dataclass(frozen=True)
class Benchmark:
    version: str
    raw: dict[str, Any]
    groups: dict[str, Group]
    rubric: dict[str, Any]

    @property
    def runs_version(self) -> str:
        """The version whose runs are scored. Stays the same when only the scoring data changes."""
        return str(self.raw.get("runs_version") or self.version)

    @property
    def config_hash(self) -> str:
        return sha256(json.dumps({k: self.raw[k] for k in ("hermes", "generation", "tool_result_tokens")}, sort_keys=True))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def read_key(env: str | None, keychain: str | None) -> str | None:
    """Environment variable first, then the macOS keychain. Never logged or stored."""
    if env and os.environ.get(env):
        return os.environ[env].strip()
    if keychain and sys.platform == "darwin":
        out = subprocess.run(["security", "find-generic-password", "-s", keychain, "-w"],
                             capture_output=True, text=True, check=False)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return None


def _yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping")
    return data


def _require(data: dict[str, Any], keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if data.get(k) in (None, "")]
    if missing:
        raise ConfigError(f"{where}: missing {', '.join(missing)}")


def load_server(data: dict[str, Any] | str | None, root: Path = ROOT) -> Server:
    if data in (None, "default"):
        data = _yaml(root / "configs" / "server.yaml")
    assert isinstance(data, dict)
    _require(data, ("kind", "base_url"), "server")
    if data["kind"] not in ("omlx", "openai"):
        raise ConfigError(f"server.kind must be omlx or openai, not {data['kind']}")
    return Server(data["kind"], data["base_url"].rstrip("/"), data.get("key_env"), data.get("keychain") or None)


def load_model(path: Path, root: Path = ROOT) -> Model:
    d = _yaml(path)
    _require(d, ("id", "name", "role", "served_model"), str(path))
    if d["role"] not in ("local", "cloud"):
        raise ConfigError(f"{path}: role must be local or cloud")
    if d["id"] != path.stem:
        raise ConfigError(f"{path}: id {d['id']} does not match the file name")
    unknown = set(d) - set(Model.__dataclass_fields__)
    if unknown:
        raise ConfigError(f"{path}: unknown keys {sorted(unknown)}")
    settings = {k: os.path.expanduser(v) if isinstance(v, str) else v for k, v in (d.get("omlx_settings") or {}).items()}
    return Model(**{**d, "server": load_server(d.get("server"), root), "omlx_settings": settings,
                    "overrides": d.get("overrides") or {}, "drop": tuple(d.get("drop") or ())})


def load_models(root: Path = ROOT) -> dict[str, Model]:
    models = [load_model(p, root) for p in sorted((root / "configs" / "models").glob("*.yaml"))]
    return {m.id: m for m in sorted(models, key=lambda m: (m.order, m.id))}


def load_benchmark(root: Path = ROOT) -> Benchmark:
    raw = _yaml(root / "configs" / "benchmark.yaml")
    _require(raw, ("version", "hermes", "generation", "groups", "retries", "pilot", "tool_result_tokens"), "benchmark.yaml")
    rubric = _yaml(root / "configs" / "rubric.yaml")
    if str(rubric.get("version")) != str(raw["version"]):
        raise ConfigError("rubric.yaml and benchmark.yaml have different versions")
    groups = {}
    for name, g in raw["groups"].items():
        _require(g, ("prompt", "toolset", "max_turns", "timeout_s", "trials"), f"group {name}")
        text = (root / "prompts" / g["prompt"]).read_text(encoding="utf-8").strip()
        groups[name] = Group(name, text, g["prompt"], g["toolset"], int(g["max_turns"]), float(g["timeout_s"]),
                             dict(g["trials"]), tuple(g["only"]) if g.get("only") else None)
    return Benchmark(str(raw["version"]), raw, groups, rubric)
