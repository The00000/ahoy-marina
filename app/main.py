"""Ahoy Marina 웹 서버 (FastAPI).

이 파일이 하는 일 (전체 흐름은 docs/FLOW.md 참고):
  1. POST /yachts                 요트 등록 → DB 저장 → chain.create_yacht_token() 으로 요트 토큰 발행
  2. POST /yachts/{id}/documents  서류 업로드 → SHA-256 해시 계산 → 파일·DB 저장 → chain.record_hash() 로 온체인 기록
  3. GET  /yachts/{id}            요트 정보 + 서류 목록(해시, 시각) 조회
  4. GET  /                       간단한 웹 화면(app/index.html)

블록체인 코드는 전부 chain/ 폴더에 있고, 이 파일은 chain 의 함수 두 개
(create_yacht_token, record_hash)만 부릅니다. 그래서 나중에 chain/ 내부를
Rust 등으로 바꿔도 이 파일은 고칠 필요가 없습니다.
"""

import hashlib
import hmac
import logging
import os
import sqlite3
import uuid
from base64 import b64decode
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator

# app/ 이 아는 chain 함수는 이 두 개뿐 (chain/__init__.py)
from chain import create_yacht_token, record_hash

logger = logging.getLogger(__name__)
# 업로드 파일 최대 크기: 10 MiB
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# 데이터 폴더(DB + 업로드 파일). 서버에서는 /home/to/ahoy-data 가 컨테이너의 /data 로 연결됨
DEFAULT_DATA_DIR = Path(os.environ.get("AHOY_DATA_DIR", "/data"))
# 로그인 아이디:비밀번호 파일. /secrets 는 읽기 전용으로 연결된 비밀값 폴더
DEFAULT_AUTH_FILE = Path(os.environ.get("AHOY_BASIC_AUTH_FILE", "/secrets/basic-auth.txt"))


class YachtCreate(BaseModel):
    """요트 등록 요청 본문(JSON)의 모양. FastAPI가 이 규칙으로 입력을 자동 검사합니다.

    예: {"name": "Sea Star", "vessel_number": "BC-204", "owner_name": "홍길동"}
    """

    name: str = Field(min_length=1, max_length=200)
    vessel_number: str = Field(min_length=1, max_length=100)
    owner_name: str = Field(min_length=1, max_length=200)

    @field_validator("name", "vessel_number", "owner_name")
    @classmethod
    def strip_text(cls, value: str) -> str:
        """앞뒤 공백을 지우고, 공백만 있는 값은 거절합니다 (422 오류)."""
        value = value.strip()
        if not value:
            raise ValueError("값을 입력해 주세요.")
        return value


def connect(db_path: Path) -> sqlite3.Connection:
    """SQLite DB 연결을 엽니다.

    입력: DB 파일 경로 / 출력: 연결 객체 (결과 행을 row["컬럼"] 처럼 읽을 수 있음)
    외래키(ON DELETE CASCADE)가 동작하도록 foreign_keys 를 켭니다.
    """
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_storage(data_dir: Path) -> None:
    """서버 시작 시 1번 호출: 폴더와 DB 테이블을 준비합니다. (호출: create_app 의 lifespan)

    - data_dir/uploads/ 폴더 생성 (본인만 읽기/쓰기, 0700)
    - data_dir/app.db 생성 (0600)
    - 테이블 2개:
        yachts    : 요트 1척 = 1행. mint_address = 요트 토큰 주소(발행 실패 시 NULL)
        documents : 서류 1건 = 1행. sha256 = 파일 해시, storage_name = 실제 저장 파일 이름
    - 예전 DB에 mint_address 컬럼이 없으면 추가 (간단한 마이그레이션)
    여러 번 호출해도 안전합니다 (IF NOT EXISTS).
    """
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    uploads_dir = data_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    db_path = data_dir / "app.db"
    db_path.touch(mode=0o600, exist_ok=True)
    os.chmod(db_path, 0o600)
    with closing(connect(db_path)) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS yachts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                vessel_number TEXT NOT NULL,
                owner_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                mint_address TEXT
            );
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                yacht_id TEXT NOT NULL REFERENCES yachts(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('등록증', '정비', '보험')),
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                storage_name TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_documents_yacht_created
                ON documents(yacht_id, created_at);
            """
        )
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(yachts)")}
        if "mint_address" not in columns:
            connection.execute("ALTER TABLE yachts ADD COLUMN mint_address TEXT")
            connection.commit()


def now_utc() -> str:
    """현재 시각을 UTC ISO 문자열로 돌려줍니다. 예: 2026-12-05T03:30:00+00:00"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_basic_auth(auth_file: Path) -> tuple[str, str]:
    """로그인 정보 파일("아이디:비밀번호" 한 줄)을 읽어 (아이디, 비밀번호)를 돌려줍니다.

    파일이 없거나 형식이 틀리면 서버가 아예 시작하지 않도록 오류를 냅니다.
    (호출: create_app 의 lifespan)
    """
    try:
        credentials = auth_file.read_text(encoding="utf-8").rstrip("\r\n")
    except OSError as exc:
        raise RuntimeError(f"Required Basic Auth credentials file is unavailable: {auth_file}") from exc
    if ":" not in credentials:
        raise RuntimeError("Basic Auth credentials file must contain username:password on one line")
    username, password = credentials.split(":", 1)
    if not username or not password or "\n" in credentials or "\r" in credentials:
        raise RuntimeError("Basic Auth credentials file contains invalid credentials")
    return username, password


