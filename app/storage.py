"""SQLite DB 와 업로드 파일 저장.

DB 스키마, SQL, 데이터 폴더 구조(``app.db``, ``uploads/``)는 이 모듈만 압니다.
HTTP 는 모르므로 "없음"은 ``None``/``False`` 로 알리고, 상태 코드는 ``app/main.py`` 가 정합니다.

``with closing(connect(...)) as connection, connection:`` 는 블록이 끝나면
커밋(예외면 롤백)한 다음 연결을 닫는다는 뜻입니다.
"""

import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path


def connect(db_path: Path) -> sqlite3.Connection:
    """SQLite DB 연결을 엽니다.

    결과 행은 ``row["컬럼"]`` 처럼 이름으로 읽을 수 있고, 외래키(ON DELETE CASCADE)가
    동작하도록 ``foreign_keys`` 를 켠 상태로 돌려줍니다.

    Args:
        db_path: SQLite DB 파일 경로.

    Returns:
        열린 연결 객체. ``with connection:`` 은 커밋/롤백만 하므로 닫는 것은
        호출한 쪽에서 직접 해야 합니다.
    """
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_storage(data_dir: Path) -> None:
    """서버 시작 시 필요한 폴더와 DB 테이블을 준비합니다.

    ``create_app`` 의 lifespan 에서 1번 호출합니다. ``IF NOT EXISTS`` 를 쓰므로
    여러 번 호출해도 안전합니다(멱등).

    만드는 것:
        - ``data_dir/uploads/`` 폴더 (본인만 접근, 0700)
        - ``data_dir/app.db`` 파일 (본인만 읽기/쓰기, 0600)
        - ``yachts`` 테이블: 요트 1척 = 1행. ``mint_address`` 는 요트 토큰 주소
          (발행 실패 시 NULL)
        - ``documents`` 테이블: 서류 1건 = 1행. ``sha256`` 은 파일 해시,
          ``storage_name`` 은 실제 저장 파일 이름

    예전 DB 에 ``mint_address`` 컬럼이 없으면 추가합니다 (간단한 마이그레이션).

    Args:
        data_dir: DB 와 업로드 파일을 둘 데이터 폴더.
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


def insert_yacht(
    data_dir: Path, yacht_id: str, name: str, vessel_number: str, owner_name: str, created_at: str
) -> None:
    """``yachts`` 테이블에 요트 1척을 저장합니다. ``mint_address`` 는 비워 둡니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 요트 ID.
        name: 요트 이름.
        vessel_number: 선박번호.
        owner_name: 소유주 이름.
        created_at: 등록 시각 (UTC ISO 8601).
    """
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute(
            "INSERT INTO yachts (id, name, vessel_number, owner_name, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (yacht_id, name, vessel_number, owner_name, created_at),
        )


def set_mint_address(data_dir: Path, yacht_id: str, mint_address: str) -> None:
    """발행에 성공한 요트 토큰의 mint 주소를 저장합니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 요트 ID.
        mint_address: 요트 토큰의 mint 주소.
    """
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute(
            "UPDATE yachts SET mint_address = ? WHERE id = ?", (mint_address, yacht_id)
        )


def yacht_exists(data_dir: Path, yacht_id: str) -> bool:
    """등록된 요트인지 확인합니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 요트 ID.

    Returns:
        있으면 ``True``.
    """
    with closing(connect(data_dir / "app.db")) as connection:
        row = connection.execute("SELECT 1 FROM yachts WHERE id = ?", (yacht_id,)).fetchone()
    return row is not None


def save_document(
    data_dir: Path, yacht_id: str, kind: str, sha256: str, created_at: str, content: bytes
) -> str:
    """서류 파일을 ``uploads/`` 에 저장하고 ``documents`` 행을 추가합니다.

    파일과 DB 가 어긋나지 않도록, DB 저장이 실패하면 방금 만든 파일을 지웁니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 서류를 붙일 요트 ID.
        kind: 서류 종류.
        sha256: ``content`` 의 SHA-256 (16진수 64자).
        created_at: 업로드 시각 (UTC ISO 8601).
        content: 파일 내용.

    Returns:
        새로 만든 서류 ID.

    Raises:
        Exception: 파일 쓰기나 DB 저장에 실패하면 원래 예외를 그대로 던집니다.
    """
    document_id = uuid.uuid4().hex
    storage_name = f"{document_id}.upload"
    upload_path = data_dir / "uploads" / storage_name
    # O_EXCL: 같은 이름의 파일이 있으면 덮어쓰지 않고 실패
    descriptor = os.open(upload_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stored_file:
            stored_file.write(content)
        with closing(connect(data_dir / "app.db")) as connection, connection:
            connection.execute(
                "INSERT INTO documents (id, yacht_id, kind, sha256, created_at, storage_name) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (document_id, yacht_id, kind, sha256, created_at, storage_name),
            )
    except Exception:
        upload_path.unlink(missing_ok=True)
        raise
    return document_id


def find_yacht_history(data_dir: Path, yacht_id: str) -> dict | None:
    """요트 정보와 서류 이력을 읽습니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 요트 ID.

    Returns:
        ``{id, name, vessel_number, owner_name, created_at, mint_address,
        documents: [{kind, sha256, created_at}, ...]}`` (서류는 오래된 순).
        없는 요트면 ``None``.
    """
    with closing(connect(data_dir / "app.db")) as connection:
        yacht = connection.execute(
            "SELECT id, name, vessel_number, owner_name, created_at, mint_address "
            "FROM yachts WHERE id = ?",
            (yacht_id,),
        ).fetchone()
        if yacht is None:
            return None
        documents = connection.execute(
            "SELECT kind, sha256, created_at FROM documents "
            "WHERE yacht_id = ? ORDER BY created_at, id",
            (yacht_id,),
        ).fetchall()
    return {**dict(yacht), "documents": [dict(document) for document in documents]}
