"""Solana 공통 도구 + 서류 해시 Memo 기록.

여기 있는 것:
  - 지갑 읽기(load_keypair), 접속 주소(rpc_url)
  - Solana 노드와 대화하는 SolanaRpc (JSON-RPC 를 httpx 로 직접 호출)
  - Memo 트랜잭션 만들기/보내기(send_memo)

Memo 프로그램이란? Solana 에 이미 올라가 있는 공용 프로그램으로, 트랜잭션에
글자를 남겨 줍니다. 우리는 "ahoy:v1:<요트ID>:<해시>" 를 남겨 "이 시각에 이 해시가
있었다"는 증거를 체인에 박습니다. 직접 스마트컨트랙트를 배포할 필요가 없습니다.

지갑 비밀키는 /secrets 아래 파일에서만 읽고, 로그·화면·반환값으로 내보내지 않습니다.
"""

import base64
import json
import logging
import os
import time
from pathlib import Path

import httpx
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import Message
from solders.pubkey import Pubkey
from solders.transaction import Transaction

logger = logging.getLogger(__name__)

# devnet = 테스트용 Solana 네트워크 (돈 가치 없는 SOL 사용)
DEVNET_RPC_URL = "https://api.devnet.solana.com"
# Solana 공용 Memo 프로그램의 주소 (모든 네트워크에서 같음)
MEMO_PROGRAM_ID = Pubkey.from_string("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr")
# 서비스 지갑 파일. 서버의 /home/to/ahoy-secrets 가 컨테이너의 /secrets 로 연결됨
DEFAULT_KEYPAIR_PATH = Path("/secrets/solana-devnet.json")
# Memo 글자의 머리말. 나중에 형식을 바꾸면 v2 로 올려 구분
MEMO_PREFIX = "ahoy:v1"


class ChainError(RuntimeError):
    """Solana 노드가 요청을 거절했거나 트랜잭션이 실패했을 때 내는 오류."""


def keypair_path() -> Path:
    """지갑 파일 경로. 환경변수 AHOY_SOLANA_KEYPAIR 가 있으면 그 값 (테스트용)."""
    return Path(os.environ.get("AHOY_SOLANA_KEYPAIR", DEFAULT_KEYPAIR_PATH))


def rpc_url() -> str:
    """접속할 Solana 노드 주소. devnet/로컬이 아니면 오류 (실수로 메인넷에 쓰는 것 방지)."""
    url = os.environ.get("AHOY_SOLANA_RPC_URL", DEVNET_RPC_URL)
    # Guard against accidentally pointing at mainnet: devnet or a local validator only.
    if "devnet" not in url and "localhost" not in url and "127.0.0.1" not in url:
        raise ChainError("Only devnet or a local validator is allowed.")
    return url


def load_keypair(path: Path) -> Keypair:
    """지갑 파일을 읽어 Keypair(공개키+비밀키 묶음)로 돌려줍니다.

    파일 형식: 숫자 64개 배열 (solana-keygen 과 같은 형식, chain/keygen.py 가 만듦)
    """
    secret = json.loads(path.read_text(encoding="utf-8"))
    return Keypair.from_bytes(bytes(secret))


def memo_text(yacht_id: str, sha256_hex: str) -> str:
    """체인에 남길 글자를 만듭니다. 예: ahoy:v1:3f2a...:9b1c...(해시 64자)"""
    return f"{MEMO_PREFIX}:{yacht_id}:{sha256_hex}"


def memo_instruction(payer: Keypair, memo: str) -> Instruction:
    """Memo 프로그램에 보낼 명령(instruction) 1개를 만듭니다.

    명령 = (어느 프로그램에, 어떤 데이터를, 어떤 계정과 함께) 보낼지.
    Memo 는 함께 넘긴 계정이 서명했는지 확인하므로 우리 지갑을 서명자로 넣습니다.
    (solana_token.py 도 요트 토큰 발행 때 이 함수를 씁니다)
    """
    return Instruction(
        MEMO_PROGRAM_ID,
        memo.encode("utf-8"),
        [AccountMeta(payer.pubkey(), is_signer=True, is_writable=True)],
    )


