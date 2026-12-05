import logging

logger = logging.getLogger(__name__)


def record_hash(yacht_id: str, hash: str) -> None:
    """Placeholder for future chain integration; currently records only a local log event."""
    logger.info("record_hash placeholder invoked for yacht_id=%s", yacht_id)