def create_app(data_dir: Path = DEFAULT_DATA_DIR, auth_file: Path = DEFAULT_AUTH_FILE) -> FastAPI:
    """FastAPI 앱을 만들어 돌려줍니다. 아래의 모든 API 함수는 이 안에서 정의됩니다.

    입력: 데이터 폴더, 로그인 정보 파일 (테스트에서는 임시 폴더를 넣음)
    출력: uvicorn 이 실행할 앱 객체
    """
    data_dir = Path(data_dir)
    auth_file = Path(auth_file)
    db_path = data_dir / "app.db"

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # 서버가 켜질 때 1번: 로그인 정보 읽기 → 폴더/DB 준비. yield 뒤는 서버 종료 시점.
        app.state.basic_auth = load_basic_auth(auth_file)
        initialize_storage(data_dir)
        yield

    app = FastAPI(title="Ahoy Marina", lifespan=lifespan)
    app.state.data_dir = data_dir

    @app.middleware("http")
    async def require_basic_auth(request: Request, call_next):
        """모든 요청 앞에서 실행되는 문지기(미들웨어): HTTP Basic 로그인 검사.

        브라우저가 보낸 "Authorization: Basic base64(아이디:비밀번호)" 를 풀어서 비교하고,
        틀리면 401 을 돌려줘 브라우저가 로그인 창을 띄우게 합니다.
        hmac.compare_digest 는 비교 시간으로 비밀번호를 추측하는 공격을 막는 비교 함수입니다.
        """
        username, password = getattr(app.state, "basic_auth", (None, None))
        authorization = request.headers.get("authorization", "")
        try:
            scheme, encoded = authorization.split(" ", 1)
            supplied = b64decode(encoded, validate=True).decode("utf-8")
            supplied_username, supplied_password = supplied.split(":", 1)
        except (ValueError, UnicodeDecodeError):
            supplied_username, supplied_password = "", ""
            scheme = ""
        if (
            scheme.lower() != "basic"
            or not hmac.compare_digest(supplied_username, username or "")
            or not hmac.compare_digest(supplied_password, password or "")
        ):
            return HTMLResponse(
                "Authentication required", status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Ahoy Marina"'},
            )
        return await call_next(request)

    @app.get("/", response_class=HTMLResponse)
    def homepage() -> str:
        """GET / : 웹 화면(app/index.html)을 그대로 돌려줍니다."""
        return Path(__file__).with_name("index.html").read_text(encoding="utf-8")

    @app.post("/yachts", status_code=201)
    def register_yacht(payload: YachtCreate) -> dict:
        """POST /yachts : 요트 등록 + 요트 토큰 발행.

        순서: ① 요트 ID(랜덤 32자) 만들기 → ② yachts 테이블에 저장
              → ③ chain.create_yacht_token(yacht_id) 로 Solana devnet 에 토큰 1개 발행
              → ④ 성공하면 받은 mint 주소를 DB 에 저장
        출력: 요트 정보 JSON (mint_address 는 발행 실패/지갑 없음이면 null)
        토큰 발행이 실패해도 요트 등록 자체는 성공으로 처리합니다.
        """
        # ① 요트 고유 ID
        yacht_id = uuid.uuid4().hex
        created_at = now_utc()
        connection = connect(db_path)
        try:
            with connection:
                connection.execute(
                    "INSERT INTO yachts (id, name, vessel_number, owner_name, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (yacht_id, payload.name, payload.vessel_number, payload.owner_name, created_at),
                )
        finally:
            connection.close()

        # ③ 블록체인: 요트 토큰 발행 (chain/__init__.py → chain/solana_token.py)
        mint_address = create_yacht_token(yacht_id)
        # ④ 발행 성공 시 토큰 주소 저장
        if mint_address:
            connection = connect(db_path)
            try:
                with connection:
                    connection.execute(
                        "UPDATE yachts SET mint_address = ? WHERE id = ?", (mint_address, yacht_id)
                    )
            finally:
                connection.close()
        return {
            "id": yacht_id,
            "name": payload.name,
            "vessel_number": payload.vessel_number,
            "owner_name": payload.owner_name,
            "created_at": created_at,
            "mint_address": mint_address,
        }

    @app.post("/yachts/{yacht_id}/documents", status_code=201)
    def upload_document(
        yacht_id: str,
        kind: str = Form(...),
        file: UploadFile = File(...),
    ) -> dict:
        """POST /yachts/{yacht_id}/documents : 서류 업로드 + 해시 온체인 기록.

        입력: 서류 종류(등록증/정비/보험), 파일
        순서: ① 종류·요트 존재 확인 → ② 파일 읽기(10MiB 초과면 413)
              → ③ SHA-256 해시 계산 → ④ 파일을 uploads/ 에 저장 + documents 행 추가
              → ⑤ chain.record_hash(yacht_id, 해시) 로 Solana devnet Memo 기록
        출력: {id, kind, sha256, created_at}

        해시란? 파일 내용을 64자 지문으로 바꾼 값. 파일이 1바이트만 바뀌어도 해시가 완전히 달라지므로,
        나중에 같은 파일의 해시를 다시 계산해 온체인 기록과 비교하면 위변조 여부를 알 수 있습니다.
        파일 자체는 체인에 올리지 않고(개인정보·비용 문제) 해시만 올립니다.
        """
        # ① 입력 검사
        if kind not in {"등록증", "정비", "보험"}:
            raise HTTPException(status_code=422, detail="지원하지 않는 서류 종류입니다.")

        connection = connect(db_path)
        try:
            yacht_exists = connection.execute(
                "SELECT 1 FROM yachts WHERE id = ?", (yacht_id,)
            ).fetchone()
        finally:
            connection.close()
        if yacht_exists is None:
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")

        # ② 최대 크기 + 1바이트까지만 읽어서, 넘치면 너무 큰 파일로 판단
        content = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="파일 크기는 10MiB 이하여야 합니다.")

        # ③ SHA-256 해시 (16진수 64자)
        digest = hashlib.sha256(content).hexdigest()
        created_at = now_utc()
        document_id = uuid.uuid4().hex
        storage_name = f"{document_id}.upload"
        upload_path = data_dir / "uploads" / storage_name
        # ④ 파일 저장(같은 이름이 있으면 실패하도록 O_EXCL) → DB 행 추가.
        #    DB 저장이 실패하면 방금 저장한 파일을 지워 파일/DB 가 어긋나지 않게 함.
        descriptor = os.open(upload_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as stored_file:
                stored_file.write(content)
            connection = connect(db_path)
            try:
                with connection:
                    connection.execute(
                        "INSERT INTO documents (id, yacht_id, kind, sha256, created_at, storage_name) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (document_id, yacht_id, kind, digest, created_at, storage_name),
                    )
            finally:
                connection.close()
        except Exception:
            upload_path.unlink(missing_ok=True)
            raise
        finally:
            file.file.close()

        # ⑤ 블록체인: 해시를 Memo 로 기록 (chain/__init__.py → chain/solana_memo.py).
        #    실패해도 업로드는 성공. 반환된 트랜잭션 서명은 아직 저장하지 않음.
        record_hash(yacht_id, digest)
        return {"id": document_id, "kind": kind, "sha256": digest, "created_at": created_at}

    @app.get("/yachts/{yacht_id}")
    def yacht_history(yacht_id: str) -> dict:
        """GET /yachts/{yacht_id} : 요트 정보 + 서류 이력 조회.

        출력: {id, name, vessel_number, owner_name, created_at, mint_address,
               documents: [{kind, sha256, created_at}, ...]}  (서류는 오래된 순)
        """
        connection = connect(db_path)
        try:
            yacht = connection.execute(
                "SELECT id, name, vessel_number, owner_name, created_at, mint_address "
                "FROM yachts WHERE id = ?",
                (yacht_id,),
            ).fetchone()
            if yacht is None:
                raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")
            documents = connection.execute(
                "SELECT kind, sha256, created_at FROM documents "
                "WHERE yacht_id = ? ORDER BY created_at, id",
                (yacht_id,),
            ).fetchall()
        finally:
            connection.close()
        return {
            **dict(yacht),
            "documents": [dict(document) for document in documents],
        }

    return app


# uvicorn app.main:app 이 실행하는 실제 앱 (Dockerfile 의 CMD 참고)
app = create_app()
