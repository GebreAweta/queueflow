import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

_REDACT_PATTERNS = [
    re.compile(r"(?i)(password|secret|token|authorization|cookie|api_key|email|phone)=([^\s,&;]+)"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"),
]

_SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "secret",
    "secret_key",
    "token",
    "access_token",
    "refresh_token",
    "csrf_token",
    "authorization",
    "cookie",
    "api_key",
    "phone",
    "phone_number",
    "email",
    "encryption_key",
    "telegram_bot_token",
}


def redact_string(value: str) -> str:
    result = value
    result = _REDACT_PATTERNS[0].sub(r"\1=[REDACTED]", result)
    result = _REDACT_PATTERNS[1].sub("Bearer [REDACTED]", result)
    return result


def redact_dict(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in _SENSITIVE_KEYS:
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = redact_dict(v)
        elif isinstance(v, str):
            cleaned[k] = redact_string(v)
        else:
            cleaned[k] = v
    return cleaned


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
        }
        if hasattr(record, "request_id"):
            payload["request_id"] = record.request_id
        if hasattr(record, "organization_id"):
            payload["organization_id"] = str(record.organization_id)
        if hasattr(record, "extra_fields") and isinstance(record.extra_fields, dict):
            payload.update(redact_dict(record.extra_fields))
        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
