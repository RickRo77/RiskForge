"""One-line structured JSON logging."""

import json
import logging
import os
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"@timestamp": datetime.now(timezone.utc).isoformat(), "level": record.levelname.lower(), "service": "coordinator", "event": record.getMessage(), "pod": os.getenv("HOSTNAME", "local"), "build_sha": os.getenv("GIT_SHA", "dev")}
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, separators=(",", ":"))


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("riskforge")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger

