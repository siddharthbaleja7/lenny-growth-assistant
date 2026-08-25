# Structured (JSON) logging via structlog. Every event carries session_id/provider/latency_ms/
# outcome as first-class fields rather than being interpolated into a free-text message, so
# logs can be grepped/filtered by field — required for diagnosing model, retrieval, DB, and
# artifact-rendering failures per architecture.md's Observability section.

import logging

import structlog


def configure_logging(level: str = "INFO") -> None:
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level.upper(), logging.INFO)),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str):
    return structlog.get_logger(name)
