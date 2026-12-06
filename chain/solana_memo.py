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
    """Solana 관련 작업을 거절하거나 실패했을 때 내는 오류입니다.

    노드가 요청을 거절한 경우, 트랜잭션이 실패한 경우, 허용되지 않은 RPC 주소를
    설정한 경우에 발생합니다.
    """


def keypair_path() -> Path:
    """서비스 지갑 파일 경로를 돌려줍니다.

    Returns:
        환경변수 ``AHOY_SOLANA_KEYPAIR`` 가 있으면 그 경로(테스트에서 사용),
        없으면 ``DEFAULT_KEYPAIR_PATH``. 파일 존재 여부는 확인하지 않습니다.
    """
    return Path(os.environ.get("AHOY_SOLANA_KEYPAIR", DEFAULT_KEYPAIR_PATH))


def rpc_url() -> str:
    """접속할 Solana 노드 주소를 돌려줍니다.

    실수로 메인넷(진짜 돈)에 쓰는 것을 막는 안전장치가 있습니다. 다만 URL 문자열에
    ``devnet``, ``localhost``, ``127.0.0.1`` 중 하나가 들어 있는지만 보는 간단한 검사입니다.

    Returns:
        환경변수 ``AHOY_SOLANA_RPC_URL`` 의 값, 없으면 ``DEVNET_RPC_URL``.

    Raises:
        ChainError: devnet 이나 로컬 validator 주소로 보이지 않는 경우.
    """
    url = os.environ.get("AHOY_SOLANA_RPC_URL", DEVNET_RPC_URL)
    # Guard against accidentally pointing at mainnet: devnet or a local validator only.
    if "devnet" not in url and "localhost" not in url and "127.0.0.1" not in url:
        raise ChainError("Only devnet or a local validator is allowed.")
    return url


def load_keypair(path: Path) -> Keypair:
    """지갑 파일을 읽어 ``Keypair`` (공개키+비밀키 묶음)로 돌려줍니다.

    Args:
        path: 지갑 파일 경로. 내용은 숫자 64개짜리 JSON 배열입니다
            (``solana-keygen`` 과 같은 형식, ``chain/keygen.py`` 가 만듭니다).

    Returns:
        서명에 사용할 ``Keypair``. 비밀키가 들어 있으니 로그에 남기지 마세요.

    Raises:
        OSError: 파일을 읽을 수 없는 경우.
        ValueError: JSON 이 아니거나 키 형식이 틀린 경우.
    """
    secret = json.loads(path.read_text(encoding="utf-8"))
    return Keypair.from_bytes(bytes(secret))


def memo_text(yacht_id: str, sha256_hex: str) -> str:
    """체인에 남길 메모 문자열을 만듭니다.

    Args:
        yacht_id: 요트 ID.
        sha256_hex: 서류 파일의 SHA-256 (16진수 64자).

    Returns:
        ``ahoy:v1:<요트ID>:<해시>`` 형식의 문자열.
    """
    return f"{MEMO_PREFIX}:{yacht_id}:{sha256_hex}"


def memo_instruction(payer: Keypair, memo: str) -> Instruction:
    """Memo 프로그램에 보낼 명령(instruction) 1개를 만듭니다.

    명령이란 (어느 프로그램에, 어떤 데이터를, 어떤 계정과 함께) 보낼지를 담은 것입니다.
    Memo 는 함께 넘긴 계정이 서명했는지 확인하므로 우리 지갑을 서명자로 넣습니다.
    ``solana_token.py`` 도 요트 토큰을 발행할 때 이 함수를 씁니다.

    Args:
        payer: 서명자로 넣을 지갑.
        memo: 남길 메모 문자열 (UTF-8 로 인코딩됩니다).

    Returns:
        트랜잭션에 넣을 ``Instruction``.
    """
    return Instruction(
        MEMO_PROGRAM_ID,
        memo.encode("utf-8"),
        [AccountMeta(payer.pubkey(), is_signer=True, is_writable=True)],
    )


