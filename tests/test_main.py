"""웹 API(``app/main.py``) 테스트.

테스트마다 임시 데이터 폴더와 임시 로그인 파일로 앱을 새로 띄웁니다.
"""

import base64
import hashlib
import json
import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import storage
from app.main import MAX_UPLOAD_BYTES, create_app

CHECKS = {"manifest_checked": True, "id_verified": True, "lifejacket_worn": True, "safety_weather_briefed": True}


class YachtApiTests(unittest.TestCase):
    """요트 등록, 서류 업로드, 이력 조회 API 테스트 (로그인된 클라이언트 사용)."""

    def setUp(self):
        """임시 폴더에 앱을 띄우고 로그인 정보를 넣은 클라이언트를 준비합니다."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name)
        self.auth_file = self.data_dir / "basic-auth.txt"
        self.auth_file.write_text("test:random:test-password\n", encoding="utf-8")
        self.operator_file = self.data_dir / "operator-auth.txt"
        self.operator_file.write_text("crew:crew-password\n", encoding="utf-8")
        self.client_context = TestClient(
            create_app(data_dir=self.data_dir, auth_file=self.auth_file, operator_auth_file=self.operator_file)
        )
        self.client = self.client_context.__enter__()
        self.client.auth = ("test", "random:test-password")

    def tearDown(self):
        """앱을 종료하고 임시 폴더를 지웁니다."""
        self.client_context.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def register_yacht(self, vessel_number="BC-204", capacity=10):
        """샘플 요트를 등록하는 헬퍼입니다.

        Returns:
            ``POST /yachts`` 의 응답.
        """
        return self.client.post(
            "/yachts",
            json={"name": "Sea Star", "vessel_number": vessel_number, "owner_name": "A. Owner", "capacity": capacity},
        )

    def upload(self, yacht_id, content=b"non-sensitive test document"):
        """``등록증`` 서류를 업로드하는 헬퍼입니다.

        Args:
            yacht_id: 서류를 붙일 요트 ID.
            content: 파일 내용.

        Returns:
            ``POST /yachts/{yacht_id}/documents`` 의 응답.
        """
        return self.client.post(
            f"/yachts/{yacht_id}/documents",
            data={"kind": "등록증"},
            files={"file": ("registration.pdf", content, "application/pdf")},
        )

    def test_registration_and_history_return_yacht(self):
        """등록한 요트가 조회되고, 서류 목록은 비어 있습니다."""
        response = self.register_yacht()
        self.assertEqual(response.status_code, 201)
        yacht_id = response.json()["id"]

        history = self.client.get(f"/yachts/{yacht_id}")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["name"], "Sea Star")
        changes = history.json()["capacity_changes"]
        self.assertEqual([(c["capacity"], c["changed_at"]) for c in changes], [(10, response.json()["created_at"])])
        self.assertEqual(history.json(), {
            **response.json(), "documents": [], "capacity_changes": changes, "passenger_counts": [],
            "boarding_token": history.json()["boarding_token"], "service_wallet": None,
        })

    def test_registration_stores_yacht_token_mint(self):
        """발행 거래에 정원과 등록 원본의 지문이 들어가고, mint 주소와 거래 번호가 저장됩니다. 정원은 따로 보내지 않습니다."""
        with patch("app.main.create_yacht_token", return_value=("MintAddress111", "SigMint")) as mint, \
                patch("app.main.record_capacity") as capacity:
            response = self.register_yacht()
        capacity.assert_not_called()
        self.assertEqual(response.status_code, 201)
        yacht_id = response.json()["id"]
        original = response.json()["registration_json"]
        mint.assert_called_once_with(yacht_id, 10, hashlib.sha256(original.encode()).hexdigest())
        self.assertEqual(json.loads(original), {
            "schema": "ahoy:yacht:v1", "yacht_id": yacht_id, "name": "Sea Star", "vessel_number": "BC-204",
            "owner_name": "A. Owner", "capacity": 10, "created_at": response.json()["created_at"],
        })
        self.assertEqual(response.json()["mint_address"], "MintAddress111")
        history = self.client.get(f"/yachts/{yacht_id}").json()
        self.assertEqual(history["mint_address"], "MintAddress111")
        self.assertEqual((history["registration_tx_signature"], history["capacity_tx_signature"]), ("SigMint", "SigMint"))
        self.assertEqual(history["capacity_changes"][0]["tx_signature"], "SigMint")

    def test_registration_works_when_token_mint_fails(self):
        """토큰 발행이 실패해도 요트 등록은 성공합니다."""
        with patch("app.main.create_yacht_token", return_value=None):
            response = self.register_yacht()
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["mint_address"])
        history = self.client.get(f"/yachts/{response.json()['id']}").json()
        self.assertIsNone(history["mint_address"])

    def test_document_upload_records_sha256_and_timestamp(self):
        """업로드하면 파일의 SHA-256 과 시각이 이력에 남습니다."""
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

    def test_upload_stores_file_and_sends_hash_to_chain(self):
        """저장한 파일 내용이 원본과 같고, 기록 지문이 ``record_hash`` 로 넘어갑니다."""
        yacht_id = self.register_yacht().json()["id"]
        content = b"non-sensitive test document"
        with patch("app.main.record_hash", return_value="SigDoc") as record:
            self.assertEqual(self.upload(yacht_id, content).status_code, 201)
        [document] = self.client.get(f"/yachts/{yacht_id}").json()["documents"]
        record.assert_called_once_with(yacht_id, document["record_sha256"])
        self.assertEqual(document["tx_signature"], "SigDoc")
        [stored] = (self.data_dir / "uploads").iterdir()
        self.assertEqual(stored.read_bytes(), content)

    def test_unknown_yacht_returns_404_and_saves_nothing(self):
        """없는 요트는 조회·업로드 모두 404 이고, 파일이 저장되지 않습니다."""
        self.assertEqual(self.client.get("/yachts/missing").status_code, 404)
        self.assertEqual(self.upload("missing").status_code, 404)
        self.assertEqual(list((self.data_dir / "uploads").iterdir()), [])

    def test_rejects_upload_larger_than_limit_without_saving_file_or_row(self):
        """10 MiB 를 넘으면 413 이고, 파일도 DB 행도 남지 않습니다."""
        yacht_id = self.register_yacht().json()["id"]
        response = self.upload(yacht_id, b"x" * (MAX_UPLOAD_BYTES + 1))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list((self.data_dir / "uploads").iterdir()), [])
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}").json()["documents"], [])

    def test_removes_stored_upload_if_database_insert_fails(self):
        """``documents`` 행 저장이 실패하면 ``uploads/`` 에 파일이 남지 않습니다."""
        yacht_id = self.register_yacht().json()["id"]
        # 요트 확인은 통과하고 INSERT 만 실패해야 파일 삭제 코드가 실행됩니다.
        with closing(sqlite3.connect(self.data_dir / "app.db")) as connection:
            connection.execute(
                "CREATE TRIGGER fail_insert BEFORE INSERT ON documents "
                "BEGIN SELECT RAISE(ABORT, 'simulated database failure'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.upload(yacht_id)
        self.assertEqual(list((self.data_dir / "uploads").iterdir()), [])
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}").json()["documents"], [])

    def test_rejects_unsupported_document_kind(self):
        """지원하지 않는 서류 종류는 422 입니다."""
        yacht_id = self.register_yacht().json()["id"]
        response = self.client.post(
            f"/yachts/{yacht_id}/documents",
            data={"kind": "기타"},
            files={"file": ("file.txt", b"x", "text/plain")},
        )
        self.assertEqual(response.status_code, 422)

    def test_field_app_and_admin_site_are_separate(self):
        """``/`` 는 현장 출항 앱, ``/admin`` 은 등록·업로드·이력 조회 관리자 사이트입니다."""
        field = self.client.get("/")
        self.assertEqual(field.status_code, 200)
        self.assertIn("step-content", field.text)
        self.assertNotIn("yacht-form", field.text)

        admin = self.client.get("/admin")
        self.assertEqual(admin.status_code, 200)
        self.assertIn("yacht-form", admin.text)
        self.assertIn("document-form", admin.text)

    def test_me_returns_logged_in_username_and_role(self):
        """``/me`` 는 로그인한 아이디와 역할을 돌려줍니다."""
        self.assertEqual(self.client.get("/me").json(), {"username": "test", "role": "admin", "demo": False})
        self.assertEqual(self.client.get("/me", auth=("crew", "crew-password")).json(), {"username": "crew", "role": "operator", "demo": False})

    def test_operator_can_inspect_departures_but_not_manage_yachts(self):
        """대여업체 계정은 현장 앱과 출항 점검만, 요트 등록·서류 업로드는 403 입니다."""
        yacht_id = self.register_yacht().json()["id"]
        crew = ("crew", "crew-password")
        self.assertEqual(self.client.get("/", auth=crew).status_code, 200)
        self.assertEqual(self.client.get("/yachts", auth=crew).status_code, 200)
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}/departures", auth=crew).status_code, 200)
        with patch("app.main.record_hash", return_value=None):
            created = self.client.post(
                f"/yachts/{yacht_id}/departures", auth=crew, json={"passenger_count": 2, "crew_count": 2, "checks": CHECKS}
            )
        self.assertEqual(created.status_code, 201)
        # 화면은 401 로 로그인 창을 다시 띄워 관리자 계정으로 바꿀 수 있게 합니다.
        switch = self.client.get("/admin", auth=crew)
        self.assertEqual(switch.status_code, 401)
        self.assertIn("www-authenticate", switch.headers)
        for method, path in (("post", "/yachts"), ("post", f"/yachts/{yacht_id}/documents"), ("patch", f"/yachts/{yacht_id}")):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path, auth=crew).status_code, 403)
        self.assertEqual(self.client.get("/", auth=("crew", "wrong")).status_code, 401)

    def test_public_lookup_by_vessel_number(self):
        """누구나 선박번호로 최근 출항 기록을 찾을 수 있고, 원본·개인정보는 목록에 없습니다."""
        yacht_id = self.register_yacht().json()["id"]
        dep = self.create_departure(yacht_id)
        self.client.auth = None
        self.assertEqual(self.client.get("/check").status_code, 200)
        found = self.client.get("/public/departures", params={"vessel_number": " bc-204 "})
        self.assertEqual(found.status_code, 200)
        self.assertEqual([d["id"] for d in found.json()], [dep["id"]])
        self.assertEqual(set(found.json()[0]), {"id", "yacht_name", "vessel_number", "created_at", "passenger_count", "on_chain"})
        self.assertEqual(self.client.get("/public/departures", params={"vessel_number": "NONE"}).json(), [])
        self.assertEqual(self.client.get("/public/departures").status_code, 422)

    def create_departure(self, yacht_id, signature="SigDeparture111"):
        """출항 기록 1건을 만드는 헬퍼입니다 (체인 전송은 가짜)."""
        with patch("app.main.record_hash", return_value=signature):
            return self.client.post(
                f"/yachts/{yacht_id}/departures",
                json={"inspector_name": "김선장", "passenger_count": 5, "crew_count": 5, "checks": CHECKS},
            ).json()

    def test_public_verify_is_open_but_writes_stay_locked(self):
        """공개 확인 페이지·원본·QR 은 로그인 없이 열리고, 나머지는 계속 잠겨 있습니다."""
        yacht_id = self.register_yacht().json()["id"]
        dep = self.create_departure(yacht_id)
        self.client.auth = None

        page = self.client.get(f"/verify/{dep['id']}")
        self.assertEqual(page.status_code, 200)
        public = self.client.get(f"/public/departures/{dep['id']}")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(public.json()["canonical_json"], dep["canonical_json"])
        self.assertEqual(public.json()["yacht_name"], "Sea Star")
        qr = self.client.get(f"/verify/{dep['id']}/qr.svg")
        self.assertEqual(qr.status_code, 200)
        self.assertEqual(qr.headers["content-type"], "image/svg+xml")
        with patch.dict("os.environ", {"AHOY_PUBLIC_URL": "https://marina.example/"}), \
                patch("app.main.segno.make", wraps=__import__("segno").make) as make:
            self.client.get(f"/verify/{dep['id']}/qr.svg")
        self.assertEqual(make.call_args.args[0], f"https://marina.example/verify/{dep['id']}")
        self.assertEqual(self.client.get("/assets/css/main.css").status_code, 200)

        for method, path in (
            ("get", "/"), ("get", "/admin"), ("get", "/yachts"), ("get", "/me"),
            ("get", "/verify/not-a-hex-id"),
            ("post", f"/yachts/{yacht_id}/departures"),
        ):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path).status_code, 401)

    def test_departure_does_not_keep_personal_data(self):
        """점검자 이름을 보내도 저장·해시하지 않습니다."""
        yacht_id = self.register_yacht().json()["id"]
        dep = self.create_departure(yacht_id)
        self.assertNotIn("inspector_name", dep["canonical_json"])
        self.assertNotIn("김선장", dep["canonical_json"])
        saved = self.client.get(f"/yachts/{yacht_id}/departures").json()[0]
        self.assertEqual(saved["inspector_name"], "")
        public = self.client.get(f"/public/departures/{dep['id']}").json()
        self.assertNotIn("김선장", json.dumps(public, ensure_ascii=False))

    def test_today_count_uses_korean_date(self):
        """UTC 로는 전날인 한국 시간 새벽 출항도 그날로 셉니다."""
        yacht_id = self.register_yacht().json()["id"]
        with patch("app.main.record_hash", return_value=None), \
                patch("app.main.now_utc", return_value="2026-12-05T16:30:00+00:00"):
            self.client.post(f"/yachts/{yacht_id}/departures", json={"passenger_count": 2, "crew_count": 2, "checks": CHECKS})
        self.assertEqual(storage.list_yachts(self.data_dir, today="2026-12-06")[0]["today_departures_count"], 1)
        self.assertEqual(storage.list_yachts(self.data_dir, today="2026-12-05")[0]["today_departures_count"], 0)

    def test_list_yachts_and_departure_checklist_flow(self):
        """요트 목록 조회와 출항 체크리스트 박제·대조용 JSON 저장이 동작합니다."""
        yacht_id = self.register_yacht().json()["id"]
        yachts_before = self.client.get("/yachts").json()
        self.assertEqual(len(yachts_before), 1)
        self.assertEqual(yachts_before[0]["today_departures_count"], 0)
        self.assertIsNone(yachts_before[0]["latest_departure"])

        payload = {
            "inspector_name": "김선장",
            "passenger_count": 5,
            "crew_count": 5,
            "checks": CHECKS,
        }
        with patch("app.main.record_hash", return_value="SigDeparture111") as record:
            dep_res = self.client.post(f"/yachts/{yacht_id}/departures", json=payload)

        self.assertEqual(dep_res.status_code, 201)
        dep = dep_res.json()
        expected_hash = hashlib.sha256(dep["canonical_json"].encode("utf-8")).hexdigest()
        self.assertEqual(dep["sha256"], expected_hash)
        self.assertEqual(dep["tx_signature"], "SigDeparture111")
        record.assert_called_once_with(yacht_id, expected_hash)

        yachts_after = self.client.get("/yachts").json()
        self.assertEqual(yachts_after[0]["today_departures_count"], 1)
        self.assertEqual(yachts_after[0]["latest_departure"]["id"], dep["id"])

        departures = self.client.get(f"/yachts/{yacht_id}/departures").json()
        self.assertEqual(len(departures), 1)
        self.assertEqual(departures[0]["tx_signature"], "SigDeparture111")

    def test_departure_saves_locally_when_chain_record_fails(self):
        """온체인 기록이 실패(None)해도 출항 기록은 저장되고 ``tx_signature`` 만 비워집니다."""
        yacht_id = self.register_yacht().json()["id"]
        with patch("app.main.record_hash", return_value=None):
            res = self.client.post(
                f"/yachts/{yacht_id}/departures",
                json={
                    "inspector_name": "박선장",
                    "passenger_count": 3,
                    "crew_count": 3,
                    "checks": CHECKS,
                },
            )
        self.assertEqual(res.status_code, 201)
        self.assertIsNone(res.json()["tx_signature"])
        saved = self.client.get(f"/yachts/{yacht_id}/departures").json()
        self.assertEqual(len(saved), 1)
        self.assertIsNone(saved[0]["tx_signature"])

    def test_departure_validation_and_missing_yacht(self):
        """없는 요트(404) 또는 미체크 항목/인원 오류(422)를 거절합니다."""
        missing = self.client.post(
            "/yachts/missing/departures",
            json={"passenger_count": 2, "crew_count": 2, "checks": CHECKS},
        )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self.client.get("/yachts/missing/departures").status_code, 404)

        yacht_id = self.register_yacht().json()["id"]
        unchecked = self.client.post(
            f"/yachts/{yacht_id}/departures",
            json={"passenger_count": 2, "crew_count": 2, "checks": {**CHECKS, "id_verified": False}},
        )
        self.assertEqual(unchecked.status_code, 422)
        missing_item = {k: v for k, v in CHECKS.items() if k != "lifejacket_worn"}
        for checks in (missing_item, {"아무거나": True}, {**CHECKS, "추가": True}):
            with self.subTest(checks=checks):
                res = self.client.post(f"/yachts/{yacht_id}/departures", json={"passenger_count": 2, "crew_count": 2, "checks": checks})
                self.assertEqual(res.status_code, 422)
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}/departures").json(), [])

    def depart(self, yacht_id, count=5, signature="SigDep", at=None):
        """출항 기록을 저장하고 응답을 그대로 돌려주는 헬퍼입니다."""
        now = patch("app.main.now_utc", return_value=at) if at else nullcontext()
        with patch("app.main.record_hash", return_value=signature), now:
            return self.client.post(f"/yachts/{yacht_id}/departures", json={"passenger_count": count, "crew_count": count, "checks": CHECKS})

    def arrive(self, departure_id, signature="SigArr"):
        """입항을 기록하고 응답을 그대로 돌려주는 헬퍼입니다."""
        with patch("app.main.record_hash", return_value=signature) as record:
            response = self.client.post(f"/departures/{departure_id}/arrival")
        self.arrival_record = record
        return response

    def test_capacity_is_enforced_and_kept_in_the_record(self):
        """정원까지는 되고 넘으면 422. 당시 정원은 원본에 남아 나중에 정원을 바꿔도 그대로입니다."""
        yacht_id = self.register_yacht(capacity=8).json()["id"]
        over = self.depart(yacht_id, 9)
        self.assertEqual(over.status_code, 422)
        self.assertIn("8명", over.json()["detail"])
        dep = self.depart(yacht_id, 8)
        self.assertEqual(dep.status_code, 201)
        original = json.loads(dep.json()["canonical_json"])
        self.assertEqual((original["schema"], original["capacity"]), ("ahoy:departure:v4", 8))
        self.assertEqual(self.client.patch(f"/yachts/{yacht_id}", json={"capacity": 12}).json()["capacity"], 12)
        saved = self.client.get(f"/yachts/{yacht_id}/departures").json()[0]
        self.assertEqual(saved["capacity"], 8)
        self.assertEqual(saved["canonical_json"], dep.json()["canonical_json"])

    def test_capacity_goes_on_chain_when_registered_and_changed(self):
        """첫 정원은 토큰 발행 거래에, 바꾼 정원은 따로 체인에 올리고 거래 번호를 저장합니다."""
        with patch("app.main.create_yacht_token", return_value=("Mint", "SigMint")):
            yacht = self.register_yacht().json()
        yacht_id = yacht["id"]
        self.assertEqual(yacht["capacity_tx_signature"], "SigMint")
        with patch("app.main.record_capacity", return_value="SigCap12") as record:
            changed = self.client.patch(f"/yachts/{yacht_id}", json={"capacity": 12}).json()
        record.assert_called_once_with(yacht_id, 12)
        self.assertEqual(changed, {"id": yacht_id, "capacity": 12, "capacity_tx_signature": "SigCap12"})
        saved = self.client.get(f"/yachts/{yacht_id}").json()
        self.assertEqual(saved["capacity_tx_signature"], "SigCap12")
        self.assertEqual(
            [(c["capacity"], c["tx_signature"]) for c in saved["capacity_changes"]], [(10, "SigMint"), (12, "SigCap12")]
        )

    def test_capacity_chain_failure_does_not_block_and_saving_again_retries(self):
        """체인이 실패해도 정원 저장과 출항은 됩니다. 옛 거래는 새 정원에 남지 않고, 같은 정원을 다시 저장하면 다시 보냅니다."""
        with patch("app.main.create_yacht_token", return_value=("Mint", "SigMint")):
            yacht_id = self.register_yacht().json()["id"]
        save = lambda: self.client.patch(f"/yachts/{yacht_id}", json={"capacity": 12}).json()["capacity_tx_signature"]
        with patch("app.main.record_capacity", return_value=None):
            self.assertIsNone(save())
        self.assertEqual(self.depart(yacht_id, 12).status_code, 201)
        with patch("app.main.record_capacity", side_effect=["SigCap12", None]):
            self.assertEqual(save(), "SigCap12")
            self.assertEqual(save(), "SigCap12")  # 같은 정원이면 재전송이 실패해도 있던 거래를 지키기

    def test_capacity_input_is_validated(self):
        """정원은 필수이고 1~200, 없는 요트는 404 입니다."""
        for capacity in (None, 0, 201, "많이"):
            with self.subTest(capacity=capacity):
                self.assertEqual(self.register_yacht(capacity=capacity).status_code, 422)
        yacht_id = self.register_yacht().json()["id"]
        self.assertEqual(self.client.patch(f"/yachts/{yacht_id}", json={"capacity": 0}).status_code, 422)
        self.assertEqual(self.client.patch("/yachts/missing", json={"capacity": 5}).status_code, 404)

    def test_yacht_without_capacity_cannot_depart_until_admin_sets_it(self):
        """정원이 없던 예전 요트는 정원을 입력해야 출항 기록을 저장할 수 있습니다."""
        yacht_id = self.register_yacht().json()["id"]
        with closing(sqlite3.connect(self.data_dir / "app.db")) as connection, connection:
            connection.execute("UPDATE yachts SET capacity = NULL")
        blocked = self.depart(yacht_id)
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("정원", blocked.json()["detail"])
        self.client.patch(f"/yachts/{yacht_id}", json={"capacity": 6})
        self.assertEqual(self.depart(yacht_id).status_code, 201)

    def test_departure_arrival_cycle(self):
        """운항 중에는 다시 출항할 수 없고, 입항은 한 번만 되며, 입항하면 현황에서 빠집니다."""
        yacht_id = self.register_yacht().json()["id"]
        self.assertIsNone(self.client.get("/yachts").json()[0]["at_sea"])
        dep = self.depart(yacht_id).json()
        self.assertEqual(self.client.get("/yachts").json()[0]["at_sea"]["id"], dep["id"])
        self.assertEqual(self.depart(yacht_id).status_code, 409)

        self.client.auth = ("crew", "crew-password")
        arrived = self.arrive(dep["id"])
        self.assertEqual(arrived.status_code, 201)
        body = arrived.json()
        original = json.loads(body["arrival_json"])
        self.assertEqual(original, {
            "schema": "ahoy:arrival:v1", "yacht_id": yacht_id, "departure_id": dep["id"],
            "departure_sha256": dep["sha256"], "arrived_at": body["arrived_at"],
        })
        self.assertEqual(body["arrival_sha256"], hashlib.sha256(body["arrival_json"].encode()).hexdigest())
        self.arrival_record.assert_called_once_with(yacht_id, body["arrival_sha256"])
        self.assertEqual(body["arrival_tx_signature"], "SigArr")
        self.assertEqual((body["canonical_json"], body["tx_signature"]), (dep["canonical_json"], "SigDep"))

        self.assertEqual(self.arrive(dep["id"]).status_code, 409)
        self.arrival_record.assert_not_called()
        self.assertEqual(self.arrive("missing").status_code, 404)
        self.assertIsNone(self.client.get("/yachts").json()[0]["at_sea"])
        self.assertEqual(self.depart(yacht_id).status_code, 201)

    def test_simultaneous_departures_save_only_one(self):
        """두 사람이 동시에 저장해도 운항 중인 기록은 요트당 하나입니다."""
        yacht_id = self.register_yacht().json()["id"]
        with ThreadPoolExecutor(8) as pool, patch("app.main.record_hash", return_value=None):
            send = lambda _: self.client.post(f"/yachts/{yacht_id}/departures", json={"passenger_count": 2, "crew_count": 2, "checks": CHECKS}).status_code
            codes = sorted(pool.map(send, range(8)))
        self.assertEqual(codes, [201] + [409] * 7)

    def test_resend_fills_only_missing_signatures(self):
        """다시 보내기는 비어 있는 거래만 보내고, 이미 있는 거래 번호와 원본은 바꾸지 않습니다."""
        yacht_id = self.register_yacht().json()["id"]
        dep = self.depart(yacht_id, signature=None).json()
        self.arrive(dep["id"], signature=None)
        with patch("app.main.record_hash", side_effect=["SigA", None]) as record:
            first = self.client.post(f"/departures/{dep['id']}/chain").json()
        self.assertEqual(record.call_count, 2)
        self.assertEqual((first["tx_signature"], first["arrival_tx_signature"]), ("SigA", None))
        self.assertEqual(first["canonical_json"], dep["canonical_json"])
        with patch("app.main.record_hash", return_value="SigB") as record:
            second = self.client.post(f"/departures/{dep['id']}/chain").json()
        record.assert_called_once_with(yacht_id, second["arrival_sha256"])
        self.assertEqual((second["tx_signature"], second["arrival_tx_signature"]), ("SigA", "SigB"))
        self.assertEqual(self.client.post("/departures/missing/chain").status_code, 404)

    def test_public_record_shows_arrival_and_service_wallet(self):
        """공개 원본에 입항 원본과 서비스 지갑 주소가 있고, 서류 파일명은 없습니다."""
        yacht_id = self.register_yacht().json()["id"]
        self.upload(yacht_id)
        dep = self.depart(yacht_id).json()
        arrival = self.arrive(dep["id"]).json()
        self.client.auth = None
        with patch("app.main.service_wallet_address", return_value="Wallet111"):
            public = self.client.get(f"/public/departures/{dep['id']}").json()
        self.assertEqual(public["service_wallet"], "Wallet111")
        self.assertEqual((public["arrival_json"], public["arrival_tx_signature"]), (arrival["arrival_json"], "SigArr"))
        self.assertNotIn("registration.pdf", json.dumps(public))
        for path in (f"/departures/{dep['id']}/arrival", f"/departures/{dep['id']}/chain"):
            self.assertEqual(self.client.post(path).status_code, 401)

    def passenger(self, yacht_id):
        """요트에 붙은 QR 을 연 승객 휴대폰 하나. 로그인은 없고 쿠키는 휴대폰마다 따로입니다."""
        token = self.client.get(f"/yachts/{yacht_id}").json()["boarding_token"]
        phone = TestClient(self.client.app)
        self.addCleanup(phone.close)
        return phone, f"/public/boarding/{token}"

    def test_passengers_record_their_own_headcount_once_per_departure(self):
        """승객은 업체를 거치지 않고 출항마다 한 번 남깁니다. 정원을 넘어도 받고, 업체가 적은 인원은 바뀌지 않습니다."""
        yacht_id = self.register_yacht(capacity=4).json()["id"]
        phone, url = self.passenger(yacht_id)
        other, _ = self.passenger(yacht_id)
        self.assertEqual(phone.get(url).json(), {"yacht_name": "Sea Star", "vessel_number": "BC-204", "departure": None})
        self.assertEqual(phone.post(url, json={"people": 2}).status_code, 409)  # 아직 출항 전

        dep = self.client.post(
            f"/yachts/{yacht_id}/departures", json={"passenger_count": 4, "crew_count": 1, "checks": CHECKS}).json()
        for people in (0, -1, 51, "x"):
            self.assertEqual(phone.post(url, json={"people": people}).status_code, 422)
        with patch("app.main.record_hash", return_value="SigPeople") as record:
            saved = phone.post(url, json={"people": 3})
        self.assertEqual(saved.status_code, 201)
        self.assertEqual((saved.json()["departure"]["my_people"], saved.json()["departure"]["reported_people"]), (3, 3))
        self.assertEqual(phone.post(url, json={"people": 3}).json()["detail"], "이미 3명으로 남겼어요.")
        other.get(url)
        self.assertEqual(other.post(url, json={"people": 5}).json()["departure"]["reported_people"], 8)

        self.client.auth = None
        public = self.client.get(f"/public/departures/{dep['id']}").json()
        self.client.auth = ("test", "random:test-password")
        self.assertEqual(public["canonical_json"], dep["canonical_json"])
        first = public["passenger_counts"][0]
        original = json.loads(first["canonical_json"])
        self.assertEqual((original["people"], original["departure_sha256"]), (3, dep["sha256"]))
        self.assertEqual(first["tx_signature"], "SigPeople")
        record.assert_called_once_with(yacht_id, hashlib.sha256(first["canonical_json"].encode()).hexdigest())
        self.assertEqual(self.client.get("/yachts").json()[0]["latest_departure"]["reported_people"], 8)
        # 쿠키 값은 어디에도 저장하지 않습니다.
        self.assertNotIn(phone.cookies["ahoy_browser"], json.dumps(self.client.get(f"/yachts/{yacht_id}").json()))

        self.arrive(dep["id"])
        self.assertEqual(other.delete(url).status_code, 409)  # 입항한 기록은 그대로
        self.depart(yacht_id, 4)
        again = phone.post(url, json={"people": 1}).json()["departure"]  # 다음 출항에는 다시 남길 수 있음
        self.assertEqual((again["my_people"], again["reported_people"]), (1, 1))

    def test_passenger_can_cancel_and_the_cancellation_is_kept(self):
        """취소는 지우지 않고 음수 기록을 더합니다. 다른 휴대폰이 남긴 인원은 취소할 수 없습니다."""
        yacht_id = self.register_yacht().json()["id"]
        dep = self.depart(yacht_id, 5).json()
        phone, url = self.passenger(yacht_id)
        other, _ = self.passenger(yacht_id)
        self.assertEqual(phone.post(url, json={"people": 2}).status_code, 400)  # 쿠키가 없는 브라우저
        for client in (phone, other):
            client.get(url)
        phone.post(url, json={"people": 3})
        self.assertEqual(other.delete(url).status_code, 409)
        self.assertEqual(phone.delete(url).json()["departure"]["reported_people"], 0)
        self.assertEqual(phone.post(url, json={"people": 2}).json()["departure"]["reported_people"], 2)
        counts = self.client.get(f"/public/departures/{dep['id']}").json()["passenger_counts"]
        self.assertEqual([c["people"] for c in counts], [3, -3, 2])

    def test_pressing_many_times_at_once_saves_one_headcount(self):
        """같은 휴대폰이 동시에 여러 번 보내도 하나만 저장하고, 한 출항에 받는 수에는 한도가 있습니다."""
        yacht_id = self.register_yacht().json()["id"]
        self.depart(yacht_id, 5)
        phone, url = self.passenger(yacht_id)
        phone.get(url)
        with ThreadPoolExecutor(8) as pool:
            codes = sorted(pool.map(lambda _: phone.post(url, json={"people": 2}).status_code, range(8)))
        self.assertEqual(codes, [201] + [409] * 7)
        self.assertEqual(phone.get(url).json()["departure"]["reported_people"], 2)
        other, _ = self.passenger(yacht_id)
        other.get(url)
        with patch("app.storage.MAX_PASSENGER_COUNTS", 1):
            self.assertEqual(other.post(url, json={"people": 1}).status_code, 409)
            self.assertEqual(phone.delete(url).status_code, 200)

    def test_passenger_page_is_public_but_its_address_is_admin_only(self):
        """승객 페이지와 QR 은 로그인 없이 열리고, 요트마다 주소가 하나입니다. 업체 계정에는 주소를 주지 않습니다."""
        yacht_id = self.register_yacht().json()["id"]
        token = self.client.get(f"/yachts/{yacht_id}").json()["boarding_token"]
        self.assertNotIn("boarding_token", self.client.get(f"/yachts/{yacht_id}", auth=("crew", "crew-password")).json())
        self.arrive(self.depart(yacht_id, 2).json()["id"])
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}").json()["boarding_token"], token)
        self.client.auth = None
        self.assertEqual(self.client.get(f"/board/{token}").status_code, 200)
        self.assertEqual(self.client.get(f"/board/{token}/qr.svg").headers["content-type"], "image/svg+xml")
        self.assertEqual(self.client.get(f"/public/boarding/{'0' * 32}").status_code, 404)

    def demo_client(self):
        """같은 데이터로 위변조 시연을 켠 앱."""
        context = TestClient(create_app(self.data_dir, self.auth_file, self.operator_file, demo=True))
        client = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        client.auth = ("test", "random:test-password")
        return client

    def test_tamper_demo_is_off_by_default_and_admin_only(self):
        yacht_id = self.register_yacht().json()["id"]
        url = f"/demo/records/{self.depart(yacht_id).json()['id']}"
        demo = self.demo_client()
        for method, path in (("PUT", url), ("DELETE", url), ("POST", f"{url}/restore")):
            self.assertEqual(self.client.request(method, path, json={"passenger_count": 3}).status_code, 404)
            self.assertEqual(demo.request(method, path, json={"passenger_count": 3}, auth=("crew", "crew-password")).status_code, 403)
            self.assertEqual(demo.request(method, path, json={"passenger_count": 3}, auth=("x", "y")).status_code, 401)
        self.assertNotIn("demo", self.client.get(f"/yachts/{yacht_id}").json())
        self.assertEqual([demo.get("/me", auth=a).json()["demo"] for a in (demo.auth, ("crew", "crew-password"))], [True, False])
        self.assertNotIn("service_wallet", self.client.get(f"/yachts/{yacht_id}", auth=("crew", "crew-password")).json())

    def test_tamper_demo_changes_the_real_db_and_restores_it(self):
        """바꾸면 공개 원본의 지문이 체인 값과 달라지고, 시연 중에 입항해도 그 입항을 남긴 채 되돌아갑니다."""
        with patch("app.main.create_yacht_token", return_value=("Mint", "SigMint")):
            yacht = self.register_yacht().json()
        dep = self.client.post(f"/yachts/{yacht['id']}/departures", json={"passenger_count": 5, "crew_count": 2, "checks": CHECKS}).json()
        demo, url = self.demo_client(), f"/demo/records/{dep['id']}"
        self.assertEqual(demo.put(url, json={"passenger_count": 3}).status_code, 409)  # 체인에 없는 기록
        with patch("app.main.record_hash", return_value="SigDep"):
            dep = self.client.post(f"/departures/{dep['id']}/chain").json()
        for number in (5, 1):  # 지금과 같은 값, 선원보다 적은 값
            self.assertEqual(demo.put(url, json={"passenger_count": number}).status_code, 409)
        self.assertEqual(demo.put(url, json={"passenger_count": 3}).status_code, 200)
        self.assertEqual(demo.put(url, json={"passenger_count": 4}).status_code, 200)  # 여러 번 바꿔도
        self.assertEqual(demo.put(url, json={"passenger_count": 3}).status_code, 200)  # 처음 값으로 되돌아가야 함
        changed = self.client.get(f"/public/departures/{dep['id']}").json()["canonical_json"]
        self.assertEqual(changed, dep["canonical_json"].replace('"passenger_count":5', '"passenger_count":3'))
        self.assertEqual(demo.get(f"/yachts/{yacht['id']}").json()["demo"], [{"record_id": dep["id"], "deleted": False, "created_at": None}])
        arrival = json.loads(self.arrive(dep["id"]).json()["arrival_json"])
        self.assertEqual(arrival["departure_sha256"], dep["sha256"])
        self.assertEqual(demo.post(f"{url}/restore").status_code, 200)
        restored = storage.find_departure(self.data_dir, dep["id"])
        self.assertEqual((restored["canonical_json"], restored["passenger_count"]), (dep["canonical_json"], 5))
        self.assertTrue(restored["arrived_at"])
        self.assertEqual(demo.post(f"{url}/restore").status_code, 409)

        url = f"/demo/records/{yacht['id']}"
        self.assertEqual(demo.delete(url).status_code, 409)  # 요트는 지우지 않음
        def state():
            return demo.get(f"/yachts/{yacht['id']}").json()
        before = state()
        for body in ({"name": ""}, {"capacity": 0}, {"capacity": 201}):
            self.assertEqual(demo.put(url, json=body).status_code, 422)
        for body in ({}, {"capacity": 10}, {"passenger_count": 3}):
            self.assertEqual(demo.put(url, json=body).status_code, 409)
        self.assertEqual(state(), before)
        self.assertEqual(demo.put(url, json={"name": "Fake", "owner_name": "B", "capacity": 12}).status_code, 200)
        history = state()
        original = json.loads(history["registration_json"])
        self.assertEqual((original["name"], original["owner_name"], original["capacity"]), ("Fake", "B", 12))
        self.assertEqual((history["name"], history["owner_name"], history["capacity"]), ("Fake", "B", 12))
        demo.post(f"{url}/restore")
        self.assertEqual(state(), before)
        # 손으로 원래 값을 다시 넣어도 되돌린 것과 같음
        demo.put(url, json={"capacity": 12})
        demo.put(url, json={"capacity": 10})
        self.assertEqual(state(), before)

        # 정원을 정식으로 바꾼 뒤에는 등록 원본이 아니라 마지막 정원 기록이 바뀌고, 시연 중에 새로 저장한 정원은 지킴
        self.client.patch(f"/yachts/{yacht['id']}", json={"capacity": 8})
        demo.put(url, json={"capacity": 20})
        self.assertEqual([c["capacity"] for c in state()["capacity_changes"]], [10, 20])
        self.assertEqual(state()["registration_json"], yacht["registration_json"])
        self.client.patch(f"/yachts/{yacht['id']}", json={"capacity": 9})
        self.assertEqual(demo.put(url, json={"capacity": 30}).status_code, 409)
        self.assertEqual(demo.post(f"{url}/restore").status_code, 200)
        self.assertEqual(([c["capacity"] for c in state()["capacity_changes"]], state()["capacity"]), ([10, 8, 9], 9))

    def test_tamper_demo_deletes_and_restores_everything(self):
        yacht_id = self.register_yacht().json()["id"]
        dep = self.depart(yacht_id).json()
        phone, board = self.passenger(yacht_id)
        phone.get(board)
        phone.post(board, json={"people": 3})
        public = f"/public/departures/{dep['id']}"
        before = self.client.get(public).json(), storage.find_departure(self.data_dir, dep["id"])
        demo, url = self.demo_client(), f"/demo/records/{dep['id']}"
        self.assertEqual(demo.put(url, json={"passenger_count": 7}).status_code, 200)  # 바꾼 뒤 지워도 처음 값으로
        self.assertEqual(demo.delete(url).status_code, 200)
        self.assertEqual(self.client.get(public).status_code, 404)
        self.assertEqual(demo.get(f"/yachts/{yacht_id}").json()["passenger_counts"], [])
        # 지운 사이 다시 출항하면 운항 중인 기록이 둘이 되므로, 입항한 뒤에만 되돌립니다.
        second = self.depart(yacht_id).json()
        phone.post(board, json={"people": 1})
        self.assertEqual(demo.post(f"{url}/restore").status_code, 409)
        self.arrive(second["id"])
        self.assertEqual(demo.post(f"{url}/restore").status_code, 200)
        self.assertEqual((self.client.get(public).json(), storage.find_departure(self.data_dir, dep["id"])), before)
        self.assertEqual(demo.get(f"/yachts/{yacht_id}").json()["demo"], [])

    def test_crew_cannot_exceed_people_on_board(self):
        yacht_id = self.register_yacht().json()["id"]
        res = self.client.post(f"/yachts/{yacht_id}/departures", json={"passenger_count": 2, "crew_count": 3, "checks": CHECKS})
        self.assertEqual(res.status_code, 422)

    def test_duplicate_vessel_number_is_rejected(self):
        """대소문자와 앞뒤 공백만 다른 선박번호는 409 이고 토큰도 발행하지 않습니다."""
        self.assertEqual(self.register_yacht("BC-204").status_code, 201)
        with patch("app.main.create_yacht_token") as mint:
            self.assertEqual(self.register_yacht(" bc-204 ").status_code, 409)
        mint.assert_not_called()
        self.assertEqual(len(self.client.get("/yachts").json()), 1)
        self.assertEqual(self.register_yacht("BC-205").status_code, 201)

    def test_same_file_again_gets_a_new_record_fingerprint(self):
        """같은 파일을 같은 초에 다시 올려도 기록 지문은 다르고, 전에 올린 파일을 알려 주며, 순서가 유지됩니다."""
        yacht_id = self.register_yacht().json()["id"]
        with patch("app.main.now_utc", return_value="2026-12-07T01:00:00+00:00"):
            uploads = [self.upload(yacht_id, body).json() for body in (b"A", b"A", b"B", b"C", b"D", b"E")]
        first, again, other = uploads[:3]
        self.assertIsNone(first["same_as"])
        self.assertEqual(again["same_as"], {"file_name": "registration.pdf", "created_at": "2026-12-07T01:00:00+00:00"})
        self.assertIsNone(other["same_as"])
        self.assertEqual(first["sha256"], again["sha256"])
        self.assertNotEqual(first["record_sha256"], again["record_sha256"])
        documents = self.client.get(f"/yachts/{yacht_id}").json()["documents"]
        self.assertEqual([d["record_sha256"] for d in documents], [u["record_sha256"] for u in uploads])
        original = json.loads(documents[0]["canonical_json"])
        self.assertEqual(original, {
            "schema": "ahoy:document:v1", "document_id": first["id"], "yacht_id": yacht_id, "kind": "등록증",
            "file_sha256": first["sha256"], "created_at": "2026-12-07T01:00:00+00:00",
        })
        self.assertEqual(hashlib.sha256(documents[0]["canonical_json"].encode()).hexdigest(), first["record_sha256"])

    def test_file_name_is_shown_to_admin_only(self):
        """서류 파일명은 관리자에게만 보이고, 경로가 섞여 와도 이름만 남깁니다."""
        yacht_id = self.register_yacht().json()["id"]
        self.client.post(f"/yachts/{yacht_id}/documents", data={"kind": "보험"}, files={"file": ("C:\\서류\\보험 증권.pdf", b"x")})
        self.assertEqual(self.client.get(f"/yachts/{yacht_id}").json()["documents"][0]["file_name"], "보험 증권.pdf")
        crew = self.client.get(f"/yachts/{yacht_id}", auth=("crew", "crew-password")).json()
        self.assertNotIn("file_name", crew["documents"][0])

    def test_static_assets_are_served_with_auth(self):
        """정적 JS/CSS 자산이 Basic 인증 후 정상 서빙됩니다."""
        css = self.client.get("/assets/css/main.css")
        js = self.client.get("/assets/js/app.js")
        self.assertEqual(css.status_code, 200)
        self.assertEqual(js.status_code, 200)

    def test_browser_revalidates_pages_and_assets(self):
        """배포 뒤 예전 JS·CSS 가 새 HTML 과 섞이지 않도록 모두 no-cache 이고, 링크된 파일이 실제로 있습니다."""
        for page in ("/", "/admin", "/check", f"/verify/{'0' * 32}"):
            response = self.client.get(page)
            self.assertEqual(response.headers["cache-control"], "no-cache")
            assets = re.findall(r'(?:href|src)="(/assets/[^"]+)"', response.text)
            self.assertEqual(len(assets), 2, page)
            for path in assets:
                asset = self.client.get(path)
                self.assertEqual((asset.status_code, asset.headers["cache-control"]), (200, "no-cache"))
                again = self.client.get(path, headers={"If-None-Match": asset.headers["etag"]})
                self.assertEqual(again.status_code, 304)


class BasicAuthTests(unittest.TestCase):
    """HTTP Basic 로그인 테스트."""

    def setUp(self):
        """로그인 파일을 만들고, 기본 인증 정보가 없는 클라이언트를 준비합니다."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name) / "data"
        self.secret_path = Path(self.temp_dir.name) / "basic-auth.txt"
        self.secret_path.write_text("captain:correct-horse-battery-staple\n", encoding="utf-8")
        self.client_context = TestClient(create_app(data_dir=self.data_dir, auth_file=self.secret_path))
        self.client = self.client_context.__enter__()

    def tearDown(self):
        """앱을 종료하고 임시 폴더를 지웁니다."""
        self.client_context.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def test_all_routes_require_basic_auth(self):
        """로그인 없이 접근하면 401 과 ``WWW-Authenticate`` 헤더가 옵니다."""
        for method, path in (("get", "/"), ("get", "/yachts/missing"), ("post", "/yachts")):
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, auth=None)
                self.assertEqual(response.status_code, 401)
                self.assertTrue(response.headers.get("www-authenticate", "").startswith("Basic"))

    def test_valid_credentials_allow_access(self):
        """맞는 아이디·비밀번호는 통과합니다."""
        response = self.client.get("/", auth=("captain", "correct-horse-battery-staple"))
        self.assertEqual(response.status_code, 200)

    def test_invalid_credentials_are_rejected(self):
        """틀린 비밀번호는 401 입니다."""
        response = self.client.get("/", auth=("captain", "wrong"))
        self.assertEqual(response.status_code, 401)

    def test_malformed_authorization_header_is_rejected(self):
        """형식이 깨졌거나 Basic 이 아닌 ``Authorization`` 헤더는 401 입니다."""
        valid = base64.b64encode(b"captain:correct-horse-battery-staple").decode()
        no_colon = base64.b64encode(b"captain").decode()
        for header in ("Basic", "Basic !!!", f"Basic {no_colon}", f"Bearer {valid}"):
            with self.subTest(header=header):
                response = self.client.get("/", headers={"Authorization": header})
                self.assertEqual(response.status_code, 401)

    def test_non_ascii_wrong_credentials_are_rejected(self):
        """한글이 섞인 틀린 아이디·비밀번호는 500 이 아니라 401 입니다."""
        for auth in (("선장", "correct-horse-battery-staple"), ("captain", "비밀번호")):
            with self.subTest(auth=auth):
                response = self.client.get("/", auth=auth)
                self.assertEqual(response.status_code, 401)

    def test_non_ascii_credentials_allow_access(self):
        """로그인 파일에 한글 아이디·비밀번호를 설정해도 로그인할 수 있습니다."""
        self.secret_path.write_text("선장:비밀번호-1234\n", encoding="utf-8")
        # 로그인 파일은 서버 시작 때 읽으므로 앱을 새로 띄웁니다.
        with TestClient(create_app(data_dir=self.data_dir, auth_file=self.secret_path)) as client:
            self.assertEqual(client.get("/", auth=("선장", "비밀번호-1234")).status_code, 200)
            self.assertEqual(client.get("/", auth=("선장", "비밀번호-9999")).status_code, 401)

    def test_extra_line_adds_admin_account(self):
        """로그인 파일에 줄을 더하면 같은 권한의 관리자 계정이 하나 더 생기고, 기존 계정도 그대로 됩니다."""
        self.secret_path.write_text("captain:correct-horse-battery-staple\njudge:ahoy-judge\n", encoding="utf-8")
        with TestClient(create_app(data_dir=self.data_dir, auth_file=self.secret_path)) as client:
            for username, password in (("captain", "correct-horse-battery-staple"), ("judge", "ahoy-judge")):
                me = client.get("/me", auth=(username, password)).json()
                self.assertEqual((me["username"], me["role"]), (username, "admin"))
            self.assertEqual(client.get("/admin", auth=("judge", "ahoy-judge")).status_code, 200)
            self.assertEqual(client.get("/", auth=("judge", "correct-horse-battery-staple")).status_code, 401)

    def test_missing_credentials_file_fails_app_startup(self):
        """로그인 파일이 없으면 앱이 시작하지 않습니다."""
        self.secret_path.unlink()
        with self.assertRaises(RuntimeError):
            with TestClient(create_app(data_dir=self.data_dir, auth_file=self.secret_path)):
                pass



class MigrationTests(unittest.TestCase):
    """DB 스키마 마이그레이션 테스트."""

    def test_adds_mint_address_column_to_existing_database(self):
        """예전 DB 에 ``mint_address`` 컬럼이 추가되고 기존 행은 유지되며, 두 번 실행해도 안전합니다."""
        from app.storage import initialize_storage

        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            connection = sqlite3.connect(data_dir / "app.db")
            connection.execute(
                "CREATE TABLE yachts (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "vessel_number TEXT NOT NULL, owner_name TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            connection.execute("INSERT INTO yachts VALUES ('y1', 'A', 'B', 'C', 'now')")
            connection.commit()
            connection.close()

            initialize_storage(data_dir)
            initialize_storage(data_dir)  # idempotent

            connection = sqlite3.connect(data_dir / "app.db")
            columns = [row[1] for row in connection.execute("PRAGMA table_info(yachts)")]
            row = connection.execute("SELECT id, mint_address FROM yachts").fetchone()
            connection.close()
        self.assertIn("mint_address", columns)
        self.assertEqual(row, ("y1", None))

    def test_creates_departures_table_on_existing_database(self):
        """예전 DB 를 열어 초기화해도 ``departures`` 테이블이 생성됩니다."""
        from app.storage import initialize_storage, insert_departure, find_yacht_departures

        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            connection = sqlite3.connect(data_dir / "app.db")
            connection.execute(
                "CREATE TABLE yachts (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "vessel_number TEXT NOT NULL, owner_name TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            connection.execute("INSERT INTO yachts VALUES ('y1', 'ABC호', 'BS-1', '김선장', '2026-12-06T01:00:00+00:00')")
            connection.commit()
            connection.close()

            initialize_storage(data_dir)
            insert_departure(
                data_dir=data_dir,
                departure_id="d1",
                yacht_id="y1",
                inspector_name="김선장",
                passenger_count=5,
                checks_json='{"신분증":true,"구명조끼":true}',
                manifest_file_name=None,
                manifest_file_sha256=None,
                canonical_json='{"id":"d1"}',
                sha256="a" * 64,
                created_at="2026-12-06T02:00:00+00:00",
            )
            deps = find_yacht_departures(data_dir, "y1")
        self.assertEqual(len(deps), 1)
        self.assertEqual(deps[0]["passenger_count"], 5)
        self.assertIsNone(deps[0]["tx_signature"])

    def test_old_records_survive_and_do_not_count_as_at_sea(self):
        """직전 버전 DB 를 열어도 원본·해시·거래 번호가 그대로이고, 예전 출항은 운항 중으로 세지 않습니다."""
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            with closing(sqlite3.connect(data_dir / "app.db")) as connection, connection:
                connection.executescript("""
                    CREATE TABLE yachts (id TEXT PRIMARY KEY, name TEXT NOT NULL, vessel_number TEXT NOT NULL,
                        owner_name TEXT NOT NULL, created_at TEXT NOT NULL, mint_address TEXT);
                    CREATE TABLE documents (id TEXT PRIMARY KEY, yacht_id TEXT NOT NULL, kind TEXT NOT NULL,
                        sha256 TEXT NOT NULL, created_at TEXT NOT NULL, storage_name TEXT NOT NULL);
                    CREATE TABLE departures (id TEXT PRIMARY KEY, yacht_id TEXT NOT NULL,
                        inspector_name TEXT NOT NULL DEFAULT '', passenger_count INTEGER NOT NULL, checks_json TEXT NOT NULL,
                        manifest_file_name TEXT, manifest_file_sha256 TEXT, canonical_json TEXT NOT NULL,
                        sha256 TEXT NOT NULL, tx_signature TEXT, created_at TEXT NOT NULL);
                    INSERT INTO yachts VALUES ('y1','A','DUP','C','2026-12-06T01:00:00+00:00','Mint'),
                                              ('y2','B','DUP','C','2026-12-06T01:00:00+00:00',NULL);
                    INSERT INTO documents VALUES ('f1','y1','보험','hash','2026-12-06T01:00:00+00:00','f1.upload');
                    INSERT INTO departures VALUES ('d1','y1','',5,'{}',NULL,NULL,'{"v":1}','h1','Sig1','2026-12-06T02:00:00+00:00'),
                                                  ('d2','y1','',5,'{}',NULL,NULL,'{"v":1}','h2',NULL,'2026-12-06T03:00:00+00:00');
                """)
            storage.initialize_storage(data_dir)
            storage.initialize_storage(data_dir)
            yachts = {y["id"]: y for y in storage.list_yachts(data_dir)}
            self.assertEqual(set(yachts), {"y1", "y2"})
            self.assertEqual((yachts["y1"]["capacity"], yachts["y1"]["at_sea"]), (None, None))
            old = storage.find_departure(data_dir, "d1")
            self.assertEqual((old["canonical_json"], old["sha256"], old["tx_signature"]), ('{"v":1}', "h1", "Sig1"))
            self.assertEqual(old["reported_people"], 0)
            first, second = (storage.find_yacht_history(data_dir, yacht_id) for yacht_id in ("y1", "y2"))
            self.assertIsNone(first["registration_json"])
            self.assertTrue(first["boarding_token"] and first["boarding_token"] != second["boarding_token"])
            [document] = first["documents"]
            self.assertEqual((document["sha256"], document["file_name"], document["record_sha256"]), ("hash", None, None))
            self.assertFalse(storage.set_arrival(data_dir, "d1", "2026-12-07T00:00:00+00:00", "{}", "h"))


if __name__ == "__main__":
    unittest.main()
