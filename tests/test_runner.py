import hashlib
import json
from pathlib import Path

import pytest

from benchmark.config import Model, Server, load_benchmark, load_models
from benchmark.hermes import HermesResult, parse_events
from benchmark.pilot import decide
from benchmark.proxy import CallRecord, ProxySettings, RecordingProxy, StreamParser, estimate_tokens, truncate_to_tokens
from benchmark.runner import Runner, classify, summarize_call

BENCH = load_benchmark()
MODEL = Model("fake", "Fake", "local", Server("openai", "http://127.0.0.1:1/v1"), "fake")


def call(**kw):
    return CallRecord(**{"index": 0, "started_at": 0.0, "request": {}, "status": 200, "content": "x", "finish_reason": "stop", **kw})


def result(text="x", timed_out=False):
    return HermesResult(0, timed_out, 1.0, text)


@pytest.mark.parametrize("res,calls,online,status", [
    (result(), [call()], False, "success"), (result(""), [], False, "transport_failure"),
    (result(""), [call(status=502, error="boom", content="")], False, "transport_failure"),
    (result(""), [call(status=429, error="quota", content="")], False, "quota"),
    (result("cut"), [call(finish_reason="length")], False, "generation_failure"),
    (result("half a table"), [call(finish_reason=None)], True, "transport_failure"),
    (result("joined"), [call(finish_reason="length"), call()], False, "generation_failure"),
    (result("", True), [call(content="")], False, "generation_failure"),
    (result("", True), [call(content="")], True, "no_answer"), (result(""), [call(content="")], True, "no_answer"),
])
def test_classify(res, calls, online, status):
    assert classify(res, calls, online).status == status


class FakeRunner(Runner):
    """Replays a list of statuses instead of running anything."""
    def __init__(self, tmp: Path, statuses):
        super().__init__(BENCH, tmp)
        self.statuses, self.made = list(statuses), 0

    def attempt(self, model, group, trial, attempt, key, omlx, quick=False):
        self.made += 1
        record = {"run_id": f"r{self.made}", "group": group.name, "trial": trial, "attempt": attempt,
                  "status": self.statuses.pop(0) if self.statuses else "success", "reason": ""}
        self._save(model, record, [])
        return record


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("benchmark.runner.time.sleep", lambda s: None)


def test_failures_are_kept_and_do_not_count(tmp_path):
    r = FakeRunner(tmp_path, ["transport_failure", "success", "generation_failure"])
    counts = r.run_group(MODEL, BENCH.groups["offline_zh"], 3, None, None)
    assert counts == {"transport_failure": 1, "success": 3, "generation_failure": 1}


def test_resume_does_nothing_when_done(tmp_path):
    FakeRunner(tmp_path, []).run_group(MODEL, BENCH.groups["offline_zh"], 3, None, None)
    again = FakeRunner(tmp_path, [])
    again.run_group(MODEL, BENCH.groups["offline_zh"], 3, None, None)
    assert again.made == 0


def test_retries_are_bounded(tmp_path):
    r = FakeRunner(tmp_path, ["generation_failure"] * 50)
    assert r.run_group(MODEL, BENCH.groups["offline_zh"], 10, None, None) == {"generation_failure": 13}


def test_results_are_never_overwritten(tmp_path):
    r = FakeRunner(tmp_path, [])
    r.attempt(MODEL, BENCH.groups["offline_zh"], 1, 1, None, None)
    with pytest.raises(FileExistsError):
        r.attempt(MODEL, BENCH.groups["offline_zh"], 1, 1, None, None)


def test_pilot_rules():
    rules = BENCH.raw["pilot"]
    assert decide([100], rules, 10) == ("full", 10) and decide([500], rules, 10)[1] == 5
    assert decide([700], rules, 10)[1] == 0 and decide([], rules, 10)[1] == 0


def test_stream_parser():
    ticks = iter([0.0, 1.0, 2.0, 3.0, 4.0])
    rec = call(content="", finish_reason=None)
    p = StreamParser(rec, clock=lambda: next(ticks))
    for delta in ({"reasoning_content": "hm"}, {"content": "你好"},
                  {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "web_search", "arguments": "{\"q\""}}]},
                  {"tool_calls": [{"index": 0, "function": {"arguments": ":1}"}}]}):
        p.feed_line("data: " + json.dumps({"choices": [{"delta": delta}]}))
    p.feed_line("data: " + json.dumps({"choices": [], "usage": {"completion_tokens": 5}}))
    p.feed_line("data: [DONE]")
    assert rec.ttft_s == 1.0 and rec.first_content_s == 2.0 and rec.reasoning == "hm" and rec.content == "你好"
    assert rec.tool_calls == [{"id": "a", "name": "web_search", "arguments": "{\"q\":1}"}]
    assert rec.usage == {"completion_tokens": 5}


