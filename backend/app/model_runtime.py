"""Shared Gemini runtime: validated structured output, bounded cache and metrics.

Only the two model adapters call this gateway. Neither cache nor metrics owns
business decisions. Keys are process-keyed digests; values are validated JSON
proposals, not prompts, order facts, approvals, or complete chat responses.
"""
from collections import Counter, OrderedDict, deque
from hashlib import sha256
import hmac
import json
import logging
import math
from secrets import token_bytes
from threading import Lock
from time import monotonic, perf_counter
from typing import Callable, Literal, TypeVar

from pydantic import BaseModel, ValidationError

from app.model_guardrails import GuardrailBlocked, ModelResponseRejected, check_user_text, response_json


MODEL_ID = "gemini-3.5-flash-lite"
RUNTIME_VERSION = "structured-gateway-v1"
Stage = Literal["intent", "policy_selection", "policy_answer", "chat_turn"]
T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger("uvicorn.error.opsledger.model")


class ModelUnavailable(RuntimeError):
    """Failure without remote exception text or configuration values."""


class ModelCache:
    """Thread-safe TTL/LRU, process-local and bounded. No disk or raw keys."""

    def __init__(self, clock: Callable[[], float] = monotonic):
        self._clock = clock
        self._secret = token_bytes(32)
        self._entries: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = Lock()

    def key(self, data: dict) -> str:
        encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return hmac.new(self._secret, encoded, sha256).hexdigest()

    def _prune(self, now: float, limit: int) -> None:
        for key, (expires, _) in list(self._entries.items()):
            if expires <= now:
                del self._entries[key]
        while len(self._entries) > limit:
            self._entries.popitem(last=False)

    def get(self, key: str, limit: int) -> str | None:
        with self._lock:
            self._prune(self._clock(), limit)
            entry = self._entries.get(key)
            if entry is None:
                return None
            self._entries.move_to_end(key)
            return entry[1]

    def put(self, key: str, value: str, ttl: int, limit: int) -> None:
        with self._lock:
            now = self._clock()
            self._entries[key] = (now + ttl, value)
            self._entries.move_to_end(key)
            self._prune(now, limit)

    def discard(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def size(self) -> int:
        with self._lock:
            self._prune(self._clock(), len(self._entries))
            return len(self._entries)


_TOKEN_FIELDS = {"input_tokens": "prompt_token_count", "output_tokens": "candidates_token_count",
                 "total_tokens": "total_token_count", "thinking_tokens": "thoughts_token_count",
                 "provider_cached_input_tokens": "cached_content_token_count"}
_STAGES = ("intent", "policy_selection", "policy_answer", "chat_turn")
_GUARDRAIL_CODES = frozenset({"INPUT_LENGTH", "INPUT_CONTROL_CHARACTER", "INPUT_AUTHORITY_OVERRIDE",
    "MODEL_INPUT_TOO_LARGE", "PROVIDER_BLOCKED", "CANDIDATE_COUNT", "INCOMPLETE_GENERATION",
    "UNEXPECTED_MODEL_PART", "OUTPUT_LENGTH", "INVALID_JSON", "SCHEMA_VALIDATION", "UNBOUND_ORDER_ID",
    "UNBOUND_EVIDENCE", "INCONSISTENT_ABSTENTION", "EMPTY_SELECTION", "INVALID_CACHE_RESULT",
    "INVALID_STRUCTURED_OUTPUT"})


def usage_counts(response) -> dict[str, int]:
    """Only real nonnegative integer SDK usage fields; missing means unknown."""
    usage = getattr(response, "usage_metadata", None)
    out = {}
    for name, field in _TOKEN_FIELDS.items():
        count = getattr(usage, field, None)
        if type(count) is int and count >= 0:
            out[name] = count
    return out


class ModelMetrics:
    """Bounded rolling latency samples plus monotonic counters in one worker."""

    def __init__(self):
        self._lock = Lock()
        self._stages = {stage: {"outcomes": Counter(), "cache": Counter(), "tokens": Counter(),
                               "usage_fields_reported": Counter(), "provider_calls": 0,
                               "calls_with_usage": 0, "latency": deque(maxlen=256),
                               "retrieval": Counter(), "guardrails": Counter(), "provider_latency": deque(maxlen=256),
                               "hit_latency": deque(maxlen=256)} for stage in _STAGES}

    def record(self, stage: Stage, outcome: str, started: float, *, cache: str = "bypass",
               provider_call: bool = False, usage: dict | None = None, retrieval: str | None = None,
               guardrail: str | None = None) -> None:
        # Callers supply only fixed outcome categories, never exception messages.
        elapsed = max(0.0, (perf_counter() - started) * 1000)
        usage = usage or {}
        retrieval = retrieval if retrieval in ("hybrid", "keyword", "keyword_fallback", "no_evidence") else None
        guardrail = guardrail if guardrail in _GUARDRAIL_CODES else None
        with self._lock:
            bucket = self._stages[stage]
            bucket["outcomes"][outcome] += 1
            bucket["cache"][cache] += 1
            bucket["latency"].append(elapsed)
            bucket["provider_calls"] += int(provider_call)
            if provider_call:
                bucket["provider_latency"].append(elapsed)
            if cache == "hit":
                bucket["hit_latency"].append(elapsed)
            if guardrail:
                bucket["guardrails"][guardrail] += 1
            if provider_call and usage:
                bucket["calls_with_usage"] += 1
                bucket["tokens"].update(usage)
                bucket["usage_fields_reported"].update(usage.keys())
            if retrieval in ("hybrid", "keyword", "keyword_fallback", "no_evidence"):
                bucket["retrieval"][retrieval] += 1
        # No user text, prompt, model response, order/session/approval ID, key,
        # cache key, or provider diagnostics ever enter this event payload.
        logger.info("%s", json.dumps({"event": "model_runtime", "stage": stage, "outcome": outcome,
                                      "cache": cache, "provider_call": provider_call,
                                      "latency_ms": round(elapsed, 2), "usage": usage,
                                      "retrieval_mode": retrieval, "guardrail": guardrail}, separators=(",", ":")))

    def snapshot(self) -> dict:
        def percentile(samples, p):
            if not samples:
                return None
            ordered = sorted(samples)
            return round(ordered[math.ceil(len(ordered) * p) - 1], 2)
        with self._lock:
            result = {}
            for stage, b in self._stages.items():
                hits, misses = b["cache"]["hit"], b["cache"]["miss"]
                result[stage] = {"requests": sum(b["outcomes"].values()), "outcomes": dict(b["outcomes"]),
                                 "cache": dict(b["cache"]), "cache_hit_rate": round(hits/(hits+misses), 4) if hits+misses else None,
                                 "provider_calls": b["provider_calls"], "calls_with_usage": b["calls_with_usage"],
                                 "calls_without_usage": b["provider_calls"] - b["calls_with_usage"],
                                 "tokens": {name: b["tokens"][name] if b["usage_fields_reported"][name] else None for name in _TOKEN_FIELDS},
                                 "usage_fields_reported": dict(b["usage_fields_reported"]),
                                 "retrieval_modes": dict(b["retrieval"]), "guardrail_reasons": dict(b["guardrails"]),
                                 "latency_samples": len(b["latency"]),
                                 "p50_ms": percentile(b["latency"], .5), "p95_ms": percentile(b["latency"], .95),
                                 "provider_attempt_p50_ms": percentile(b["provider_latency"], .5),
                                 "provider_attempt_p95_ms": percentile(b["provider_latency"], .95),
                                 "cache_hit_p50_ms": percentile(b["hit_latency"], .5),
                                 "cache_hit_p95_ms": percentile(b["hit_latency"], .95)}
            return result


cache = ModelCache()
metrics = ModelMetrics()


def _request(settings, contents: str, prompt: str, schema: dict, max_output_tokens: int):
    """Exactly one SDK call: no tools, no agent loop and no SDK retries."""
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=settings.gemini_api_key.get_secret_value(),
                          http_options=types.HttpOptions(timeout=12000,
                              retry_options=types.HttpRetryOptions(attempts=1)))
    try:
        return client.models.generate_content(model=MODEL_ID, contents=contents,
            config=types.GenerateContentConfig(system_instruction=prompt, response_schema=schema,
                response_mime_type="application/json", temperature=0, max_output_tokens=max_output_tokens,
                candidate_count=1, automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
    finally:
        client.close()


def generate_structured(*, settings, stage: Literal["intent", "policy_selection"], user_text: str,
                        payload: dict, prompt: str, schema: dict, output_type: type[T],
                        validate: Callable[[T], None], max_output_tokens: int,
                        allow_cache: bool, cache_result: Callable[[T], bool]) -> T:
    """Validate before caching, validate every hit, and fail closed on errors.

    Exact input/model/prompt/schema/candidate text identify reuse. Only adapters
    decide whether a request/result is safe to cache; there is no semantic cache
    and no caching of failures, guardrail rejections or unsupported answers.
    """
    started = perf_counter()
    cache_status, outcome, called, usage = "bypass", "unavailable", False, {}
    guardrail = None
    try:
        check_user_text(user_text)
        if (settings.gemini_model != MODEL_ID or not settings.gemini_api_key
                or not settings.gemini_api_key.get_secret_value().strip()):
            raise ModelUnavailable("Required Gemini model is unavailable.")
        contents = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(contents) > 64_000:
            raise GuardrailBlocked("MODEL_INPUT_TOO_LARGE")
        ttl, limit = settings.model_cache_ttl_seconds, settings.model_cache_max_entries
        key = None
        if allow_cache and ttl > 0 and limit > 0:
            key = cache.key({"version": RUNTIME_VERSION, "stage": stage, "model": MODEL_ID,
                             "prompt": prompt, "schema": schema, "max_tokens": max_output_tokens,
                             "payload": payload})
            cached = cache.get(key, limit)
            cache_status = "miss"
            if cached is not None:
                try:
                    result = output_type.model_validate_json(cached)
                    validate(result)
                    if not cache_result(result):
                        raise ModelResponseRejected("INVALID_CACHE_RESULT")
                except (ValidationError, ModelResponseRejected, ValueError):
                    cache.discard(key)  # never serve an invalid/corrupt entry
                else:
                    cache_status, outcome = "hit", "success"
                    return result
        called = True
        response = _request(settings, contents, prompt, schema, max_output_tokens)
        usage = usage_counts(response)
        result = output_type.model_validate(response_json(response))
        validate(result)
        if key is not None and cache_result(result):
            cache.put(key, result.model_dump_json(), ttl, limit)
        outcome = "success"
        return result
    except GuardrailBlocked as exc:
        outcome, guardrail = "input_rejected", str(exc)
        raise
    except (ValidationError, ModelResponseRejected) as exc:
        outcome = "output_rejected"
        guardrail = "SCHEMA_VALIDATION" if isinstance(exc, ValidationError) else str(exc)
        # Pydantic errors contain untrusted input; do not propagate them.
        raise ModelResponseRejected("INVALID_STRUCTURED_OUTPUT") from None
    except ModelUnavailable:
        outcome = "unavailable"
        raise
    except Exception as exc:
        # Use only fixed error categories; SDK messages can include private
        # request data. Counts describe attempts, not necessarily billable calls.
        kind = type(exc).__name__
        if kind in ("TimeoutError", "ReadTimeout", "ConnectTimeout", "WriteTimeout", "PoolTimeout", "TimeoutException"):
            outcome = "provider_timeout"
        elif kind in ("ConnectError", "ConnectionError", "NetworkError"):
            outcome = "provider_connection_error"
        elif getattr(exc, "code", None) == 429 or getattr(exc, "status_code", None) == 429:
            outcome = "provider_rate_limited"
        else:
            outcome = "provider_error"
        raise ModelUnavailable("Gemini request could not be completed.") from None
    finally:
        metrics.record(stage, outcome, started, cache=cache_status, provider_call=called, usage=usage, guardrail=guardrail)
