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
        self.client_context = TestClient(create_app(data_dir=self.data_dir))
        self.client = self.client_context.__enter__()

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


if __name__ == "__main__":
    unittest.main()
