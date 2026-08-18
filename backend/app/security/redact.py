from __future__ import annotations

import re
from typing import Any

from app.config import Settings
from app.domain.enums import CapturePolicy

SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "token",
    "authorization",
    "api_key",
    "apikey",
    "secret",
    "cookie",
    "ssn",
    "credit_card",
    "creditcard",
    "bearer",
)

JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
PEM_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
REDACTED = "[REDACTED]"
TRUNCATED_MARK = "[TRUNCATED]"


def _key_is_sensitive(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS)


def _redact_string(value: str, patterns: list[re.Pattern[str]], max_len: int) -> str:
    redacted = value
    if PEM_RE.search(redacted):
        return REDACTED
    redacted = JWT_RE.sub(REDACTED, redacted)
    for pattern in patterns:
        redacted = pattern.sub(REDACTED, redacted)
    if len(redacted) > max_len:
        return redacted[:max_len] + TRUNCATED_MARK
    return redacted


def _walk(
    value: Any,
    patterns: list[re.Pattern[str]],
    max_len: int,
    parent_key: str | None = None,
) -> Any:
    if parent_key is not None and _key_is_sensitive(parent_key):
        return REDACTED
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in {"authorization", "proxy-authorization"}:
                continue
            cleaned[str(key)] = _walk(item, patterns, max_len, str(key))
        return cleaned
    if isinstance(value, list):
        return [_walk(item, patterns, max_len, parent_key) for item in value]
    if isinstance(value, str):
        return _redact_string(value, patterns, max_len)
    return value


def _apply_capture_policy(
    data: dict[str, Any],
    policy: CapturePolicy,
    allow_full: bool,
) -> dict[str, Any]:
    if policy is CapturePolicy.NONE:
        drop = {"input", "output", "input_metadata", "output_metadata", "args", "kwargs"}
        return {k: v for k, v in data.items() if k not in drop}
    if policy is CapturePolicy.FULL and not allow_full:
        policy = CapturePolicy.METADATA_ONLY
    if policy is CapturePolicy.METADATA_ONLY:
        stripped = dict(data)
        for raw_key in ("input", "output", "args", "kwargs", "body", "headers"):
            stripped.pop(raw_key, None)
        return stripped
    return data


def redact_envelope(payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    patterns = [re.compile(p) for p in settings.custom_pattern_list()]
    data = payload.get("data") or {}
    policy_raw = data.get("capture_policy", CapturePolicy.METADATA_ONLY.value)
    try:
        policy = CapturePolicy(policy_raw)
    except ValueError:
        policy = CapturePolicy.METADATA_ONLY
    payload = dict(payload)
    payload["data"] = _apply_capture_policy(dict(data), policy, settings.allow_full_capture)
    redacted = _walk(payload, patterns, settings.max_string_length)
    encoded = __import__("json").dumps(redacted, default=str)
    if len(encoded.encode("utf-8")) > settings.max_event_bytes:
        omitted = len(encoded.encode("utf-8")) - settings.max_event_bytes
        redacted["data"] = {
            **(redacted.get("data") or {}),
            "_truncated": True,
            "_omitted_bytes": omitted,
        }
        # Drop bulky metadata if still over limit
        meta = redacted.get("metadata") or {}
        if isinstance(meta, dict) and meta:
            redacted["metadata"] = {"_truncated": True, "_omitted_bytes": omitted}
    if not isinstance(redacted, dict):
        return {"_truncated": True}
    return redacted
