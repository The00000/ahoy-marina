"""Record document hashes on Solana devnet with the SPL Memo program.

Only this module knows about Solana. The wallet key is read from a file under
/secrets and is never logged, printed or returned.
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

DEVNET_RPC_URL = "https://api.devnet.solana.com"
MEMO_PROGRAM_ID = Pubkey.from_string("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr")
DEFAULT_KEYPAIR_PATH = Path("/secrets/solana-devnet.json")
MEMO_PREFIX = "ahoy:v1"


class ChainError(RuntimeError):
    """Raised when the RPC node rejects a request."""


def keypair_path() -> Path:
    return Path(os.environ.get("AHOY_SOLANA_KEYPAIR", DEFAULT_KEYPAIR_PATH))


def rpc_url() -> str:
    url = os.environ.get("AHOY_SOLANA_RPC_URL", DEVNET_RPC_URL)
    # Guard against accidentally pointing at mainnet: devnet or a local validator only.
    if "devnet" not in url and "localhost" not in url and "127.0.0.1" not in url:
        raise ChainError("Only devnet or a local validator is allowed.")
    return url


def load_keypair(path: Path) -> Keypair:
    """Load a solana-keygen style JSON file (an array of 64 integers)."""
    secret = json.loads(path.read_text(encoding="utf-8"))
    return Keypair.from_bytes(bytes(secret))


def memo_text(yacht_ref: str, sha256_hex: str) -> str:
    """yacht_ref is the yacht token's mint address, or the yacht id if it has no token."""
    return f"{MEMO_PREFIX}:{yacht_ref}:{sha256_hex}"


def memo_instruction(payer: Keypair, memo: str) -> Instruction:
    return Instruction(
        MEMO_PROGRAM_ID,
        memo.encode("utf-8"),
        [AccountMeta(payer.pubkey(), is_signer=True, is_writable=True)],
    )


def build_memo_transaction(payer: Keypair, memo: str, blockhash: Hash) -> Transaction:
    instruction = memo_instruction(payer, memo)
    message = Message.new_with_blockhash([instruction], payer.pubkey(), blockhash)
    return Transaction([payer], message, blockhash)


class SolanaRpc:
    def __init__(self, url: str, client: httpx.Client | None = None):
        self.url = url
        self.client = client or httpx.Client(timeout=20)

    def call(self, method: str, params: list):
        response = self.client.post(
            self.url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        )
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise ChainError(f"{method} failed: {body['error'].get('message', body['error'])}")
        return body["result"]

    def latest_blockhash(self) -> Hash:
        result = self.call("getLatestBlockhash", [{"commitment": "confirmed"}])
        return Hash.from_string(result["value"]["blockhash"])

    def send_transaction(self, transaction: Transaction) -> str:
        encoded = base64.b64encode(bytes(transaction)).decode("ascii")
        return self.call(
            "sendTransaction",
            [encoded, {"encoding": "base64", "preflightCommitment": "confirmed"}],
        )

    def balance(self, pubkey: Pubkey) -> int:
        return self.call("getBalance", [str(pubkey), {"commitment": "confirmed"}])["value"]

    def request_airdrop(self, pubkey: Pubkey, lamports: int) -> str:
        return self.call("requestAirdrop", [str(pubkey), lamports])

    def wait_confirmed(self, signature: str, timeout: float = 60, interval: float = 2) -> bool:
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


def send_memo(yacht_ref: str, sha256_hex: str, rpc: SolanaRpc | None = None,
              payer: Keypair | None = None) -> str:
    payer = payer or load_keypair(keypair_path())
    rpc = rpc or SolanaRpc(rpc_url())
    transaction = build_memo_transaction(
        payer, memo_text(yacht_ref, sha256_hex), rpc.latest_blockhash()
    )
    return rpc.send_transaction(transaction)


def explorer_url(signature: str) -> str:
    return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"
