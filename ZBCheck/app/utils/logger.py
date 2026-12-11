"""Logging configuration with basic secret redaction."""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


_SECRET_PATTERNS = (
    # Windows product keys, including masked variants.
    (re.compile(r"\b(?:[A-Z0-9]{5}-){4}[A-Z0-9]{5}\b", re.IGNORECASE), "<product-key-redacted>"),
    # ZBCheck / Cloudflare share links contain their bearer token in the path.
    (
        re.compile(r"(https://[a-z0-9-]+\.trycloudflare\.com/r/)[A-Za-z0-9_-]+"),
        r"\1<token-redacted>",
    ),
    (re.compile(r"(/r/)[A-Za-z0-9_-]{20,}"), r"\1<token-redacted>"),
    (re.compile(r"(?i)\b(bearer|token|secret|password)\s*[:=]\s*\S+"), r"\1=<redacted>"),
)


class RedactionFilter(logging.Filter):
    """Remove values that must never reach the local log file."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        redacted = message
        for pattern, replacement in _SECRET_PATTERNS:
            redacted = pattern.sub(replacement, redacted)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(logs_dir: Path, *, debug: bool = False) -> logging.Logger:
    """Configure a rotating UTF-8 log file and a console handler in development."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("zbcheck")
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    logger.propagate = False

    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        logs_dir / "zbcheck.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(RedactionFilter())
    logger.addHandler(file_handler)

    if not getattr(sys, "frozen", False):
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.addFilter(RedactionFilter())
        logger.addHandler(console_handler)

    logger.debug("Logging initialised at %s", logs_dir / "zbcheck.log")
    return logger
