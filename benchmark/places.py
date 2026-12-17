"""Gazetteer: turn free text (Chinese or English) into known place ids."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

DATASETS = Path(__file__).resolve().parent.parent / "datasets"
HOME = "los_angeles"


@dataclass(frozen=True)
class Gazetteer:
    pattern: re.Pattern[str]
    alias_to_id: dict[str, str]
    coords: dict[str, tuple[float, float]]
    required: tuple[str, ...]

    def find(self, text: str) -> list[str]:
        """Place ids in order of appearance; adjacent repeats collapse."""
        out: list[str] = []
        for match in self.pattern.finditer(text):
            pid = self.alias_to_id[_norm(match.group(0))]
            if not out or out[-1] != pid:
                out.append(pid)
        return out


def _norm(alias: str) -> str:
    return re.sub(r"[\s\-–]+", " ", alias).strip().lower()


def build(places: dict, coords: dict) -> Gazetteer:
    alias_to_id: dict[str, str] = {}
    for pid, spec in places.items():
        for alias in spec["aliases"]:
            alias_to_id[_norm(str(alias))] = pid
    parts = []
    for alias in sorted(alias_to_id, key=len, reverse=True):
        body = re.escape(alias).replace(r"\ ", r"[\s\-–]+")
        if re.match(r"[a-z0-9]", alias):
            body = rf"(?<![A-Za-z]){body}(?![A-Za-z])"
        parts.append(body)
    return Gazetteer(
        pattern=re.compile("|".join(parts), re.IGNORECASE), alias_to_id=alias_to_id,
        coords={k: (v["lat"], v["lon"]) for k, v in coords.items()},
        required=tuple(k for k, v in places.items() if v.get("required")))


@lru_cache(maxsize=1)
def load() -> Gazetteer:
    return build(yaml.safe_load((DATASETS / "places.yaml").read_text(encoding="utf-8")),
                 json.loads((DATASETS / "places.json").read_text(encoding="utf-8")))
