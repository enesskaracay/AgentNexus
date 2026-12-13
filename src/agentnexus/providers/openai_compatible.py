"""Chat Completions transport for explicitly selected compatible endpoints."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
from math import isfinite
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, OpenerDirector, ProxyHandler, Request, build_opener

from agentnexus.domain.errors import ProviderFailure
from agentnexus.domain.models import ModelReply, ModelRequest, ProviderErrorCode, TokenUsage


ResponseFormat = Literal["json_schema", "json_object", "prompt"]
TokenLimitField = Literal["max_completion_tokens", "max_tokens"]
MAX_RESPONSE_BYTES = 1_000_000


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        provider_id: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        response_format: ResponseFormat = "json_schema",
        token_field: TokenLimitField = "max_completion_tokens",
        max_output_tokens: int = 512,
        opener: OpenerDirector | None = None,
    ) -> None:
        self.id = provider_id
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._response_format = response_format
        self._token_field = token_field
        self._max_output_tokens = max_output_tokens
        self._opener = opener or _build_opener(base_url)

    def complete(self, goal: str, step: str) -> ModelReply:
        return self.complete_with_limits(ModelRequest(
            goal=goal, step=step, timeout_seconds=30, remaining_tokens=self._max_output_tokens,
        ))

    def complete_with_limits(self, request: ModelRequest) -> ModelReply:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key is not None:
            headers["Authorization"] = f"Bearer {self._api_key}"
        http_request = Request(self._url, data=json.dumps(self._payload(request)).encode("utf-8"), headers=headers)

        try:
            with self._opener.open(http_request, timeout=request.timeout_seconds) as response:
                request_id = self._safe_text(response.headers.get("x-request-id"))
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            with exc:
                raise self._http_failure(exc) from None
        except (URLError, OSError, HTTPException) as exc:
            reason = exc.reason if isinstance(exc, URLError) else exc
            if isinstance(reason, TimeoutError):
                raise ProviderFailure(ProviderErrorCode.timeout, "Provider request timed out.", model=self._model) from None
            raise ProviderFailure(ProviderErrorCode.transport, "Could not complete the provider connection.",
                                  model=self._model) from None

        data = _json_object(body) if len(body) <= MAX_RESPONSE_BYTES else {}
        usage = _usage(data.get("usage"))
        model = self._safe_text(data.get("model")) or self._model
        request_id = request_id or self._safe_text(data.get("id"))
        choices = data.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        message = choice.get("message")
        refusal = message.get("refusal") if isinstance(message, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        reason = choice.get("finish_reason")
        metadata = {"usage": usage, "model": model, "request_id": request_id}
        if refusal or reason == "content_filter":
            raise ProviderFailure(ProviderErrorCode.refused, "Provider declined to return task output.", **metadata)
        if reason == "length":
            raise ProviderFailure(ProviderErrorCode.invalid_output, "Provider output was truncated.", **metadata)
        if reason not in (None, "stop") or not isinstance(content, str):
            raise ProviderFailure(ProviderErrorCode.invalid_output, "Provider did not return a JSON message.", **metadata)

        try:
            output = json.loads(content)
        except (ValueError, RecursionError):
            raise ProviderFailure(ProviderErrorCode.invalid_output, "Provider message is not valid JSON.", **metadata) from None
        if isinstance(output, dict) and self._api_key is not None:
            for field in ("step", "summary"):
                if isinstance(output.get(field), str):
                    output[field] = self._redact(output[field])
        return ModelReply(
            output=output, model=model, request_id=request_id,
            tokens_used=usage.total_tokens if usage else None,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
        )

    def _payload(self, request: ModelRequest) -> dict[str, object]:
        instructions = (
            "Return a JSON object with exactly two non-empty strings, step and summary. "
            "Use the requested step exactly and summarize the goal. "
            "Describe the requested work. Never claim that edits or tests have already run."
        )
        if request.correction:
            instructions += " The previous response failed validation. Return only the required JSON object."
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps({"goal": request.goal, "step": request.step}, ensure_ascii=False)},
            ],
            self._token_field: min(self._max_output_tokens, request.remaining_tokens),
        }
        if self._response_format == "json_schema":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "agentnexus_step", "strict": True, "schema": {
                    "type": "object", "additionalProperties": False, "required": ["step", "summary"],
                    "properties": {"step": {"type": "string", "enum": [request.step]}, "summary": {"type": "string"}},
                }},
            }
        elif self._response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _http_failure(self, error: HTTPError) -> ProviderFailure:
        try:
            data = _json_object(error.read(65536))
        except (OSError, HTTPException):
            data = {}
        detail = data.get("error")
        code = detail.get("code") if isinstance(detail, dict) else None
        category = detail.get("type") if isinstance(detail, dict) else None
        status = error.code
        if status in (401, 403):
            kind = ProviderErrorCode.authentication
            message = "Provider authentication or access failed. Check the configured credential and model access."
        elif status == 429 and "insufficient_quota" in (code, category):
            kind = ProviderErrorCode.quota_exhausted
            message = "Provider quota is exhausted."
        elif status == 429:
            kind = ProviderErrorCode.rate_limited
            message = "Provider rate limit reached."
        elif status in (408, 504):
            kind = ProviderErrorCode.timeout
            message = "Provider request timed out."
        elif status >= 500:
            kind = ProviderErrorCode.unavailable
            message = f"Provider service is unavailable (HTTP {status})."
        else:
            kind = ProviderErrorCode.rejected_request
            message = f"Provider rejected the request (HTTP {status}). Check the endpoint and request format."
        return ProviderFailure(
            kind, message, model=self._model, http_status=status, usage=_usage(data.get("usage")),
            request_id=self._safe_text(error.headers.get("x-request-id")),
            retry_after_seconds=_retry_after(error.headers.get("Retry-After")),
        )

    def _safe_text(self, value: object) -> str | None:
        return self._redact(value)[:200] if isinstance(value, str) and value.strip() else None

    def _redact(self, value: str) -> str:
        return value.replace(self._api_key, "[redacted]") if self._api_key else value


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _build_opener(base_url: str) -> OpenerDirector:
    if urlsplit(base_url).hostname in {"localhost", "127.0.0.1", "::1"}:
        return build_opener(ProxyHandler({}), _NoRedirect())
    return build_opener(_NoRedirect())


def _json_object(raw: bytes) -> dict[str, object]:
    try:
        result = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return result if isinstance(result, dict) else {}


def _usage(value: object) -> TokenUsage | None:
    if not isinstance(value, dict):
        return None
    input_tokens = _count(value.get("prompt_tokens"))
    output_tokens = _count(value.get("completion_tokens"))
    total = _count(value.get("total_tokens"))
    if total is None and input_tokens is not None and output_tokens is not None:
        total = _count(input_tokens + output_tokens)
    if total is None and input_tokens is None and output_tokens is None:
        return None
    return TokenUsage(total_tokens=total, input_tokens=input_tokens, output_tokens=output_tokens)


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else None


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            seconds = (date - datetime.now(UTC)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0, seconds) if isfinite(seconds) else None
