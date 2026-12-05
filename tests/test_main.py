import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import MAX_UPLOAD_BYTES, create_app


class YachtApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name)
        self.auth_file = self.data_dir / "basic-auth.txt"
        self.auth_file.write_text("test:random:test-password\n", encoding="utf-8")
        self.client_context = TestClient(create_app(data_dir=self.data_dir, auth_file=self.auth_file))
        self.client = self.client_context.__enter__()
        self.client.auth = ("test", "random:test-password")

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def register_yacht(self):
        return self.client.post(
            "/yachts",
            json={"name": "Sea Star", "vessel_number": "BC-204", "owner_name": "A. Owner"},
        )

    def upload(self, yacht_id, content=b"non-sensitive test document"):
        return self.client.post(
            f"/yachts/{yacht_id}/documents",
            data={"kind": "등록증"},
            files={"file": ("registration.pdf", content, "application/pdf")},
        )

    def test_registration_and_history_return_yacht(self):
        response = self.register_yacht()
        self.assertEqual(response.status_code, 201)
        yacht_id = response.json()["id"]

        history = self.client.get(f"/yachts/{yacht_id}")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["name"], "Sea Star")
        self.assertEqual(history.json()["documents"], [])

    def test_registration_stores_yacht_token_mint(self):
        with patch("app.main.create_yacht_token", return_value="MintAddress111") as mint:
            response = self.register_yacht()
        self.assertEqual(response.status_code, 201)
        yacht_id = response.json()["id"]
        mint.assert_called_once_with(yacht_id)
        self.assertEqual(response.json()["mint_address"], "MintAddress111")
        history = self.client.get(f"/yachts/{yacht_id}").json()
        self.assertEqual(history["mint_address"], "MintAddress111")

    def test_registration_works_when_token_mint_fails(self):
        with patch("app.main.create_yacht_token", return_value=None):
            response = self.register_yacht()
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["mint_address"])
        history = self.client.get(f"/yachts/{response.json()['id']}").json()
        self.assertIsNone(history["mint_address"])

    def test_upload_links_document_to_yacht_token_and_stores_signature(self):
        with patch("app.main.create_yacht_token", return_value="Mint111"):
            yacht_id = self.register_yacht().json()["id"]
        content = b"non-sensitive test document"
        with patch("app.main.record_hash", return_value="Sig111") as record:
            response = self.upload(yacht_id, content)
        self.assertEqual(response.status_code, 201)
        digest = hashlib.sha256(content).hexdigest()
        record.assert_called_once_with(yacht_id, digest, mint_address="Mint111")
        self.assertEqual(response.json()["tx_signature"], "Sig111")
        document = self.client.get(f"/yachts/{yacht_id}").json()["documents"][0]
        self.assertEqual(document["tx_signature"], "Sig111")

    def test_upload_works_when_chain_record_fails(self):
        yacht_id = self.register_yacht().json()["id"]
        with patch("app.main.record_hash", return_value=None):
            response = self.upload(yacht_id)
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["tx_signature"])
        document = self.client.get(f"/yachts/{yacht_id}").json()["documents"][0]
        self.assertIsNone(document["tx_signature"])

    def test_document_upload_records_sha256_and_timestamp(self):
        yacht_id = self.register_yacht().json()["id"]
        content = b"non-sensitive test document"
        response = self.upload(yacht_id, content)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["sha256"], hashlib.sha256(content).hexdigest())

        history = self.client.get(f"/yachts/{yacht_id}").json()
        document = history["documents"][0]
        self.assertEqual(document["kind"], "등록증")
        self.assertEqual(document["sha256"], hashlib.sha256(content).hexdigest())
        self.assertTrue(document["created_at"])

    def test_rejects_upload_larger_than_limit_without_saving_file_or_row(self):
        yacht_id = self.register_yacht().json()["id"]
        response = self.upload(yacht_id, b"x" * (MAX_UPLOAD_BYTES + 1))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list((self.data_dir / "uploads").iterdir()), [])
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}").json()["documents"], [])

    def test_removes_stored_upload_if_database_insert_fails(self):
        yacht_id = self.register_yacht().json()["id"]
        with patch("app.main.connect", side_effect=RuntimeError("simulated database failure")):
            with self.assertRaises(RuntimeError):
                self.upload(yacht_id)
        self.assertEqual(list((self.data_dir / "uploads").iterdir()), [])
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}").json()["documents"], [])

    def test_rejects_unsupported_document_kind(self):
        yacht_id = self.register_yacht().json()["id"]
        response = self.client.post(
            f"/yachts/{yacht_id}/documents",
            data={"kind": "기타"},
            files={"file": ("file.txt", b"x", "text/plain")},
        )
        self.assertEqual(response.status_code, 422)

    def test_homepage_contains_registration_and_history_ui(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("yacht-form", response.text)
        self.assertIn("document-form", response.text)
        self.assertIn("loadHistory", response.text)


class BasicAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name) / "data"
        self.secret_path = Path(self.temp_dir.name) / "basic-auth.txt"
        self.secret_path.write_text("captain:correct-horse-battery-staple\n", encoding="utf-8")
        self.client_context = TestClient(create_app(data_dir=self.data_dir, auth_file=self.secret_path))
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def test_all_routes_require_basic_auth(self):
        for method, path in (("get", "/"), ("get", "/yachts/missing"), ("post", "/yachts")):
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, auth=None)
                self.assertEqual(response.status_code, 401)
                self.assertTrue(response.headers.get("www-authenticate", "").startswith("Basic"))

    def test_valid_credentials_allow_access(self):
        response = self.client.get("/", auth=("captain", "correct-horse-battery-staple"))
        self.assertEqual(response.status_code, 200)

    def test_invalid_credentials_are_rejected(self):
        response = self.client.get("/", auth=("captain", "wrong"))
        self.assertEqual(response.status_code, 401)

    def test_missing_credentials_file_fails_app_startup(self):
        self.secret_path.unlink()
        with self.assertRaises(RuntimeError):
            with TestClient(create_app(data_dir=self.data_dir, auth_file=self.secret_path)):
                pass



class MigrationTests(unittest.TestCase):
    def test_adds_mint_address_column_to_existing_database(self):
        import sqlite3
        from app.main import initialize_storage

        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            connection = sqlite3.connect(data_dir / "app.db")
            connection.execute(
                "CREATE TABLE yachts (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "vessel_number TEXT NOT NULL, owner_name TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            connection.execute("INSERT INTO yachts VALUES ('y1', 'A', 'B', 'C', 'now')")
            connection.execute(
                "CREATE TABLE documents (id TEXT PRIMARY KEY, yacht_id TEXT NOT NULL, kind TEXT NOT NULL, "
                "sha256 TEXT NOT NULL, created_at TEXT NOT NULL, storage_name TEXT NOT NULL)"
            )
            connection.commit()
            connection.close()

            initialize_storage(data_dir)
            initialize_storage(data_dir)  # idempotent

            connection = sqlite3.connect(data_dir / "app.db")
            columns = [row[1] for row in connection.execute("PRAGMA table_info(yachts)")]
            row = connection.execute("SELECT id, mint_address FROM yachts").fetchone()
            document_columns = [row[1] for row in connection.execute("PRAGMA table_info(documents)")]
            connection.close()
        self.assertIn("mint_address", columns)
        self.assertEqual(row, ("y1", None))
        self.assertIn("tx_signature", document_columns)


if __name__ == "__main__":
    unittest.main()
