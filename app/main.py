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

from chain import create_yacht_token, record_hash

logger = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
DEFAULT_DATA_DIR = Path(os.environ.get("AHOY_DATA_DIR", "/data"))
DEFAULT_AUTH_FILE = Path(os.environ.get("AHOY_BASIC_AUTH_FILE", "/secrets/basic-auth.txt"))


class YachtCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    vessel_number: str = Field(min_length=1, max_length=100)
    owner_name: str = Field(min_length=1, max_length=200)

    @field_validator("name", "vessel_number", "owner_name")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("값을 입력해 주세요.")
        return value


def connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_storage(data_dir: Path) -> None:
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
                storage_name TEXT NOT NULL,
                tx_signature TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_documents_yacht_created
                ON documents(yacht_id, created_at);
            """
        )
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(yachts)")}
        if "mint_address" not in columns:
            connection.execute("ALTER TABLE yachts ADD COLUMN mint_address TEXT")
            connection.commit()
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(documents)")}
        if "tx_signature" not in columns:
            connection.execute("ALTER TABLE documents ADD COLUMN tx_signature TEXT")
            connection.commit()


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_basic_auth(auth_file: Path) -> tuple[str, str]:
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
    data_dir = Path(data_dir)
    auth_file = Path(auth_file)
    db_path = data_dir / "app.db"

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        app.state.basic_auth = load_basic_auth(auth_file)
        initialize_storage(data_dir)
        yield

    app = FastAPI(title="Ahoy Marina", lifespan=lifespan)
    app.state.data_dir = data_dir

    @app.middleware("http")
    async def require_basic_auth(request: Request, call_next):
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
        return Path(__file__).with_name("index.html").read_text(encoding="utf-8")

    @app.post("/yachts", status_code=201)
    def register_yacht(payload: YachtCreate) -> dict:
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

        mint_address = create_yacht_token(yacht_id)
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
        if kind not in {"등록증", "정비", "보험"}:
            raise HTTPException(status_code=422, detail="지원하지 않는 서류 종류입니다.")

        connection = connect(db_path)
        try:
            yacht = connection.execute(
                "SELECT mint_address FROM yachts WHERE id = ?", (yacht_id,)
            ).fetchone()
        finally:
            connection.close()
        if yacht is None:
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")

        content = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="파일 크기는 10MiB 이하여야 합니다.")

        digest = hashlib.sha256(content).hexdigest()
        created_at = now_utc()
        document_id = uuid.uuid4().hex
        storage_name = f"{document_id}.upload"
        upload_path = data_dir / "uploads" / storage_name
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

        tx_signature = record_hash(yacht_id, digest, mint_address=yacht["mint_address"])
        if tx_signature:
            connection = connect(db_path)
            try:
                with connection:
                    connection.execute(
                        "UPDATE documents SET tx_signature = ? WHERE id = ?",
                        (tx_signature, document_id),
                    )
            finally:
                connection.close()
        return {
            "id": document_id,
            "kind": kind,
            "sha256": digest,
            "created_at": created_at,
            "tx_signature": tx_signature,
        }

    @app.get("/yachts/{yacht_id}")
    def yacht_history(yacht_id: str) -> dict:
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
                "SELECT kind, sha256, created_at, tx_signature FROM documents "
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


app = create_app()
