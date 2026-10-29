"""Claude API transport for the shadow shortlist picker (src/llm_review.py).

`src.llm_review` builds one provider-neutral request body per row (system
prompt, user message, reply budget) and sends it through a single seam. With
OAG_LLM_PROVIDER=anthropic that seam is `post` here instead of the OpenRouter
`_http_post`. Everything else stays in `src.llm_review`: the data allowlist,
the shortlist labels, the cache, the call log, the spacing and the statuses.

`post` mirrors `_http_post`: it never raises, and every failure comes back as
an `HttpResult` whose status `review_shortlists` already understands (401/403
stop the run, 429 is rate limited, anything else is an HTTP error). A
successful reply is reshaped into the chat-completions body the OpenRouter path
reads, so `_reply_text` and the parser serve both providers.

The key is ANTHROPIC_API_KEY and the model OAG_CLAUDE_MODEL, default
claude-haiku-5-5. OAG_LLM_MODEL names an OpenRouter model and is not read
here, so switching provider never sends an OpenRouter model id to Claude.

Request shape, per the Claude API for this model family:

* The reply is constrained by `output_config.format` to the JSON object the
  prompts already ask for, so a well-formed reply always parses. Choice and
  triage values are still checked by `validate_reply`.
* No `temperature`: current Haiku and Sonnet models reject non-default
  sampling values.
* Adaptive thinking is the model default; it counts against `max_tokens`.
* `fallbacks: "default"` re-runs a request a safety classifier declines on
  Anthropic's recommended fallback model, inside the same call. Only the
  models in FALLBACK_MODELS take it; Claude Haiku 5.5 has no server-side
  fallback, so its requests omit the parameter and a decline stays declined.
* A reply that still ends in `refusal` or `max_tokens` comes back with empty
  content, so `review_shortlists` reports it and does not cache it.

The SDK is imported lazily so `anthropic` is only needed when this provider
is chosen.
"""

import os

from src.llm_review import REQUEST_TIMEOUT_SECONDS, HttpResult

DEFAULT_MODEL = "claude-haiku-5-5"
API_KEY_ENV = "ANTHROPIC_API_KEY"
MODEL_ENV = "OAG_CLAUDE_MODEL"
# low, medium, high, xhigh or max; unset leaves the model's default (medium).
EFFORT_ENV = "OAG_CLAUDE_EFFORT"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = frozenset({"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-1"})
# The SDK retries connection errors, 408, 409, 429 and 5xx with backoff. Two
# retries is the SDK default; a 429 that survives them halts the run as before.
MAX_RETRIES = 2

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "choice": {"type": "string"},
        "triage": {"type": "string"},
        "evidence_for": {"type": "string"},
        "evidence_against": {"type": "string"},
        "what_would_settle_it": {"type": "string"},
    },
    "required": ["choice", "triage", "evidence_for", "evidence_against", "what_would_settle_it"],
    "additionalProperties": False,
}


def _client(api_key: str, timeout: float):
    """The SDK client; tests replace this to inject a mock transport."""
    import anthropic

    return anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=MAX_RETRIES)


def request_params(body: dict) -> dict:
    """Messages API parameters for one `build_request_body` body.

    Only the model, the system prompt, the user message and the reply budget
    carry over; the OpenRouter-only fields (`temperature`, `response_format`)
    are dropped.
    """
    system = "\n\n".join(m["content"] for m in body["messages"] if m["role"] == "system")
    messages = [{"role": m["role"], "content": m["content"]} for m in body["messages"] if m["role"] != "system"]
    params = {
        "model": body["model"],
        "max_tokens": body["max_tokens"],
        "messages": messages,
        "output_config": {"format": {"type": "json_schema", "schema": REPLY_SCHEMA}},
    }
    effort = os.environ.get(EFFORT_ENV, "").strip()
    if effort:
        params["output_config"]["effort"] = effort
    if body["model"] in FALLBACK_MODELS:
        params["betas"] = [FALLBACK_BETA]
        params["fallbacks"] = "default"
    if system:
        params["system"] = system
    return params


def _error_text(exc) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        error = body["error"]
        text = str(error.get("message") or "")
        kind = str(error.get("type") or "")
        return f"{text} ({kind})" if kind and text else text or kind
    return str(getattr(exc, "message", "") or exc)[:200]


def post(api_key: str, body: dict, timeout: int = REQUEST_TIMEOUT_SECONDS) -> HttpResult:
    """Send one request to the Claude API. Never raises."""
    import anthropic

    try:
        message = _client(api_key, timeout).beta.messages.create(**request_params(body))
    except anthropic.APIStatusError as exc:
        return HttpResult(exc.status_code, None, _error_text(exc))
    except anthropic.APIConnectionError as exc:
        return HttpResult(None, None, f"{type(exc).__name__}: no response from the Claude API")

    text = "".join(block.text for block in message.content if block.type == "text")
    note = ""
    if message.stop_reason == "refusal":
        details = getattr(message, "stop_details", None)
        category = getattr(details, "category", None)
        text, note = "", f"the model declined the request (refusal{', ' + category if category else ''})"
    elif message.stop_reason == "max_tokens":
        text, note = "", "the reply hit max_tokens before it finished"
    data = {
        "choices": [{"message": {"content": text}}],
        "model": message.model,
        "stop_reason": message.stop_reason,
        "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens},
    }
    return HttpResult(200, data, note)