def build_memo_transaction(payer: Keypair, memo: str, blockhash: Hash) -> Transaction:
    """Memo 명령 1개짜리 트랜잭션을 만들고 우리 지갑으로 서명합니다.

    Args:
        payer: 수수료(아주 적은 SOL)를 내고 서명하는 지갑.
        memo: 남길 메모 문자열.
        blockhash: 최근 블록 번호표. 트랜잭션은 약 1~2분 안에 보내야 유효합니다
            (재전송 공격 방지).

    Returns:
        서명까지 끝난 ``Transaction``. 아직 전송하지는 않은 상태입니다.
    """
    instruction = memo_instruction(payer, memo)
    message = Message.new_with_blockhash([instruction], payer.pubkey(), blockhash)
    return Transaction([payer], message, blockhash)


class SolanaRpc:
    """Solana 노드와 대화하는 작은 JSON-RPC 클라이언트입니다.

    모든 요청은 ``{"method": "이름", "params": [...]}`` 를 POST 하고 ``result`` 를 받습니다.
    테스트에서는 ``client`` 에 가짜 서버를 넣어 실제 네트워크 없이 검사합니다.

    Attributes:
        url: 접속할 노드 주소.
        client: 요청을 보내는 ``httpx.Client``.
    """

    def __init__(self, url: str, client: httpx.Client | None = None):
        """클라이언트를 만듭니다.

        Args:
            url: 노드 주소. 메인넷 방지 검사는 ``rpc_url()`` 이 하므로, 여기에는
                검사를 거친 주소를 넣어야 합니다.
            client: 사용할 HTTP 클라이언트. 없으면 타임아웃 20초짜리를 새로 만듭니다.
        """
        self.url = url
        self.client = client or httpx.Client(timeout=20)

    def call(self, method: str, params: list):
        """JSON-RPC 요청을 1번 보냅니다. 아래 메서드들은 모두 이 함수를 거칩니다.

        Args:
            method: RPC 메서드 이름 (예: ``getBalance``).
            params: 메서드에 넘길 인자 목록.

        Returns:
            응답의 ``result`` 값. 형태는 메서드마다 다릅니다.

        Raises:
            ChainError: 노드가 ``error`` 를 돌려준 경우.
            httpx.HTTPError: 연결 실패, 타임아웃, HTTP 오류 상태인 경우.
        """
        response = self.client.post(
            self.url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        )
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise ChainError(f"{method} failed: {body['error'].get('message', body['error'])}")
        return body["result"]

    def latest_blockhash(self) -> Hash:
        """최근 blockhash 를 받아옵니다 (트랜잭션을 만들 때 필요).

        Returns:
            ``confirmed`` 수준의 최신 blockhash.
        """
        result = self.call("getLatestBlockhash", [{"commitment": "confirmed"}])
        return Hash.from_string(result["value"]["blockhash"])

    def send_transaction(self, transaction: Transaction) -> str:
        """서명된 트랜잭션을 보내고 서명(트랜잭션 ID)을 돌려받습니다.

        노드가 먼저 시뮬레이션(preflight)해 보고 실패할 트랜잭션이면 바로 거절합니다.
        확정까지 기다리지는 않으므로 필요하면 ``wait_confirmed`` 를 이어서 부르세요.

        Args:
            transaction: 서명까지 끝난 트랜잭션.

        Returns:
            트랜잭션 서명 문자열.

        Raises:
            ChainError: 노드가 트랜잭션을 거절한 경우.
        """
        encoded = base64.b64encode(bytes(transaction)).decode("ascii")
        return self.call(
            "sendTransaction",
            [encoded, {"encoding": "base64", "preflightCommitment": "confirmed"}],
        )

    def balance(self, pubkey: Pubkey) -> int:
        """지갑 잔액을 조회합니다.

        Args:
            pubkey: 조회할 지갑 주소.

        Returns:
            lamport 단위 잔액 (1 SOL = 10억 lamport).
        """
        return self.call("getBalance", [str(pubkey), {"commitment": "confirmed"}])["value"]

    def request_airdrop(self, pubkey: Pubkey, lamports: int) -> str:
        """devnet 무료 SOL(airdrop)을 요청합니다. 테스트용이며 자주 막힙니다.

        Args:
            pubkey: SOL 을 받을 지갑 주소.
            lamports: 요청할 양 (lamport 단위).

        Returns:
            airdrop 트랜잭션 서명.

        Raises:
            ChainError: 노드가 요청을 거절한 경우.
            httpx.HTTPError: 요청 제한(429) 같은 HTTP 오류인 경우.
        """
        return self.call("requestAirdrop", [str(pubkey), lamports])

    def wait_confirmed(self, signature: str, timeout: float = 60, interval: float = 2) -> bool:
        """트랜잭션이 확정(confirmed)될 때까지 주기적으로 확인하며 기다립니다.

        호출한 스레드를 멈추고(blocking) 기다립니다.

        Args:
            signature: 확인할 트랜잭션 서명.
            timeout: 최대 대기 시간(초).
            interval: 확인 간격(초).

        Returns:
            시간 안에 ``confirmed`` 또는 ``finalized`` 가 되면 ``True``, 아니면 ``False``.
            ``False`` 는 실패가 확정됐다는 뜻이 아니라 아직 모른다는 뜻입니다.

        Raises:
            ChainError: 트랜잭션이 체인에서 실패한 경우.
        """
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

    ``chain.record_hash`` 와 ``chain/devnet_check.py`` 가 호출합니다. ``record_hash`` 와
    달리 오류를 삼키지 않고 그대로 던집니다.

    Args:
        yacht_id: 요트 ID.
        sha256_hex: 서류 파일의 SHA-256 (16진수 64자).
        rpc: 사용할 RPC 클라이언트. 없으면 ``rpc_url()`` 로 만듭니다.
        payer: 서명할 지갑. 없으면 ``keypair_path()`` 에서 읽습니다.

    Returns:
        트랜잭션 서명. 확정(confirmed)까지는 기다리지 않습니다.

    Raises:
        ChainError: RPC 주소가 허용되지 않거나 노드가 거절한 경우.
        httpx.HTTPError: 네트워크 오류인 경우.
        OSError: 지갑 파일을 읽을 수 없는 경우.
    """
    payer = payer or load_keypair(keypair_path())
    rpc = rpc or SolanaRpc(rpc_url())
    transaction = build_memo_transaction(
        payer, memo_text(yacht_id, sha256_hex), rpc.latest_blockhash()
    )
    return rpc.send_transaction(transaction)


def explorer_url(signature: str) -> str:
    """브라우저에서 트랜잭션을 볼 수 있는 Solana Explorer 주소를 만듭니다.

    Args:
        signature: 트랜잭션 서명.

    Returns:
        devnet 용 Explorer URL.
    """
    return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"


def read_memo(signature: str, rpc: SolanaRpc | None = None) -> str | None:
    """트랜잭션에 실린 Memo 문자열을 체인에서 다시 읽어 옵니다 (원본 대조용).

    Args:
        signature: ``send_memo`` 가 돌려준 트랜잭션 서명.
        rpc: 사용할 RPC 클라이언트. 없으면 ``rpc_url()`` 로 만듭니다.

    Returns:
        Memo 문자열. 트랜잭션이 아직 없거나 Memo 가 없으면 ``None``.
    """
    rpc = rpc or SolanaRpc(rpc_url())
    result = rpc.call(
        "getTransaction",
        [signature, {"encoding": "jsonParsed", "commitment": "confirmed",
                     "maxSupportedTransactionVersion": 0}],
    )
    if not result:
        return None
    for instruction in result["transaction"]["message"]["instructions"]:
        if instruction.get("programId") == str(MEMO_PROGRAM_ID):
            return instruction.get("parsed")
    return None
