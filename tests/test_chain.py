"""chain 패키지 테스트.

실제 Solana 네트워크 대신 가짜 노드(``FakeNode``)를 써서, 어떤 트랜잭션이
만들어져 전송되는지와 실패 시 동작을 검사합니다.
"""

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from solders.keypair import Keypair
from solders.transaction import Transaction

import chain
from chain import solana_memo, solana_token

BLOCKHASH = "EkSnNWid2cvwEVnVx9aBqawnmiCNiDgp3gUdkDPTKN1N"
SIGNATURE = "5" * 87
REAL_RPC = solana_memo.SolanaRpc


class FakeNode:
    """JSON-RPC 요청에 응답하는 가짜 Solana 노드입니다.

    Attributes:
        sent: ``sendTransaction`` 으로 받은 base64 트랜잭션 목록.
    """

    def __init__(self):
        """전송 기록이 비어 있는 노드를 만듭니다."""
        self.sent = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        """``httpx.MockTransport`` 용 요청 처리기입니다.

        Args:
            request: ``SolanaRpc`` 가 보낸 JSON-RPC 요청.

        Returns:
            발행·전송에 필요한 3개 메서드에는 ``result``, 그 외에는 ``error`` 응답.
        """
        body = json.loads(request.content)
        method = body["method"]
        if method == "getMinimumBalanceForRentExemption":
            result = 1461600
        elif method == "getLatestBlockhash":
            result = {"value": {"blockhash": BLOCKHASH, "lastValidBlockHeight": 1}}
        elif method == "sendTransaction":
            self.sent.append(body["params"][0])
            result = SIGNATURE
        else:
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1,
                                             "error": {"message": "unexpected"}})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    def rpc(self):
        """이 가짜 노드에 연결된 ``SolanaRpc`` 를 만듭니다.

        ``SolanaRpc`` 를 patch 한 상태에서도 쓸 수 있게 원본 클래스(``REAL_RPC``)를 사용합니다.

        Returns:
            네트워크를 타지 않는 RPC 클라이언트.
        """
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return REAL_RPC("https://api.devnet.solana.com", client)


class SolanaMemoTests(unittest.TestCase):
    """Memo 전송과 RPC 안전장치 테스트."""

    def test_send_memo_signs_memo_transaction(self):
        """지갑이 서명한 Memo 트랜잭션에 ``ahoy:v1:<요트ID>:<해시>`` 가 담겨 전송됩니다."""
        node = FakeNode()
        payer = Keypair()
        digest = "ab" * 32

        signature = solana_memo.send_memo("yacht-1", digest, rpc=node.rpc(), payer=payer)

        self.assertEqual(signature, SIGNATURE)
        tx = Transaction.from_bytes(base64.b64decode(node.sent[0]))
        tx.verify()
        self.assertEqual(tx.message.account_keys[0], payer.pubkey())
        instruction = tx.message.instructions[0]
        program = tx.message.account_keys[instruction.program_id_index]
        self.assertEqual(program, solana_memo.MEMO_PROGRAM_ID)
        self.assertEqual(bytes(instruction.data).decode(), f"ahoy:v1:yacht-1:{digest}")

    def test_rejects_non_devnet_rpc(self):
        """메인넷 주소를 설정하면 ``ChainError`` 로 거절합니다."""
        with patch.dict(os.environ, {"AHOY_SOLANA_RPC_URL": "https://api.mainnet-beta.solana.com"}):
            with self.assertRaises(solana_memo.ChainError):
                solana_memo.rpc_url()

    def test_rpc_error_raises(self):
        """노드가 ``error`` 를 돌려주면 ``ChainError`` 가 납니다."""
        rpc = FakeNode().rpc()
        with self.assertRaises(solana_memo.ChainError):
            rpc.call("getBalance", [])


class ReadRecordedHashTests(unittest.TestCase):
    """``chain.read_recorded_hash`` 테스트 (체인 Memo 다시 읽기)."""

    def rpc_returning(self, result):
        """``getTransaction`` 에 ``result`` 를 돌려주는 가짜 RPC 를 만듭니다."""
        def handler(request):
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
        return REAL_RPC("https://api.devnet.solana.com", httpx.Client(transport=httpx.MockTransport(handler)))

    def transaction(self, memo):
        """jsonParsed 형식의 Memo 트랜잭션 응답입니다."""
        return {"transaction": {"message": {"instructions": [
            {"programId": str(solana_memo.MEMO_PROGRAM_ID), "program": "spl-memo", "parsed": memo},
        ]}}}

    def test_returns_hash_for_matching_yacht(self):
        """같은 요트의 Memo 면 해시만 돌려줍니다."""
        rpc = self.rpc_returning(self.transaction(f"ahoy:v1:yacht-1:{'ab' * 32}"))
        with patch.object(solana_memo, "SolanaRpc", return_value=rpc):
            self.assertEqual(chain.read_recorded_hash("yacht-1", SIGNATURE), "ab" * 32)

    def test_other_yacht_missing_tx_or_error_returns_none(self):
        """다른 요트의 Memo, 없는 트랜잭션, 네트워크 오류는 모두 ``None`` 입니다."""
        cases = [
            self.rpc_returning(self.transaction(f"ahoy:v1:yacht-2:{'ab' * 32}")),
            self.rpc_returning(None),
            FakeNode().rpc(),  # getTransaction 에 error 응답
        ]
        for rpc in cases:
            with self.subTest(rpc=rpc), patch.object(solana_memo, "SolanaRpc", return_value=rpc):
                self.assertIsNone(chain.read_recorded_hash("yacht-1", SIGNATURE))


class RecordHashTests(unittest.TestCase):
    """``chain.record_hash`` 테스트. 지갑 경로는 임시 폴더로 바꿔 둡니다."""

    def setUp(self):
        """임시 폴더를 만들고 지갑 경로 환경변수를 그쪽으로 돌립니다."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.key_path = Path(self.temp_dir.name) / "solana-devnet.json"
        self.env = patch.dict(os.environ, {"AHOY_SOLANA_KEYPAIR": str(self.key_path)})
        self.env.start()

    def tearDown(self):
        """환경변수를 되돌리고 임시 폴더를 지웁니다."""
        self.env.stop()
        self.temp_dir.cleanup()

    def test_without_wallet_returns_none(self):
        """지갑 파일이 없으면 아무것도 보내지 않고 ``None`` 입니다."""
        self.assertIsNone(chain.record_hash("yacht-1", "ab" * 32))

    def test_record_capacity_writes_readable_number(self):
        """정원은 해시가 아니라 숫자 그대로 남아 탐색기에서 읽을 수 있습니다."""
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        with patch.object(solana_memo, "SolanaRpc"), \
                patch.object(solana_memo, "build_memo_transaction") as build:
            chain.record_capacity("yacht-1", 10)
        self.assertEqual(build.call_args.args[1], "ahoy:v1:capacity:yacht-1:10")

    def test_service_wallet_address_is_public_key_or_none(self):
        """지갑이 있으면 공개 주소, 없거나 깨졌으면 ``None`` 입니다."""
        self.assertIsNone(chain.service_wallet_address())
        keypair = Keypair()
        self.key_path.write_text(json.dumps(list(bytes(keypair))), encoding="utf-8")
        self.assertEqual(chain.service_wallet_address(), str(keypair.pubkey()))
        self.key_path.write_text("broken", encoding="utf-8")
        self.assertIsNone(chain.service_wallet_address())

    def test_with_wallet_returns_signature_and_never_logs_secret(self):
        """성공하면 서명을 돌려주고, 로그에는 비밀키가 남지 않습니다."""
        payer = Keypair()
        secret = list(bytes(payer))
        self.key_path.write_text(json.dumps(secret))
        node = FakeNode()
        with patch.object(solana_memo, "SolanaRpc", lambda url: node.rpc()), \
                self.assertLogs("chain", level="INFO") as logs:
            signature = chain.record_hash("yacht-1", "ab" * 32)
        self.assertEqual(signature, SIGNATURE)
        joined = "\n".join(logs.output)
        self.assertNotIn(json.dumps(secret), joined)
        self.assertNotIn(str(payer), joined)

    def test_chain_failure_returns_none(self):
        """네트워크 오류가 나도 예외 없이 ``None`` 입니다."""
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        with patch.object(solana_memo, "send_memo", side_effect=httpx.ConnectError("down")):
            self.assertIsNone(chain.record_hash("yacht-1", "ab" * 32))


class YachtTokenTests(unittest.TestCase):
    """요트 토큰 발행 트랜잭션의 구성 테스트."""

    def test_mint_transaction_creates_fixed_supply_token(self):
        """명령 6개가 순서대로 담기고, 소수점 0 · 공급량 1 · 발행 권한 삭제가 보장됩니다."""
        node = FakeNode()
        payer = Keypair()

        mint, signature = solana_token.mint_yacht_token("a" * 32, 200, "ab" * 32, rpc=node.rpc(), payer=payer)

        self.assertEqual(signature, SIGNATURE)
        tx = Transaction.from_bytes(base64.b64decode(node.sent[0]))
        tx.verify()
        keys = tx.message.account_keys
        self.assertEqual(keys[0], payer.pubkey())
        self.assertIn(mint, [str(key) for key in keys[: tx.message.header.num_required_signatures]])
        programs = [str(keys[ix.program_id_index]) for ix in tx.message.instructions]
        self.assertEqual(programs, [
            "11111111111111111111111111111111",
            str(solana_token.TOKEN_PROGRAM_ID),
            str(solana_token.ASSOCIATED_TOKEN_PROGRAM_ID),
            str(solana_token.TOKEN_PROGRAM_ID),
            str(solana_token.TOKEN_PROGRAM_ID),
            str(solana_memo.MEMO_PROGRAM_ID),
        ])
        data = [bytes(ix.data) for ix in tx.message.instructions]
        self.assertEqual(data[1][:2], bytes([20, 0]))  # decimals 0
        self.assertEqual(data[3], bytes([7]) + (1).to_bytes(8, "little"))  # supply 1
        self.assertEqual(data[4], bytes([6, 0, 0]))  # mint authority removed
        self.assertEqual(data[5].decode(), f"ahoy:v1:yacht:{'a' * 32}:capacity:200:{'ab' * 32}")
        self.assertLessEqual(len(bytes(tx)), 1232)  # Solana 거래 하나의 최대 크기


class CreateYachtTokenTests(unittest.TestCase):
    """``chain.create_yacht_token`` 테스트. 지갑 경로는 임시 폴더로 바꿔 둡니다."""

    def setUp(self):
        """임시 폴더를 만들고 지갑 경로 환경변수를 그쪽으로 돌립니다."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.key_path = Path(self.temp_dir.name) / "solana-devnet.json"
        self.env = patch.dict(os.environ, {"AHOY_SOLANA_KEYPAIR": str(self.key_path)})
        self.env.start()

    def tearDown(self):
        """환경변수를 되돌리고 임시 폴더를 지웁니다."""
        self.env.stop()
        self.temp_dir.cleanup()

    def test_without_wallet_returns_none(self):
        """지갑 파일이 없으면 발행하지 않고 ``None`` 입니다."""
        self.assertIsNone(chain.create_yacht_token("yacht-1", 10, "ab" * 32))

    def test_with_wallet_returns_mint_address(self):
        """지갑이 있으면 트랜잭션 1건을 보내고 mint 주소를 돌려줍니다."""
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        node = FakeNode()
        with patch.object(solana_memo, "SolanaRpc", lambda url: node.rpc()):
            mint, signature = chain.create_yacht_token("yacht-1", 10, "ab" * 32)
        self.assertEqual(len(node.sent), 1)
        self.assertTrue(mint)
        self.assertEqual(signature, SIGNATURE)

    def test_chain_failure_returns_none(self):
        """발행 중 네트워크 오류가 나도 예외 없이 ``None`` 입니다."""
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        with patch.object(solana_token, "mint_yacht_token", side_effect=httpx.ConnectError("down")):
            self.assertIsNone(chain.create_yacht_token("yacht-1", 10, "ab" * 32))


if __name__ == "__main__":
    unittest.main()
