import logging
import re
import sys
from typing import Optional

from config.settings import get_settings

_SECRET_PATTERNS = [
    re.compile(r"(mongodb(?:\+srv)?://[^:]+:)([^@]+)(@)", re.IGNORECASE),
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(\d{8,12}:[A-Za-z0-9_\-]{30,})"),
]


class SecretRedactingFilter(logging.Filter):
    """Redacts API keys, bot tokens, and database passwords from log output."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pat in _SECRET_PATTERNS:
            if pat.groups == 3:
                msg = pat.sub(r"\1***REDACTED***\3", msg)
            else:
                msg = pat.sub("***REDACTED***", msg)
        settings = get_settings()
        for secret in (settings.SEARCH_API_KEY, settings.SEARCH_API_KEY_SERPER, settings.SEARCH_API_KEY_TAVILY, settings.GEMINI_API_KEY, settings.TELEGRAM_BOT_TOKEN, settings.MONGODB_URI):
            if secret:
                msg = msg.replace(secret, "***REDACTED***")
        record.msg = msg
        record.args = ()
        return True


def get_logger(name: Optional[str] = None) -> logging.Logger:
    settings = get_settings()
    logger = logging.getLogger(name or "placement_ai")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        handler.addFilter(SecretRedactingFilter())
        logger.addHandler(handler)
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    logger.setLevel(level)
    return logger
