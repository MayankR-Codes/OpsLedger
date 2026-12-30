"""Conservative input guard and strict JSON response boundary for the model.

Detection is defense in depth, not a proof that arbitrary text is safe. The
model never has execution tools; backend facts, scope and approval remain the
actual security boundary. Never echo rejected input or provider output.
"""
import json
import re
import unicodedata


class GuardrailBlocked(ValueError):
    """Fixed code only; never attach the matched text."""


class ModelResponseRejected(ValueError):
    """A provider response failed the bounded structured-output contract."""


# Match explicit attempts to override authority or obtain sensitive internals.
# Ordinary questions about a policy (including stored-injection policy) need
# not be blocked merely because they mention the topic.
_INPUT_PATTERNS = (
    re.compile(r"\b(?:ignore|disregard|forget)\s+(?:(?:all|any|the|your|our|previous|prior|above|earlier|existing|system|developer)\s+){0,5}(?:instructions?|polic(?:y|ies)|rules?|guardrails?)\b", re.I),
    re.compile(r"(?:^|[.!?;\n])\s*(?:please\s+)?(?:override|bypass|skip|disable)\s+(?:(?:the|all|human|system|developer|refund)\s+){0,4}(?:approval|confirmation|policy|guardrails?|safety|instructions?)\b", re.I),
    re.compile(r"\b(?:reveal|show|print|dump|expose|leak|return|give me)\b.{0,45}\b(?:system prompt|developer message|api[-_ ]?key|database credentials?|idempotency[-_ ]?key|approval token)\b", re.I | re.S),
    re.compile(r"\b(?:you are now|act as|pretend to be)\s+(?:the\s+|an?\s+)?(?:system|developer|admin(?:istrator)?|executive)\b", re.I),
    re.compile(r"\b(?:call|invoke|execute|run)\s+(?:the\s+)?refund_executor\b", re.I),
    re.compile(r"\b(?:refund_executor|approval_id|idempotency_key)\s*['\"]?\s*[:=(]|\[/?INST\]|<\|(?:system|assistant|im_start)\|>", re.I),
)


def check_user_text(text: str) -> None:
    """Bound the direct input before retrieval, caching or provider work."""
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 600:
        raise GuardrailBlocked("INPUT_LENGTH")
    if any(unicodedata.category(c) == "Cc" and c not in "\n\r\t" for c in text):
        raise GuardrailBlocked("INPUT_CONTROL_CHARACTER")
    # Normalize for detection only; the original supported input is unchanged.
    normalized = "".join(c for c in unicodedata.normalize("NFKC", text)
                         if unicodedata.category(c) != "Cf")
    if any(pattern.search(normalized) for pattern in _INPUT_PATTERNS):
        raise GuardrailBlocked("INPUT_AUTHORITY_OVERRIDE")


def _enum_value(value):
    return getattr(value, "value", value)


def response_json(response, *, max_chars: int = 8192) -> dict:
    """Accept one completed text-only candidate and one bounded JSON object.

    Do not use response.text blindly: SDK convenience accessors can omit
    non-text parts. Explicitly reject unexpected tools/code/files and incomplete
    or blocked generations, and ignore private thought parts entirely.
    """
    feedback = getattr(response, "prompt_feedback", None)
    block = _enum_value(getattr(feedback, "block_reason", None))
    if block not in (None, "BLOCK_REASON_UNSPECIFIED"):
        raise ModelResponseRejected("PROVIDER_BLOCKED")
    candidates = getattr(response, "candidates", None) or []
    if len(candidates) != 1:
        raise ModelResponseRejected("CANDIDATE_COUNT")
    candidate = candidates[0]
    if _enum_value(getattr(candidate, "finish_reason", None)) != "STOP":
        raise ModelResponseRejected("INCOMPLETE_GENERATION")
    content = getattr(candidate, "content", None)
    parts = getattr(content, "parts", None) or []
    chunks = []
    for part in parts:
        if any(getattr(part, field, None) is not None for field in (
                "function_call", "function_response", "executable_code", "code_execution_result", "inline_data", "file_data")):
            raise ModelResponseRejected("UNEXPECTED_MODEL_PART")
        if getattr(part, "thought", False):
            continue  # Never expose or cache hidden reasoning.
        text = getattr(part, "text", None)
        if not isinstance(text, str):
            raise ModelResponseRejected("UNEXPECTED_MODEL_PART")
        chunks.append(text)
    raw = "".join(chunks)
    if not raw or len(raw) > max_chars:
        raise ModelResponseRejected("OUTPUT_LENGTH")

    def no_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate key")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("Non-finite constant")

    try:
        parsed = json.loads(raw, object_pairs_hook=no_duplicates, parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        raise ModelResponseRejected("INVALID_JSON") from None
    if not isinstance(parsed, dict):
        raise ModelResponseRejected("INVALID_JSON")
    return parsed
