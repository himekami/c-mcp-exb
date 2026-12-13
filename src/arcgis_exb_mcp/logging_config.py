from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from arcgis_exb_mcp.guardrails.loader import LoggingGuardrails


def setup_logging(cfg: LoggingGuardrails) -> logging.Logger:
    log_path = Path(cfg.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("arcgis_exb_mcp")
    logger.setLevel(getattr(logging, cfg.level.upper(), logging.INFO))
    logger.handlers.clear()

    handler = RotatingFileHandler(
        log_path,
        maxBytes=cfg.rotate_mb * 1024 * 1024,
        backupCount=cfg.backup_count,
        encoding="utf-8",
    )
    class _SessionFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            if not hasattr(record, "session_id"):
                record.session_id = "-"
            return super().format(record)

    formatter = _SessionFormatter(
        "%(asctime)s %(levelname)s %(name)s session=%(session_id)s %(message)s",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    logger.addHandler(stream)

    return logger


class SessionLogAdapter(logging.LoggerAdapter):
    def process(self, msg: str, kwargs: dict) -> tuple[str, dict]:
        extra = kwargs.setdefault("extra", {})
        extra.setdefault("session_id", self.extra.get("session_id", "-"))
        return msg, kwargs