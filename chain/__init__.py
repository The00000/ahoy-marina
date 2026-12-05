"""Chain integration. The app only calls record_hash and never sees chain internals."""

import logging

logger = logging.getLogger(__name__)


def record_hash(yacht_id: str, hash: str, mint_address: str | None = None) -> str | None:
    """Record a document hash on chain and return the transaction signature.

    When the yacht has a token, the memo points at its mint address so the
    document is linked to that token; otherwise it falls back to the yacht id.

    Returns None (and logs why) when no wallet is configured or the chain call
    fails, so document uploads keep working without the chain.
    """
    from chain import solana_memo

    if not solana_memo.keypair_path().is_file():
        logger.info("record_hash skipped: no wallet configured (yacht_id=%s)", yacht_id)
        return None
    try:
        signature = solana_memo.send_memo(mint_address or yacht_id, hash)
    except Exception as error:  # never let the chain break an upload
        logger.warning("record_hash failed for yacht_id=%s: %s", yacht_id, type(error).__name__)
        return None
    logger.info("record_hash sent for yacht_id=%s signature=%s", yacht_id, signature)
    return signature


def create_yacht_token(yacht_id: str) -> str | None:
    """Mint one token for a yacht (supply 1) and return its mint address.

    Returns None (and logs why) when no wallet is configured or the chain call
    fails, so yacht registration keeps working without the chain.
    """
    from chain import solana_memo, solana_token

    if not solana_memo.keypair_path().is_file():
        logger.info("create_yacht_token skipped: no wallet configured (yacht_id=%s)", yacht_id)
        return None
    try:
        mint, signature = solana_token.mint_yacht_token(yacht_id)
    except Exception as error:  # never let the chain break a registration
        logger.warning("create_yacht_token failed for yacht_id=%s: %s", yacht_id, type(error).__name__)
        return None
    logger.info("yacht token minted yacht_id=%s mint=%s signature=%s", yacht_id, mint, signature)
    return mint
