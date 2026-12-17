"""Recording proxy between the agent harness and the model server.

It pins sampling and token limits, injects the API key (so the container never sees it),
and records every request, streamed reply, timing and usage block. Because it works at the
OpenAI-compatible HTTP level it needs no server logs and works with any backend.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx

TRUNCATED = "\n\n[tool result truncated by benchmark: token limit reached]"
_CJK = re.compile(r"[\u2e80-\u9fff\uac00-\ud7ff\uf900-\ufaff\uff00-\uffef]")


def estimate_tokens(text: str) -> int:
    """Tokenizer-free estimate: one token per CJK character, one per four others."""
    cjk = len(_CJK.findall(text))
    return cjk + (len(text) - cjk + 3) // 4


def truncate_to_tokens(text: str, limit: int) -> tuple[str, bool]:
    if estimate_tokens(text) <= limit:
        return text, False
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if estimate_tokens(text[:mid]) <= limit:
            low = mid
        else:
            high = mid - 1
    return text[:low] + TRUNCATED, True


@dataclass
class ProxySettings:
    upstream: str                      # base URL ending in /v1 (or Gemini's /openai)
    model: str                         # model id the upstream expects
    api_key: str | None = None
    overrides: dict[str, Any] = field(default_factory=dict)   # forced request fields
    drop: tuple[str, ...] = ()         # request fields the upstream rejects
    tool_result_tokens: int = 4096
    request_timeout_s: float = 1200
    context_length: int = 131072


@dataclass
class CallRecord:
    index: int
    started_at: float
    request: dict[str, Any]
    status: int | None = None
    error: str | None = None
    ttft_s: float | None = None
    first_content_s: float | None = None
    total_s: float | None = None
    reasoning: str = ""
    content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None
    tool_results_truncated: int = 0
    stray: str = ""   # lines of the stream that are not chunks, e.g. an error sent halfway

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


class StreamParser:
    """Accumulates one chat completion from SSE chunks."""

    def __init__(self, record: CallRecord, clock=time.monotonic) -> None:
        self.record, self.clock, self.t0 = record, clock, clock()

    def feed_line(self, line: str) -> None:
        if not line.startswith("data:"):
            if line.strip() and not line.startswith((":", "event:", "id:", "retry:")):
                self.record.stray = (self.record.stray + line.strip() + " ")[:2000]
            return
        data = line[5:].strip()
        if not data or data == "[DONE]":
            return
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError:
            return
        if chunk.get("error"):
            self.record.error = json.dumps(chunk["error"], ensure_ascii=False)[:2000]
        if chunk.get("usage"):
            self.record.usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            self._delta(choice.get("delta") or {})
            if choice.get("finish_reason"):
                self.record.finish_reason = choice["finish_reason"]

    def _delta(self, delta: dict[str, Any]) -> None:
        reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
        content = delta.get("content") or ""
        calls = delta.get("tool_calls") or []
        now = self.clock() - self.t0
        if (reasoning or content or calls) and self.record.ttft_s is None:
            self.record.ttft_s = now
        if content and self.record.first_content_s is None:
            self.record.first_content_s = now
        if isinstance(reasoning, str):
            self.record.reasoning += reasoning
        if isinstance(content, str):
            self.record.content += content
        for call in calls:
            self._tool_call(call)

    def _tool_call(self, call: dict[str, Any]) -> None:
        slots, fn = self.record.tool_calls, call.get("function") or {}
        i = call.get("index")
        if i is None:   # Gemini numbers nothing: parallel calls differ only by id
            known = [n for n, slot in enumerate(slots) if call.get("id") and slot["id"] == call["id"]]
            i = known[0] if known else len(slots) if call.get("id") and fn.get("name") else max(0, len(slots) - 1)
        while len(slots) <= i:
            slots.append({"id": None, "name": "", "arguments": ""})
        if call.get("extra_content"):
            slots[i]["extra_content"] = call["extra_content"]
        slots[i]["id"] = call.get("id") or slots[i]["id"]
        slots[i]["name"] += fn.get("name") or ""
        slots[i]["arguments"] += fn.get("arguments") or ""


class RecordingProxy:
    """`with RecordingProxy(settings) as p:` serves p.port until the block ends."""

    def __init__(self, settings: ProxySettings, host: str = "127.0.0.1", port: int = 0) -> None:
        self.settings = settings
        self.token = secrets.token_urlsafe(24)
        self.calls: list[CallRecord] = []
        self.extras: dict[str, Any] = {}   # tool call id -> provider data the next request must carry
        self._lock = threading.Lock()
        self.client = httpx.Client(timeout=httpx.Timeout(settings.request_timeout_s, connect=15))
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def _json(self, status: int, body: Any) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _authorized(self) -> bool:
                if secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {proxy.token}"):
                    return True
                self._json(401, {"error": {"message": "bad proxy token"}})
                return False

            def do_GET(self) -> None:
                if not self._authorized():
                    return
                if self.path.split("?")[0].rstrip("/").endswith("/models"):
                    self._json(200, {"object": "list", "data": [{
                        "id": proxy.settings.model, "object": "model",
                        "context_length": proxy.settings.context_length}]})
                else:
                    self._json(404, {"error": {"message": "not found"}})

            def do_POST(self) -> None:
                if not self._authorized():
                    return
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if not self.path.split("?")[0].endswith("/chat/completions"):
                    self._json(404, {"error": {"message": "only chat completions are proxied"}})
                    return
                proxy.forward(json.loads(body), self)

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]

    def __enter__(self) -> "RecordingProxy":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.client.close()

    def prepare(self, request: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """Pin the model, sampling and limits; cap tool results. Returns (request, truncated)."""
        req = json.loads(json.dumps(request))
        req.update(self.settings.overrides)
        req["model"] = self.settings.model
        req["stream"] = True
        req["stream_options"] = {"include_usage": True}
        for name in self.settings.drop:
            req.pop(name, None)
        truncated = 0
        for message in req.get("messages", []):
            # Gemini rejects a tool call without its thought signature. Hermes sends signatures back
            # only to servers it recognises as Gemini, and it sees this proxy instead.
            for call in message.get("tool_calls") or []:
                if call.get("id") in self.extras:
                    call.setdefault("extra_content", self.extras[call["id"]])
            if message.get("role") == "tool" and isinstance(message.get("content"), str):
                message["content"], cut = truncate_to_tokens(
                    message["content"], self.settings.tool_result_tokens)
                truncated += cut
        return req, truncated

    def forward(self, request: dict[str, Any], handler: BaseHTTPRequestHandler) -> None:
        req, truncated = self.prepare(request)
        wants_stream = bool(request.get("stream"))
        with self._lock:
            record = CallRecord(index=len(self.calls), started_at=time.time(), request=req,
                                tool_results_truncated=truncated)
            self.calls.append(record)
        parser = StreamParser(record)
        headers = {"Content-Type": "application/json"}
        if self.settings.api_key:
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        started = False
        try:
            with self.client.stream("POST", self.settings.upstream.rstrip("/") + "/chat/completions",
                                    json=req, headers=headers) as upstream:
                record.status = upstream.status_code
                if upstream.status_code != 200:
                    text = upstream.read().decode(errors="replace")
                    record.error = text[:4000]
                    self._plain(handler, upstream.status_code, text)
                    return
                if wants_stream:
                    handler.send_response(200)
                    handler.send_header("Content-Type", "text/event-stream")
                    handler.send_header("Connection", "close")
                    handler.end_headers()
                    started = True
                for line in upstream.iter_lines():
                    parser.feed_line(line)
                    if wants_stream:
                        handler.wfile.write((line + "\n").encode())
                        handler.wfile.flush()
            if not wants_stream:
                self._plain(handler, 200, json.dumps(self._completion(record)))
        except (httpx.HTTPError, OSError) as exc:
            record.error = record.error or f"{type(exc).__name__}: {exc}"
            if not started:
                try:
                    self._plain(handler, 502, json.dumps({"error": {"message": record.error}}))
                except OSError:
                    pass
        finally:
            self.extras.update({c["id"]: c["extra_content"] for c in record.tool_calls
                                if c["id"] and c.get("extra_content")})
            record.total_s = time.monotonic() - parser.t0
            handler.close_connection = True

    @staticmethod
    def _plain(handler: BaseHTTPRequestHandler, status: int, text: str) -> None:
        raw = text.encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)

    def _completion(self, record: CallRecord) -> dict[str, Any]:
        message: dict[str, Any] = {"role": "assistant", "content": record.content}
        if record.tool_calls:
            message["tool_calls"] = [
                {"id": c["id"], "type": "function",
                 "function": {"name": c["name"], "arguments": c["arguments"]}} for c in record.tool_calls]
        return {"id": f"bench-{record.index}", "object": "chat.completion", "model": self.settings.model,
                "choices": [{"index": 0, "message": message, "finish_reason": record.finish_reason}],
                "usage": record.usage}