def build_memo_transaction(payer: Keypair, memo: str, blockhash: Hash) -> Transaction:
    """Memo 명령 1개짜리 트랜잭션을 만들고 우리 지갑으로 서명합니다.

    blockhash: 최근 블록 번호표. 트랜잭션은 약 1~2분 안에 보내야 유효합니다 (재전송 공격 방지).
    payer: 수수료(아주 적은 SOL)를 내는 지갑.
    """
    instruction = memo_instruction(payer, memo)
    message = Message.new_with_blockhash([instruction], payer.pubkey(), blockhash)
    return Transaction([payer], message, blockhash)


class SolanaRpc:
    """Solana 노드와 대화하는 작은 클라이언트.

    모든 요청은 JSON-RPC 형식: {"method": "이름", "params": [...]} 를 POST 하고 "result" 를 받음.
    테스트에서는 client 에 가짜 서버를 넣어 실제 네트워크 없이 검사합니다.
    """

    def __init__(self, url: str, client: httpx.Client | None = None):
        self.url = url
        self.client = client or httpx.Client(timeout=20)

    def call(self, method: str, params: list):
        """JSON-RPC 요청 1번. 노드가 error 를 주면 ChainError."""
        response = self.client.post(
            self.url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        )
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise ChainError(f"{method} failed: {body['error'].get('message', body['error'])}")
        return body["result"]

    def latest_blockhash(self) -> Hash:
        """최근 blockhash 를 받아옵니다 (트랜잭션을 만들 때 필요)."""
        result = self.call("getLatestBlockhash", [{"commitment": "confirmed"}])
        return Hash.from_string(result["value"]["blockhash"])

    def send_transaction(self, transaction: Transaction) -> str:
        """서명된 트랜잭션을 보내고 서명(트랜잭션 ID)을 돌려받습니다.

        노드가 먼저 시뮬레이션(preflight)해 보고 실패할 트랜잭션이면 바로 거절합니다.
        """
        encoded = base64.b64encode(bytes(transaction)).decode("ascii")
        return self.call(
            "sendTransaction",
            [encoded, {"encoding": "base64", "preflightCommitment": "confirmed"}],
        )

    def balance(self, pubkey: Pubkey) -> int:
        """지갑 잔액(lamport 단위, 1 SOL = 10억 lamport)."""
        return self.call("getBalance", [str(pubkey), {"commitment": "confirmed"}])["value"]

    def request_airdrop(self, pubkey: Pubkey, lamports: int) -> str:
        """devnet 무료 SOL 요청 (테스트용, 자주 막힘)."""
        return self.call("requestAirdrop", [str(pubkey), lamports])

    def wait_confirmed(self, signature: str, timeout: float = 60, interval: float = 2) -> bool:
        """트랜잭션이 확정(confirmed)될 때까지 2초마다 확인. 시간 안에 되면 True."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            statuses = self.call(
                "getSignatureStatuses", [[signature], {"searchTransactionHistory": True}]
            )["value"]
            status = statuses[0]
            if status and status.get("err"):
                raise ChainError(f"transaction failed: {status['err']}")
            if status and status.get("confirmationStatus") in {"confirmed", "finalized"}:
                return True
            time.sleep(interval)
        return False


def send_memo(yacht_id: str, sha256_hex: str, rpc: SolanaRpc | None = None,
              payer: Keypair | None = None) -> str:
    """서류 해시를 Memo 로 체인에 기록하고 서명을 돌려줍니다.

    순서: 지갑 읽기 → 최근 blockhash 받기 → Memo 트랜잭션 만들기·서명 → 보내기
    호출하는 곳: chain/__init__.py record_hash, chain/try_devnet.py
    rpc, payer 는 테스트에서 가짜를 넣을 때만 씁니다.
    """
    payer = payer or load_keypair(keypair_path())
    rpc = rpc or SolanaRpc(rpc_url())
    transaction = build_memo_transaction(
        payer, memo_text(yacht_id, sha256_hex), rpc.latest_blockhash()
    )
    return rpc.send_transaction(transaction)


def explorer_url(signature: str) -> str:
    """브라우저에서 트랜잭션을 볼 수 있는 Solana Explorer 주소 (devnet)."""
    return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"
