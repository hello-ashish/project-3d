from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from datetime import datetime, timezone

request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

_SECRET_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(
            r'((?:api_?key|password|secret|token|cookie|session_?id|authorization)\s*[=:]\s*["\']?)([^\s"\',;]+)',
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
]


def redact_secrets(text: str) -> str:
    """Scrub credentials, bearer tokens, passwords, and API keys from log strings."""
    sanitized = text
    for pattern, repl in _SECRET_PATTERNS:
        sanitized = pattern.sub(repl, sanitized)
    return sanitized


class StructuredFormatter(logging.Formatter):
    """Emits JSON log lines in production or clean structured lines in dev."""

    def __init__(self, json_output: bool = False) -> None:
        super().__init__()
        self.json_output = json_output

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now(timezone.utc).isoformat()
        req_id = request_id_ctx.get()
        msg = redact_secrets(record.getMessage())
        if self.json_output:
            payload = {
                "timestamp": ts,
                "level": record.levelname,
                "logger": record.name,
                "message": msg,
                "requestId": req_id,
            }
            if record.exc_info:
                payload["exception"] = redact_secrets(self.formatException(record.exc_info))
            return json.dumps(payload)

        req_part = f" [req={req_id}]" if req_id else ""
        base = f"{ts} | {record.levelname:<8} | {record.name}{req_part} | {msg}"
        if record.exc_info:
            return f"{base}\n{redact_secrets(self.formatException(record.exc_info))}"
        return base


def configure_logging(level: str = "INFO", environment: str = "development") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredFormatter(json_output=(environment == "production")))
    root.handlers.clear()
    root.addHandler(handler)

    for noisy in ("uvicorn.access",):
        logging.getLogger(noisy).setLevel(level.upper())
