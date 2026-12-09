"""One-line structured JSON logging."""

import json
import logging
import os
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload = {"@timestamp": datetime.now(timezone.utc).isoformat(), "level": record.levelname.lower(), "service": self.service, "event": record.getMessage(), "pod": os.getenv("HOSTNAME", "local"), "build_sha": os.getenv("GIT_SHA", "dev")}
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, separators=(",", ":"))


def configure_logging(service: str = "coordinator") -> logging.Logger:
    logger = logging.getLogger(f"riskforge.{service}")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter(service))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger

