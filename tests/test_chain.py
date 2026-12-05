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
    def __init__(self):
        self.sent = []

    def handler(self, request: httpx.Request) -> httpx.Response:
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
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return REAL_RPC("https://api.devnet.solana.com", client)


class SolanaMemoTests(unittest.TestCase):
    def test_send_memo_signs_memo_transaction(self):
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
        with patch.dict(os.environ, {"AHOY_SOLANA_RPC_URL": "https://api.mainnet-beta.solana.com"}):
            with self.assertRaises(solana_memo.ChainError):
                solana_memo.rpc_url()

    def test_rpc_error_raises(self):
        rpc = FakeNode().rpc()
        with self.assertRaises(solana_memo.ChainError):
            rpc.call("getBalance", [])


class RecordHashTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.key_path = Path(self.temp_dir.name) / "solana-devnet.json"
        self.env = patch.dict(os.environ, {"AHOY_SOLANA_KEYPAIR": str(self.key_path)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def test_without_wallet_returns_none(self):
        self.assertIsNone(chain.record_hash("yacht-1", "ab" * 32))

    def test_with_wallet_returns_signature_and_never_logs_secret(self):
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

    def test_memo_points_at_mint_when_given(self):
        with patch.object(solana_memo, "send_memo", return_value=SIGNATURE) as send:
            self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
            signature = chain.record_hash("yacht-1", "ab" * 32, mint_address="Mint111")
        self.assertEqual(signature, SIGNATURE)
        send.assert_called_once_with("Mint111", "ab" * 32)

    def test_memo_falls_back_to_yacht_id_without_mint(self):
        with patch.object(solana_memo, "send_memo", return_value=SIGNATURE) as send:
            self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
            chain.record_hash("yacht-1", "ab" * 32)
        send.assert_called_once_with("yacht-1", "ab" * 32)

    def test_chain_failure_returns_none(self):
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        with patch.object(solana_memo, "send_memo", side_effect=httpx.ConnectError("down")):
            self.assertIsNone(chain.record_hash("yacht-1", "ab" * 32))


class YachtTokenTests(unittest.TestCase):
    def test_mint_transaction_creates_fixed_supply_token(self):
        node = FakeNode()
        payer = Keypair()

        mint, signature = solana_token.mint_yacht_token("yacht-1", rpc=node.rpc(), payer=payer)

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
        self.assertEqual(data[5].decode(), "ahoy:v1:yacht:yacht-1")


class CreateYachtTokenTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.key_path = Path(self.temp_dir.name) / "solana-devnet.json"
        self.env = patch.dict(os.environ, {"AHOY_SOLANA_KEYPAIR": str(self.key_path)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def test_without_wallet_returns_none(self):
        self.assertIsNone(chain.create_yacht_token("yacht-1"))

    def test_with_wallet_returns_mint_address(self):
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        node = FakeNode()
        with patch.object(solana_memo, "SolanaRpc", lambda url: node.rpc()):
            mint = chain.create_yacht_token("yacht-1")
        self.assertEqual(len(node.sent), 1)
        self.assertTrue(mint)

    def test_chain_failure_returns_none(self):
        self.key_path.write_text(json.dumps(list(bytes(Keypair()))))
        with patch.object(solana_token, "mint_yacht_token", side_effect=httpx.ConnectError("down")):
            self.assertIsNone(chain.create_yacht_token("yacht-1"))


if __name__ == "__main__":
    unittest.main()
