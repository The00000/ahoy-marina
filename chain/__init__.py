"""chain 패키지의 입구. app/ 은 여기 있는 함수만 부릅니다.

    app/main.py register_yacht ──▶ create_yacht_token(yacht_id, 정원, hash) ──▶ solana_token.mint_yacht_token
    app/main.py 서류·출항·입항·승객 인원 ──▶ record_hash(yacht_id, hash)  ──▶ solana_memo.send_memo
    app/main.py 정원 변경 ──▶ record_capacity(yacht_id, n) ──▶ solana_memo.send_memo
    app/main.py 공개 원본 ───────▶ service_wallet_address()      ──▶ solana_memo.load_keypair
    chain/devnet_check.py ──────▶ read_recorded_hash(yacht_id, sig) ─▶ solana_memo.read_memo

공통 규칙:
  - 지갑 파일(/secrets/solana-devnet.json)이 없으면 아무것도 안 하고 None
  - 블록체인 오류가 나도 예외를 밖으로 던지지 않고 None (등록·업로드가 깨지지 않게)
  - 로그에는 요트 ID, 주소, 서명만 남기고 지갑 비밀키는 절대 남기지 않음
"""

import logging

logger = logging.getLogger(__name__)


def record_hash(yacht_id: str, hash: str) -> str | None:
    """서류·출항·입항·승객 인원의 기록 지문을 Solana devnet 에 Memo 로 남깁니다.

    실제 전송은 ``solana_memo.send_memo`` 가 합니다. 저장이 체인 때문에 깨지면 안 되므로
    블록체인 오류는 로그만 남기고 삼킵니다.

    Args:
        yacht_id: 요트 ID.
        hash: 기록 원본의 SHA-256 (16진수 64자).

    Returns:
        성공하면 트랜잭션 서명, 지갑이 없거나 전송에 실패하면 ``None``.
        서명을 받았다는 것은 전송됐다는 뜻이며, 확정(confirmed)까지는 확인하지 않습니다.
    """
    # 함수 안에서 import: 지갑이 없는 환경(테스트 등)에서도 app 이 가볍게 뜨도록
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


def record_capacity(yacht_id: str, capacity: int) -> str | None:
    """요트 정원을 ``ahoy:v1:capacity:<요트ID>:<정원>`` Memo 로 남깁니다. 실패하면 ``record_hash`` 처럼 ``None``.

    정원은 개인정보가 아니라서 해시로 가리지 않고, 탐색기에서 바로 읽히게 숫자 그대로 올립니다.
    """
    return record_hash(f"capacity:{yacht_id}", str(capacity))


def service_wallet_address() -> str | None:
    """기록을 올리는 서비스 지갑의 공개 주소. 지갑이 없거나 읽지 못하면 ``None``."""
    from chain import solana_memo

    if not solana_memo.keypair_path().is_file():
        return None
    try:
        return str(solana_memo.load_keypair(solana_memo.keypair_path()).pubkey())
    except Exception as error:  # 지갑 문제로 공개 확인 페이지가 깨지지 않게
        logger.warning("service_wallet_address failed: %s", type(error).__name__)
        return None


def read_recorded_hash(yacht_id: str, signature: str) -> str | None:
    """체인에 기록된 Memo 에서 해시를 다시 읽어 옵니다 ("원본과 대조" 용).

    읽기만 하므로 지갑이 필요 없습니다.

    Args:
        yacht_id: 요트 ID. Memo 가 이 요트의 것인지 확인합니다.
        signature: ``record_hash`` 가 돌려준 트랜잭션 서명.

    Returns:
        체인에 기록된 SHA-256. 트랜잭션을 못 찾거나, 다른 요트의 Memo 이거나,
        네트워크 오류면 ``None``.
    """
    from chain import solana_memo

    try:
        memo = solana_memo.read_memo(signature)
    except Exception as error:  # 대조 화면이 체인 오류로 깨지지 않게
        logger.warning("read_recorded_hash failed for yacht_id=%s: %s", yacht_id, type(error).__name__)
        return None
    prefix = f"{solana_memo.MEMO_PREFIX}:{yacht_id}:"
    if not memo or not memo.startswith(prefix):
        return None
    return memo[len(prefix):]


def create_yacht_token(yacht_id: str, capacity: int, hash: str) -> tuple[str, str] | None:
    """요트 1척에 토큰 1개(공급량 1)를 발행합니다. 같은 거래에 정원과 등록 원본의 지문을 남깁니다.

    ``app/main.py`` 의 ``register_yacht`` 가 호출하고, 실제 발행은
    ``solana_token.mint_yacht_token`` 이 합니다. 등록이 체인 때문에 깨지면 안 되므로
    블록체인 오류는 로그만 남기고 삼킵니다.

    Args:
        yacht_id: 요트 ID.
        capacity: 등록한 정원.
        hash: 등록 원본의 SHA-256 (16진수 64자).

    Returns:
        성공하면 ``(mint 주소, 트랜잭션 서명)``, 지갑이 없거나 전송에
        실패하면 ``None``. 트랜잭션 확정(confirmed)까지는 확인하지 않습니다.
    """
    from chain import solana_memo, solana_token

    if not solana_memo.keypair_path().is_file():
        logger.info("create_yacht_token skipped: no wallet configured (yacht_id=%s)", yacht_id)
        return None
    try:
        mint, signature = solana_token.mint_yacht_token(yacht_id, capacity, hash)
    except Exception as error:  # never let the chain break a registration
        logger.warning("create_yacht_token failed for yacht_id=%s: %s", yacht_id, type(error).__name__)
        return None
    logger.info("yacht token minted yacht_id=%s mint=%s signature=%s", yacht_id, mint, signature)
    return mint, signature
