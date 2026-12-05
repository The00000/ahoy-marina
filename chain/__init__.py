"""Chain integration. The app only calls record_hash and never sees chain internals."""

import logging

logger = logging.getLogger(__name__)


def record_hash(yacht_id: str, hash: str) -> str | None:
    """Record a document hash on chain and return the transaction signature.

    Returns None (and logs why) when no wallet is configured or the chain call
    fails, so document uploads keep working without the chain.
    """
    from chain import solana_memo

    if not solana_memo.keypair_path().is_file():
        logger.info("record_hash skipped: no wallet configured (yacht_id=%s)", yacht_id)
        return None
    try:
        signature = solana_memo.send_memo(yacht_id, hash)
    except Exception as error:  # never let the chain break an upload
        logger.warning("record_hash failed for yacht_id=%s: %s", yacht_id, type(error).__name__)
        return None
    logger.info("record_hash sent for yacht_id=%s signature=%s", yacht_id, signature)
    return signature
