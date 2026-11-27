import json

import pytest
from pydantic import BaseModel

from forgeai.llm.backends import FakeBackend
from forgeai.llm.client import DiskCache, LLMClient, LLMJSONError, extract_json


class Out(BaseModel):
    name: str
    count: int


def _client(replies: list[str], cache: DiskCache | None = None) -> tuple[LLMClient, FakeBackend]:
    it = iter(replies)
    backend = FakeBackend(lambda messages, meta: next(it))
    return LLMClient(backend, "m", cache=cache), backend


def test_valid_json_first_try() -> None:
    c, b = _client(['{"name": "a", "count": 2}'])
    assert c.json_messages([{"role": "user", "content": "x"}], Out) == Out(name="a", count=2)
    assert len(b.calls) == 1


def test_retry_with_error_feedback_then_success() -> None:
    c, b = _client(["not json at all", '{"name": "a"}', '{"name": "a", "count": 3}'])
    out = c.json_messages([{"role": "user", "content": "x"}], Out)
    assert out.count == 3
    assert len(b.calls) == 3
    # the validation error is fed back to the model on retry
    feedback = b.calls[2]["messages"][-1]["content"]
    assert "count" in feedback and "not valid" in feedback
    assert c.usage.report().total.json_retries == 2


def test_gives_up_after_two_retries() -> None:
    c, b = _client(["nope", "still nope", "{bad", "never reached"])
    with pytest.raises(LLMJSONError):
        c.json_messages([{"role": "user", "content": "x"}], Out)
    assert len(b.calls) == 3


def test_extract_json_tolerates_fences_and_chatter() -> None:
    assert extract_json('Sure! ```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": {"b": "}"}} trailing') == {"a": {"b": "}"}}


def test_disk_cache_hits(tmp_path) -> None:
    cache = DiskCache(tmp_path)
    c, b = _client(['{"name": "a", "count": 1}'], cache=cache)
    msgs = [{"role": "user", "content": "same"}]
    c.json_messages(msgs, Out)
    c.json_messages(msgs, Out)  # served from cache: backend iterator would raise StopIteration otherwise
    assert len(b.calls) == 1
    rep = c.usage.report().total
    assert rep.calls == 2 and rep.cached_calls == 1


def test_usage_by_stage() -> None:
    c, _ = _client(['{"name": "a", "count": 1}', '{"name": "b", "count": 2}'])
    with c.usage.stage("intake"):
        c.json_messages([{"role": "user", "content": "1"}], Out)
    with c.usage.stage("evals"):
        c.json_messages([{"role": "user", "content": "2"}], Out)
    rep = c.usage.report()
    assert set(rep.stages) == {"intake", "evals"}
    assert rep.total.calls == 2
