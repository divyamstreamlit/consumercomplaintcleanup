"""Tests for the Claude API provider of the shadow picker (src/llm_review_claude.py).

No network: `_client` is replaced by a real SDK client whose HTTP transport is
an httpx2.MockTransport, so the SDK's own request building, error classes and
response parsing run. The OpenRouter tests in test_llm_review.py cover the
provider-neutral behaviour (allowlist, cache, spacing, statuses).
"""

import json

import anthropic
import httpx2
import pandas as pd
import pytest

from src import llm_review as lr
from src import llm_review_claude as lc
from tests.test_llm_review import SENTINELS, frame, housing_row, party, storefront_row


@pytest.fixture
def reference_df():
    return pd.DataFrame(
        [
            {"entity_id": "B001", "registered_name": "COMPASS COFFEE", "address_line1": "1535 7TH ST NW",
             "city": "Washington", "state": "DC", "zip": "20001", "business_type": "Retail"},
            {"entity_id": "B002", "registered_name": "COMPASS COFFEE ROASTERS", "address_line1": "900 F ST NW",
             "city": "Washington", "state": "DC", "zip": "20004", "business_type": "Retail"},
        ]
    )


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(lr, "CACHE_PATH", str(tmp_path / "cache.json"))
    monkeypatch.setattr(lr, "LOG_PATH", str(tmp_path / "log.csv"))
    for name in ("OPENROUTER_API_KEY", "OAG_LLM_MODEL", "ANTHROPIC_API_KEY", "OAG_CLAUDE_MODEL", "OAG_ALLOW_EXTERNAL_AI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OAG_LLM_PROVIDER", "anthropic")
    monkeypatch.chdir(tmp_path)


def message(text=None, stop_reason="end_turn", **extra):
    if text is None:
        text = json.dumps({"choice": "A", "triage": "likely_accept", "evidence_for": "It fits.",
                           "evidence_against": "The branch is unclear.", "what_would_settle_it": "Call them."})
    body = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    }
    body.update(extra)
    return httpx2.Response(200, json=body)


def api_error(status, kind, text):
    return httpx2.Response(status, json={"type": "error", "error": {"type": kind, "message": text}})