def test_proxy_pins_limits():
    with RecordingProxy(ProxySettings("http://x/v1", "real", overrides={"temperature": 1.0}, drop=("reasoning_effort",),
                                      tool_result_tokens=10)) as p:
        req, cut = p.prepare({"model": "bench-model", "temperature": 0.1, "reasoning_effort": "medium",
                              "messages": [{"role": "tool", "content": "字" * 50}]})
    assert req["model"] == "real" and req["temperature"] == 1.0 and "reasoning_effort" not in req and cut == 1


def test_token_estimate():
    assert estimate_tokens("你好ab") == 3 and truncate_to_tokens("字" * 9, 9) == ("字" * 9, False)


def test_events():
    out = '{"type":"system"}\nnoise\n{"type":"text","text":"a"}\n{"type":"result","text":"final"}'
    assert parse_events(out)[1] == "final"


def test_shipped_configs_add_up():
    models = load_models()
    assert sum(g.trials_for(m) for m in models.values() for g in BENCH.groups.values()) == 195


def test_hidden_thinking_is_recovered_from_the_total():
    c = summarize_call(call(ttft_s=1.0, total_s=2.0, usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 100}))
    assert (c["reasoning_tokens"], c["output_tokens"], c["output_tokens_per_s"]) == (70, 90, None)
    c = summarize_call(call(ttft_s=1.0, total_s=3.0, usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}))
    assert (c["reasoning_tokens"], c["output_tokens_per_s"]) == (None, 10)


def test_version_is_still_what_was_locked():
    root = Path(__file__).resolve().parent.parent
    lock = json.loads((root / "configs" / f"lock-v{BENCH.version}.json").read_text())
    legs = json.loads((root / "datasets" / "routes.json").read_text())["legs"]
    assert lock["config_hash"] == BENCH.config_hash
    for name, digest in lock["files"].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, name
    assert all(legs[k]["minutes"] == v for k, v in lock["reference_minutes"].items())


def _gemini_call(call_id, query, signature=None):
    call = {"function": {"name": "web_search", "arguments": f'{{"query":"{query}"}}'}, "id": call_id, "type": "function"}
    if signature:
        call["extra_content"] = {"google": {"thought_signature": signature}}
    return "data: " + json.dumps({"choices": [{"index": 0, "delta": {"tool_calls": [call]}}]})


def test_parallel_calls_without_index_stay_separate():
    rec = CallRecord(0, 0.0, {})
    p = StreamParser(rec)
    p.feed_line(_gemini_call("a", "x", "SIG"))
    p.feed_line(_gemini_call("b", "y"))
    assert [(c["id"], c["name"], c["arguments"]) for c in rec.tool_calls] == [
        ("a", "web_search", '{"query":"x"}'), ("b", "web_search", '{"query":"y"}')]
    assert rec.tool_calls[0]["extra_content"]["google"]["thought_signature"] == "SIG"
    assert "extra_content" not in rec.tool_calls[1]


def test_proxy_puts_thought_signatures_back():
    with RecordingProxy(ProxySettings("http://x/v1", "real")) as proxy:
        proxy.extras["a"] = {"google": {"thought_signature": "SIG"}}
        history = {"messages": [{"role": "assistant", "tool_calls": [{"id": "a"}, {"id": "b"}]}]}
        calls = proxy.prepare(history)[0]["messages"][0]["tool_calls"]
    assert calls == [{"id": "a", "extra_content": {"google": {"thought_signature": "SIG"}}}, {"id": "b"}]


def test_saved_replies_without_finish_reason_are_transport_failures():
    from benchmark.runner import settled
    saved = {"status": "success", "reason": "answered", "calls": [{"http_status": 200, "finish_reason": None}]}
    assert settled(saved)["status"] == "transport_failure" and saved["status"] == "success"
    whole = {**saved, "calls": [{"http_status": 200, "finish_reason": "stop"}]}
    assert settled(whole) is whole
