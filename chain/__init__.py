"""chain 패키지의 입구. app/ 은 여기 있는 함수 두 개만 부릅니다.

    app/main.py register_yacht ──▶ create_yacht_token(yacht_id) ──▶ solana_token.mint_yacht_token
    app/main.py upload_document ─▶ record_hash(yacht_id, hash)  ──▶ solana_memo.send_memo

두 함수 공통 규칙:
  - 지갑 파일(/secrets/solana-devnet.json)이 없으면 아무것도 안 하고 None
  - 블록체인 오류가 나도 예외를 밖으로 던지지 않고 None (등록·업로드가 깨지지 않게)
  - 로그에는 요트 ID, 주소, 서명만 남기고 지갑 비밀키는 절대 남기지 않음
"""

import logging

logger = logging.getLogger(__name__)


def record_hash(yacht_id: str, hash: str) -> str | None:
    """서류 해시를 Solana devnet 에 Memo 로 기록합니다.

    입력: yacht_id(요트 ID), hash(서류 SHA-256, 16진수 64자)
    출력: 트랜잭션 서명(성공) 또는 None(지갑 없음/실패)
    호출하는 곳: app/main.py upload_document
    부르는 함수: solana_memo.send_memo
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


def create_yacht_token(yacht_id: str) -> str | None:
    """요트 1척에 토큰 1개(공급량 1)를 발행하고, 그 토큰의 mint 주소를 돌려줍니다.

    입력: yacht_id(요트 ID)
    출력: mint 주소(성공, 이 요트 토큰의 고유 주소) 또는 None(지갑 없음/실패)
    호출하는 곳: app/main.py register_yacht
    부르는 함수: solana_token.mint_yacht_token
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