class Api:
    """A scripted Messages API that records each request it receives."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def handler(self, request):
        self.requests.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response

    def install(self, monkeypatch):
        def client(api_key, timeout):
            transport = httpx2.MockTransport(self.handler)
            return anthropic.Anthropic(
                api_key=api_key, max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=transport)
            )

        monkeypatch.setattr(lc, "_client", client)
        return self


def run(result_df, reference_df, api, monkeypatch, **kwargs):
    api.install(monkeypatch)
    kwargs.setdefault("api_key", "sk-ant-test-key")
    kwargs.setdefault("sleep", lambda seconds: None)
    return lr.review_shortlists(result_df, reference_df, **kwargs)


# --- provider selection -----------------------------------------------------


def test_provider_defaults_to_openrouter(monkeypatch):
    monkeypatch.delenv("OAG_LLM_PROVIDER")
    assert lr.active_provider() == lr.PROVIDER_OPENROUTER
    assert lr.api_key_env() == "OPENROUTER_API_KEY"
    assert lr.configured_model() == lr.DEFAULT_MODEL


def test_anthropic_provider_reads_its_own_key_and_model(monkeypatch):
    """The Claude default is claude-haiku-5-5; it was claude-sonnet-5-5 until the owner switched it."""
    monkeypatch.setenv("OAG_LLM_MODEL", "nvidia/some-openrouter-model:free")
    assert lr.api_key_env() == "ANTHROPIC_API_KEY"
    assert lr.configured_model() == "claude-haiku-5-5"
    monkeypatch.setenv("OAG_CLAUDE_MODEL", "claude-opus-5-5")
    assert lr.configured_model() == "claude-opus-5-5"
    monkeypatch.setenv("OAG_LLM_PROVIDER", "Claude")
    assert lr.active_provider() == lr.PROVIDER_ANTHROPIC


def test_unknown_provider_is_refused(monkeypatch):
    monkeypatch.setenv("OAG_LLM_PROVIDER", "gemini")
    with pytest.raises(ValueError, match="OAG_LLM_PROVIDER"):
        lr.active_provider()


def test_ai_button_follows_the_active_providers_key(monkeypatch):
    monkeypatch.setenv("OAG_ALLOW_EXTERNAL_AI", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    assert not lr.ai_button_enabled()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert lr.ai_button_enabled()
    monkeypatch.delenv("OAG_ALLOW_EXTERNAL_AI")
    assert not lr.ai_button_enabled()


# --- request ----------------------------------------------------------------


def test_request_params_translate_the_shared_body():
    body = lr.build_request_body(lr.LANE_STOREFRONT, "Compass", "1 Main St", "held", [], [], "claude-sonnet-5-5")
    params = lc.request_params(body)
    assert params["model"] == "claude-sonnet-5-5" and params["max_tokens"] == lr.MAX_REPLY_TOKENS
    assert params["system"].startswith("You are assisting a paralegal")
    assert [m["role"] for m in params["messages"]] == ["user"]
    assert "temperature" not in params and "response_format" not in params
    assert params["output_config"]["format"]["schema"] == lc.REPLY_SCHEMA
    assert params["fallbacks"] == "default" and params["betas"] == [lc.FALLBACK_BETA]


def test_haiku_requests_carry_no_fallback():
    """Claude Haiku 5.5 has no server-side fallback, so its requests omit the parameter and the beta."""
    body = lr.build_request_body(lr.LANE_STOREFRONT, "Compass", "1 Main St", "held", [], [], "claude-haiku-5-5")
    params = lc.request_params(body)
    assert params["model"] == "claude-haiku-5-5"
    assert "fallbacks" not in params and "betas" not in params


def test_request_reaches_the_api_with_only_allowlisted_fields(reference_df, monkeypatch):
    api = Api(message())
    rows = frame(storefront_row(**SENTINELS), housing_row([party()], **SENTINELS))
    out = run(rows, reference_df, api, monkeypatch)
    assert list(out["llm_status"]) == [lr.STATUS_OK, lr.STATUS_OK]
    assert len(api.requests) == 2
    for request in api.requests:
        assert request["headers"]["x-api-key"] == "sk-ant-test-key"
        assert lc.FALLBACK_BETA not in request["headers"].get("anthropic-beta", "")
        assert request["body"]["model"] == "claude-haiku-5-5"
        sent = json.dumps(request["body"])
        for sentinel in list(SENTINELS.values()) + ["ZZ-AGENT-SENTINEL", "ZZ-MAILING-SENTINEL", "C-1", "T-1"]:
            assert sentinel not in sent


def test_reply_maps_back_to_the_real_candidate(reference_df, monkeypatch):
    out = run(frame(storefront_row()), reference_df, Api(message()), monkeypatch)
    row = out.iloc[0]
    assert row["llm_status"] == lr.STATUS_OK and row["llm_triage"] == "likely_accept"
    assert row["llm_choice_entity_id"] and row["llm_choice_name"]
    assert row["llm_model"] == "claude-haiku-5-5"


def test_answers_are_cached_per_model(reference_df, monkeypatch):
    api = Api(message())
    run(frame(storefront_row()), reference_df, api, monkeypatch)
    run(frame(storefront_row()), reference_df, api, monkeypatch)
    assert len(api.requests) == 1
    run(frame(storefront_row()), reference_df, api, monkeypatch, model="claude-opus-5-5")
    assert len(api.requests) == 2


def test_key_from_environment_and_none_without_it(reference_df, monkeypatch):
    api = Api(message())
    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-key")
    out = run(frame(storefront_row()), reference_df, api, monkeypatch, api_key=None)
    assert api.requests == [] and out.iloc[0]["llm_status"] == lr.STATUS_NOT_SENT
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-key")
    run(frame(storefront_row()), reference_df, api, monkeypatch, api_key=None)
    assert api.requests[0]["headers"]["x-api-key"] == "env-key"


# --- failures ---------------------------------------------------------------


def _two_rows():
    return frame(storefront_row(), storefront_row(name="Compass Roasters", complaint_id="C-2"))


def test_auth_failure_stops_the_run(reference_df, monkeypatch, capsys):
    api = Api(api_error(401, "authentication_error", "invalid x-api-key"))
    out = run(_two_rows(), reference_df, api, monkeypatch)
    assert len(api.requests) == 1 and set(out["llm_status"]) == {lr.STATUS_HTTP_ERROR}
    printed = capsys.readouterr().out
    assert "HTTP 401 from the Claude API" in printed and "invalid x-api-key" in printed
    assert "sk-ant-test-key" not in printed


def test_rate_limit_halts_and_keeps_going_later(reference_df, monkeypatch):
    api = Api(api_error(429, "rate_limit_error", "slow down"))
    out = run(_two_rows(), reference_df, api, monkeypatch)
    assert len(api.requests) == 1 and set(out["llm_status"]) == {lr.STATUS_RATE_LIMITED}
    assert lr._load_cache() == {}


def test_overload_is_an_http_error_and_not_cached(reference_df, monkeypatch):
    out = run(frame(storefront_row()), reference_df, Api(api_error(529, "overloaded_error", "busy")), monkeypatch)
    assert out.iloc[0]["llm_status"] == lr.STATUS_HTTP_ERROR and lr._load_cache() == {}


def test_connection_error_never_raises_or_leaks_the_key(reference_df, monkeypatch, capsys):
    api = Api(httpx2.ConnectError("sk-ant-test-key leaked here"))
    out = run(frame(storefront_row()), reference_df, api, monkeypatch)
    assert out.iloc[0]["llm_status"] == lr.STATUS_HTTP_ERROR
    assert "sk-ant-test-key" not in capsys.readouterr().out


def test_refusal_is_reported_and_not_cached(reference_df, monkeypatch, capsys):
    api = Api(message("", stop_reason="refusal", stop_details={"type": "refusal", "category": "cyber", "explanation": None}))
    out = run(frame(storefront_row()), reference_df, api, monkeypatch)
    assert out.iloc[0]["llm_status"] == lr.STATUS_HTTP_ERROR and lr._load_cache() == {}
    assert "declined the request (refusal, cyber)" in capsys.readouterr().out


def test_truncated_reply_is_not_cached_as_invalid(reference_df, monkeypatch):
    api = Api(message('{"choice": "A", "tri', stop_reason="max_tokens"))
    out = run(frame(storefront_row()), reference_df, api, monkeypatch)
    assert out.iloc[0]["llm_status"] == lr.STATUS_HTTP_ERROR and lr._load_cache() == {}


def test_unusable_answer_is_invalid_and_cached(reference_df, monkeypatch):
    bad = json.dumps({"choice": "Z", "triage": "likely_accept", "evidence_for": "", "evidence_against": "",
                      "what_would_settle_it": ""})
    out = run(frame(storefront_row()), reference_df, Api(message(bad)), monkeypatch)
    assert out.iloc[0]["llm_status"] == lr.STATUS_INVALID
    assert list(lr._load_cache().values()) == [{"status": lr.STATUS_INVALID}]


# --- callers ----------------------------------------------------------------


def test_suggest_for_row_uses_claude(reference_df, monkeypatch):
    api = Api(message())
    api.install(monkeypatch)
    record = lr.suggest_for_row(storefront_row(), reference_df, api_key="sk-ant-test-key")
    assert record["llm_status"] == lr.STATUS_OK and record["llm_model"] == "claude-haiku-5-5"
    assert len(api.requests) == 1


def test_cli_without_a_claude_key_names_the_right_variable(reference_df, monkeypatch, tmp_path, capsys):
    from tests.test_llm_review import _run_cli

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    out = _run_cli(monkeypatch, tmp_path, reference_df, "--use-llm-review")
    assert "ANTHROPIC_API_KEY is not set; skipping LLM review pass" in capsys.readouterr().out
    assert not [c for c in out.columns if c.startswith("llm_")]
