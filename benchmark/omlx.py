"""The few oMLX calls the benchmark needs: load, unload, status, per-model settings."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger(__name__)


class OMLX:
    def __init__(self, base_url: str, api_key: str | None) -> None:
        self.root = base_url.removesuffix("/v1")
        self.api_key = api_key
        self.http = httpx.Client(base_url=self.root, timeout=httpx.Timeout(900, connect=10),
                                 headers={"Authorization": f"Bearer {api_key}"} if api_key else {})
        self._admin = False

    def _login(self) -> None:
        if not self._admin:
            self.http.post("/admin/api/login", json={"api_key": self.api_key}).raise_for_status()
            self._admin = True

    def status(self) -> dict[str, Any]:
        return self.http.get("/api/status").raise_for_status().json()

    def models(self) -> dict[str, dict[str, Any]]:
        return {m["id"]: m for m in self.http.get("/v1/models/status").raise_for_status().json()["models"]}

    def total_requests(self) -> int:
        return int(self.status()["total_requests"])

    def rescan(self) -> None:
        self._login()
        self.http.post("/admin/api/reload").raise_for_status()

    def unload_all(self) -> None:
        for mid in self.status()["loaded_models"]:
            r = self.http.post(f"/v1/models/{mid}/unload")
            log.info("unload %s: HTTP %s", mid, r.status_code)
        for _ in range(60):
            if not self.status()["loaded_models"]:
                return
            time.sleep(1)

    def load(self, model_id: str) -> float:
        start = time.monotonic()
        r = self.http.post(f"/v1/models/{model_id}/load")
        if r.status_code != 200:
            raise RuntimeError(f"oMLX could not load {model_id}: HTTP {r.status_code} {r.text[:400]}")
        return time.monotonic() - start

    def put_settings(self, model_id: str, settings: dict[str, Any]) -> None:
        self._login()
        r = self.http.put(f"/admin/api/models/{model_id}/settings", json=settings)
        if r.status_code != 200:
            raise RuntimeError(f"oMLX rejected settings for {model_id}: HTTP {r.status_code} {r.text[:400]}")


class SettingsGuard:
    """Remembers the settings it is about to change and puts them back.

    The backup goes to disk first, so `./bench restore` works even after a crash.
    """

    def __init__(self, omlx: OMLX, backup: Path, settings_file: Path = Path.home() / ".omlx" / "model_settings.json") -> None:
        self.omlx, self.backup, self.settings_file = omlx, backup, settings_file

    def apply(self, model_id: str, settings: dict[str, Any]) -> None:
        if not settings:
            return
        current = json.loads(self.settings_file.read_text())["models"].get(model_id, {})
        saved = json.loads(self.backup.read_text()) if self.backup.exists() else {}
        original = saved.setdefault(model_id, {})
        for key in settings:
            original.setdefault(key, current.get(key))
        self.backup.parent.mkdir(parents=True, exist_ok=True)
        self.backup.write_text(json.dumps(saved, indent=1))
        self.omlx.put_settings(model_id, settings)

    def restore(self) -> list[str]:
        if not self.backup.exists():
            return []
        saved, done = json.loads(self.backup.read_text()), []
        for model_id, original in list(saved.items()):
            # oMLX reads null as "back to the default"
            self.omlx.put_settings(model_id, original)
            done.append(model_id)
            del saved[model_id]
            self.backup.write_text(json.dumps(saved, indent=1))
        self.backup.unlink()
        return done
