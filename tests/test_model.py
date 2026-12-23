"""What happens around a call to Claude, using fake HTTP replies. No key and no network."""

import json

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from contracts import model


class Shape(BaseModel):
    word: str


def message(text='{"word": "yes"}', stop="end_turn"):
    return httpx2.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": model.MODEL,
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 5, "output_tokens": 5},
        },
    )


@pytest.fixture
def api(monkeypatch):
    def script(*replies):
        sent = []

        def handle(request):
            sent.append((request.headers, json.loads(request.content)))
            return replies[min(len(sent), len(replies)) - 1]

        client = anthropic.Anthropic(
            api_key="test",
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(handle)),
        )
        monkeypatch.setattr(model, "_client", lambda: client)
        return sent

    return script


def test_a_good_reply_becomes_an_object(api):
    sent = api(message())
    assert model.complete("<contract>x</contract>", "task", Shape).word == "yes"
    headers, body = sent[0]
    assert body["model"] == "claude-opus-5-6"
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default" and "server-side-fallback" in headers["anthropic-beta"]
    # The contract is only ever in the user message, never among the instructions.
    assert "<contract>x</contract>" not in json.dumps(body["system"])
    contract, task = body["messages"][0]["content"]
    assert contract["text"] == "<contract>x</contract>" and contract["cache_control"]
    assert task["text"] == "task"


@pytest.mark.parametrize(
    "bad",
    [
        message('{"wrong": 1}'),
        message("not json"),
        message('{"wo', "max_tokens"),
        message("", "schema_enforcement_failed"),
    ],
    ids=["wrong shape", "not json", "cut off", "schema failed"],
)
def test_unusable_replies_are_asked_for_once_more(api, bad):
    sent = api(bad, message())
    assert model.complete("c", "t", Shape).word == "yes"
    assert len(sent) == 2

    sent = api(bad)
    with pytest.raises(model.ModelUnavailable) as e:
        model.complete("c", "t", Shape)
    assert e.value.reason == "malformed" and len(sent) == 2


def test_a_refusal_is_not_repeated(api):
    sent = api(message("", "refusal"))
    with pytest.raises(model.ModelUnavailable) as e:
        model.complete("c", "t", Shape)
    assert e.value.reason == "refused" and len(sent) == 1


@pytest.mark.parametrize(
    "status, reason",
    [
        (401, "credentials"),
        (403, "credentials"),
        (429, "busy"),
        (529, "busy"),
        (500, "error"),
        (400, "error"),
    ],
)
def test_service_errors_get_a_plain_message(api, status, reason):
    api(
        httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "secret"}})
    )
    with pytest.raises(model.ModelUnavailable) as e:
        model.complete("c", "t", Shape)
    assert e.value.reason == reason and "secret" not in e.value.message


def test_no_key_is_reported_as_not_connected(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    model._client.cache_clear()
    with pytest.raises(model.ModelUnavailable) as e:
        model.complete("c", "t", Shape)
    model._client.cache_clear()
    assert e.value.reason == "no_key"
