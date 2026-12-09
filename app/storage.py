"""SQLite DB 와 업로드 파일 저장.

DB 스키마, SQL, 데이터 폴더 구조(``app.db``, ``uploads/``)는 이 모듈만 압니다.
HTTP 는 모르므로 "없음"은 ``None``/``False`` 로 알리고, 상태 코드는 ``app/main.py`` 가 정합니다.

``with closing(connect(...)) as connection, connection:`` 는 블록이 끝나면
커밋(예외면 롤백)한 다음 연결을 닫는다는 뜻입니다.
"""

import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path


# 처음 배포한 뒤에 늘어난 컬럼. 새 DB 도 예전 DB 도 시작할 때 여기서 추가합니다.
ADDED_COLUMNS = {
    "yachts": {
        "mint_address": "TEXT", "capacity": "INTEGER", "capacity_tx_signature": "TEXT", "boarding_token": "TEXT",
        "registration_json": "TEXT", "registration_tx_signature": "TEXT",
    },
    "documents": {"file_name": "TEXT", "canonical_json": "TEXT", "record_sha256": "TEXT", "tx_signature": "TEXT"},
    "departures": {
        "capacity": "INTEGER", "arrived_at": "TEXT", "arrival_json": "TEXT",
        "arrival_sha256": "TEXT", "arrival_tx_signature": "TEXT", "crew_count": "INTEGER",
    },
}
# 운항 중인 출항 기록. 입항 기능이 없던 때의 기록(capacity 없음)은 세지 않습니다.
AT_SEA = "capacity IS NOT NULL AND arrived_at IS NULL"
# 출항 기록과, 승객들이 그 출항에 직접 남긴 인원의 합(취소하면 음수 행이 쌓여 빠집니다).
SELECT_DEPARTURES = (
    "SELECT *, (SELECT COALESCE(SUM(people), 0) FROM passenger_counts WHERE departure_id = departures.id) "
    "AS reported_people FROM departures"
)
# 로그인 없이 쓰는 기능이라, 장난으로 지갑 수수료를 다 쓰지 못하게 출항마다 받는 수를 제한합니다.
MAX_PASSENGER_COUNTS = 200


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
          ``record_sha256`` 은 체인에 올린 기록 지문, ``storage_name`` 은 실제 저장 파일 이름
        - ``departures`` 테이블: 출항 1건 = 1행. 입항하면 같은 행의 ``arrival_*`` 를 채움
        - ``capacity_changes`` 테이블: 정원 저장 1번 = 1행. 덮어쓰지 않는 변경 이력
        - ``passenger_counts`` 테이블: 승객이 남긴 일행 인원 1번 = 1행. 고치지 않고, 취소는 음수 행을 더함
        - ``demo_backups`` 테이블: 위변조 시연으로 바꾸거나 지운 기록의 원래 행. 되돌리면 사라짐

    예전 DB 에 없는 컬럼은 빈 값으로 추가합니다. 기존 행의 값은 바꾸지 않습니다.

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
                created_at TEXT NOT NULL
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
            CREATE TABLE IF NOT EXISTS departures (
                id TEXT PRIMARY KEY,
                yacht_id TEXT NOT NULL REFERENCES yachts(id) ON DELETE CASCADE,
                inspector_name TEXT NOT NULL DEFAULT '',
                passenger_count INTEGER NOT NULL,
                checks_json TEXT NOT NULL,
                manifest_file_name TEXT,
                manifest_file_sha256 TEXT,
                canonical_json TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                tx_signature TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_departures_yacht_created
                ON departures(yacht_id, created_at);
            CREATE TABLE IF NOT EXISTS capacity_changes (
                id INTEGER PRIMARY KEY,
                yacht_id TEXT NOT NULL REFERENCES yachts(id) ON DELETE CASCADE,
                capacity INTEGER NOT NULL,
                changed_at TEXT,
                tx_signature TEXT
            );
            CREATE TABLE IF NOT EXISTS passenger_counts (
                id INTEGER PRIMARY KEY,
                departure_id TEXT NOT NULL REFERENCES departures(id) ON DELETE CASCADE,
                party TEXT NOT NULL,
                people INTEGER NOT NULL,
                canonical_json TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                tx_signature TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_passenger_counts_departure
                ON passenger_counts(departure_id, party);
            CREATE TABLE IF NOT EXISTS demo_backups (
                record_id TEXT PRIMARY KEY,
                yacht_id TEXT NOT NULL,
                deleted INTEGER NOT NULL,
                rows_json TEXT NOT NULL
            );
            """
        )
        for table, added in ADDED_COLUMNS.items():
            columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            for name, kind in added.items():
                if name not in columns:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        # 동시에 저장해도 운항 중인 기록은 요트당 하나만 되도록 DB 가 막습니다.
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_departures_at_sea ON departures(yacht_id) "
            f"WHERE {AT_SEA}"
        )
        # 이력이 생기기 전에 저장한 정원. 언제 저장했는지 몰라서 시각은 비워 둡니다.
        connection.execute(
            "INSERT INTO capacity_changes (yacht_id, capacity, tx_signature) "
            "SELECT id, capacity, capacity_tx_signature FROM yachts "
            "WHERE capacity IS NOT NULL AND id NOT IN (SELECT yacht_id FROM capacity_changes)"
        )
        # 요트에 붙이는 승객용 QR 의 주소. 요트 ID 는 체인에 공개되므로 따로 만든 임의 문자열을 씁니다.
        for row in connection.execute("SELECT id FROM yachts WHERE boarding_token IS NULL").fetchall():
            connection.execute("UPDATE yachts SET boarding_token = ? WHERE id = ?", (uuid.uuid4().hex, row["id"]))
        # 잠시 이름·연락처를 받던 버전의 테이블. 이제 쓰지 않지만, 그때 알린 대로 석 달이 지난 것은 지웁니다.
        if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'boarding_forms'").fetchone():
            connection.execute(
                "DELETE FROM boarding_forms WHERE created_at < strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now', '-3 months')"
            )
        connection.commit()


def insert_yacht(
    data_dir: Path, yacht_id: str, name: str, vessel_number: str, owner_name: str, created_at: str, capacity: int,
    registration_json: str,
) -> bool:
    """``yachts`` 테이블에 요트 1척을 저장합니다. ``mint_address`` 는 비워 둡니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 요트 ID.
        name: 요트 이름.
        vessel_number: 선박번호.
        owner_name: 소유주 이름.
        created_at: 등록 시각 (UTC ISO 8601).
        capacity: 선원을 포함한 최대 승선 인원.
        registration_json: 토큰 발행 거래에 지문을 남길 등록 원본 문자열.

    Returns:
        저장했으면 ``True``. 같은 선박번호(대소문자 무시)가 이미 있으면 ``False``.
    """
    with closing(connect(data_dir / "app.db")) as connection, connection:
        # UNIQUE 인덱스 대신 조건부 INSERT: 이미 중복된 요트가 있는 예전 DB 도 열려야 합니다.
        cursor = connection.execute(
            "INSERT INTO yachts (id, name, vessel_number, owner_name, created_at, capacity, registration_json, boarding_token) "
            "SELECT ?, ?, ?, ?, ?, ?, ?, ? "
            "WHERE NOT EXISTS (SELECT 1 FROM yachts WHERE vessel_number = ? COLLATE NOCASE)",
            (yacht_id, name, vessel_number, owner_name, created_at, capacity, registration_json, uuid.uuid4().hex, vessel_number),
        )
        if cursor.rowcount == 1:
            _add_capacity_change(connection, yacht_id, capacity, created_at)
        return cursor.rowcount == 1


def _add_capacity_change(connection: sqlite3.Connection, yacht_id: str, capacity: int, changed_at: str) -> None:
    connection.execute(
        "INSERT INTO capacity_changes (yacht_id, capacity, changed_at) VALUES (?, ?, ?)", (yacht_id, capacity, changed_at)
    )


def set_capacity(data_dir: Path, yacht_id: str, capacity: int, changed_at: str) -> bool:
    """요트 정원을 저장합니다. 없는 요트면 ``False``. 이미 남긴 출항 기록의 정원은 바뀌지 않습니다.

    정원이 달라지면 예전 정원을 올린 거래 번호는 비웁니다. 저장할 때마다 변경 이력을 한 줄 남깁니다.
    """
    with closing(connect(data_dir / "app.db")) as connection, connection:
        cursor = connection.execute(
            "UPDATE yachts SET capacity = ?1, "
            "capacity_tx_signature = CASE WHEN capacity = ?1 THEN capacity_tx_signature END WHERE id = ?2",
            (capacity, yacht_id),
        )
        if cursor.rowcount == 1:
            _add_capacity_change(connection, yacht_id, capacity, changed_at)
        return cursor.rowcount == 1


def set_capacity_tx_signature(data_dir: Path, yacht_id: str, capacity: int, tx_signature: str) -> None:
    """정원을 올린 거래 번호를 저장합니다. 보내는 사이 정원이 또 바뀌었으면 저장하지 않습니다."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute(
            "UPDATE yachts SET capacity_tx_signature = ? WHERE id = ? AND capacity = ?",
            (tx_signature, yacht_id, capacity),
        )
        connection.execute(
            "UPDATE capacity_changes SET tx_signature = ? "
            "WHERE id = (SELECT MAX(id) FROM capacity_changes WHERE yacht_id = ? AND capacity = ?)",
            (tx_signature, yacht_id, capacity),
        )


def set_mint_address(data_dir: Path, yacht_id: str, mint_address: str, tx_signature: str) -> None:
    """발행에 성공한 요트 토큰의 mint 주소와 발행 거래 번호를 저장합니다."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute(
            "UPDATE yachts SET mint_address = ?, registration_tx_signature = ? WHERE id = ?",
            (mint_address, tx_signature, yacht_id),
        )


def save_document(
    data_dir: Path, document_id: str, yacht_id: str, kind: str, sha256: str, created_at: str, content: bytes,
    file_name: str, canonical_json: str, record_sha256: str,
) -> None:
    """서류 파일을 ``uploads/`` 에 저장하고 ``documents`` 행을 추가합니다.

    파일과 DB 가 어긋나지 않도록, DB 저장이 실패하면 방금 만든 파일을 지웁니다.

    Args:
        data_dir: 데이터 폴더.
        document_id: 서류 ID.
        yacht_id: 서류를 붙일 요트 ID.
        kind: 서류 종류.
        sha256: ``content`` 의 SHA-256 (16진수 64자).
        created_at: 업로드 시각 (UTC ISO 8601).
        content: 파일 내용.
        file_name: 올린 파일 이름. 체인에는 올리지 않습니다.
        canonical_json: 기록 지문을 계산한 원본 문자열.
        record_sha256: ``canonical_json`` 의 SHA-256. 체인에 올라가는 값.

    Raises:
        Exception: 파일 쓰기나 DB 저장에 실패하면 원래 예외를 그대로 던집니다.
    """
    storage_name = f"{document_id}.upload"
    upload_path = data_dir / "uploads" / storage_name
    # O_EXCL: 같은 이름의 파일이 있으면 덮어쓰지 않고 실패
    descriptor = os.open(upload_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stored_file:
            stored_file.write(content)
        with closing(connect(data_dir / "app.db")) as connection, connection:
            connection.execute(
                "INSERT INTO documents (id, yacht_id, kind, sha256, created_at, storage_name, "
                "file_name, canonical_json, record_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (document_id, yacht_id, kind, sha256, created_at, storage_name, file_name, canonical_json, record_sha256),
            )
    except Exception:
        upload_path.unlink(missing_ok=True)
        raise


def set_document_tx_signature(data_dir: Path, document_id: str, tx_signature: str) -> None:
    """서류 기록 지문을 올린 트랜잭션 서명을 저장합니다."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute("UPDATE documents SET tx_signature = ? WHERE id = ?", (tx_signature, document_id))


def find_yacht_history(data_dir: Path, yacht_id: str) -> dict | None:
    """요트 정보와 서류 이력을 읽습니다.

    Args:
        data_dir: 데이터 폴더.
        yacht_id: 요트 ID.

    Returns:
        ``{id, name, vessel_number, owner_name, created_at, mint_address, capacity, capacity_tx_signature,
        registration_json, registration_tx_signature, boarding_token, documents: [{kind, sha256, created_at, file_name, canonical_json, record_sha256,
        tx_signature}, ...], capacity_changes: [{capacity, changed_at, tx_signature}, ...],
        passenger_counts: [{people, canonical_json, sha256, created_at, tx_signature}, ...]}`` (모두 저장한 순).
        예전 서류는 뒤의 네 값이, 예전 요트는 ``registration_*`` 이 ``None``.
        없는 요트면 ``None``.
    """
    with closing(connect(data_dir / "app.db")) as connection:
        yacht = connection.execute(
            "SELECT id, name, vessel_number, owner_name, created_at, mint_address, capacity, capacity_tx_signature, "
            "registration_json, registration_tx_signature, boarding_token FROM yachts WHERE id = ?",
            (yacht_id,),
        ).fetchone()
        if yacht is None:
            return None
        documents = connection.execute(
            "SELECT kind, sha256, created_at, file_name, canonical_json, record_sha256, tx_signature "
            "FROM documents WHERE yacht_id = ? ORDER BY created_at, rowid",
            (yacht_id,),
        ).fetchall()
        changes = connection.execute(
            "SELECT capacity, changed_at, tx_signature FROM capacity_changes WHERE yacht_id = ? ORDER BY id", (yacht_id,)
        ).fetchall()
        counts = connection.execute(
            "SELECT p.people, p.canonical_json, p.sha256, p.created_at, p.tx_signature "
            "FROM passenger_counts p JOIN departures d ON d.id = p.departure_id WHERE d.yacht_id = ? ORDER BY p.id",
            (yacht_id,),
        ).fetchall()
    return {
        **dict(yacht),
        "documents": [dict(document) for document in documents],
        "capacity_changes": [dict(change) for change in changes],
        "passenger_counts": [dict(count) for count in counts],
    }


def find_boarding(data_dir: Path, token: str) -> dict | None:
    """승객용 QR 주소의 요트와 지금 운항 중인 출항 ID(없으면 ``None``). 모르는 주소면 ``None``."""
    with closing(connect(data_dir / "app.db")) as connection:
        row = connection.execute(
            "SELECT name AS yacht_name, vessel_number, "
            f"(SELECT id FROM departures WHERE yacht_id = yachts.id AND departures.{AT_SEA}) AS departure_id "
            "FROM yachts WHERE boarding_token = ?",
            (token,),
        ).fetchone()
    return dict(row) if row else None


def find_party_people(data_dir: Path, departure_id: str, party: str) -> int:
    """이 일행이 이 출항에 남겨 둔 인원. 남기지 않았거나 취소했으면 0."""
    with closing(connect(data_dir / "app.db")) as connection:
        return _party_people(connection, departure_id, party)


def _party_people(connection: sqlite3.Connection, departure_id: str, party: str) -> int:
    return connection.execute(
        "SELECT COALESCE(SUM(people), 0) FROM passenger_counts WHERE departure_id = ? AND party = ?", (departure_id, party)
    ).fetchone()[0]


def insert_passenger_count(
    data_dir: Path, departure_id: str, party: str, people: int, canonical_json: str, sha256: str, created_at: str
) -> int | None:
    """승객이 남긴 일행 인원(취소는 음수)을 한 줄 더하고 행 번호를 돌려줍니다.

    이미 입항했거나, 이 일행이 이미 남겼거나(취소는 남긴 인원과 다르거나), 한 출항의 한도를 넘으면 ``None``.
    """
    with closing(connect(data_dir / "app.db")) as connection, connection:
        # 같은 휴대폰이 동시에 두 번 보내도 하나만 들어가게 먼저 잠급니다.
        connection.execute("BEGIN IMMEDIATE")
        if not connection.execute(f"SELECT 1 FROM departures WHERE id = ? AND {AT_SEA}", (departure_id,)).fetchone():
            return None
        if _party_people(connection, departure_id, party) != max(0, -people):
            return None
        total = connection.execute("SELECT COUNT(*) FROM passenger_counts WHERE departure_id = ?", (departure_id,)).fetchone()[0]
        if people > 0 and total >= MAX_PASSENGER_COUNTS:
            return None
        return connection.execute(
            "INSERT INTO passenger_counts (departure_id, party, people, canonical_json, sha256, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (departure_id, party, people, canonical_json, sha256, created_at),
        ).lastrowid


def set_passenger_count_signature(data_dir: Path, count_id: int, tx_signature: str) -> None:
    """승객 인원 기록을 올린 거래 번호를 저장합니다."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute("UPDATE passenger_counts SET tx_signature = ? WHERE id = ?", (tx_signature, count_id))


def find_passenger_counts(data_dir: Path, departure_id: str) -> list[dict]:
    """한 출항에 승객이 남긴 인원 기록(저장한 순). 공개 확인용입니다."""
    with closing(connect(data_dir / "app.db")) as connection:
        rows = connection.execute(
            "SELECT people, canonical_json, created_at, tx_signature FROM passenger_counts WHERE departure_id = ? ORDER BY id",
            (departure_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def _departure_row_to_dict(row: sqlite3.Row) -> dict:
    """``departures`` 행을 API 응답용 딕셔너리로 변환합니다."""
    return {
        "id": row["id"],
        "yacht_id": row["yacht_id"],
        "inspector_name": row["inspector_name"],
        "passenger_count": row["passenger_count"],
        "checks": json.loads(row["checks_json"]),
        "manifest_file_name": row["manifest_file_name"],
        "manifest_file_sha256": row["manifest_file_sha256"],
        "canonical_json": row["canonical_json"],
        "sha256": row["sha256"],
        "tx_signature": row["tx_signature"],
        "created_at": row["created_at"],
        **{name: row[name] for name in ADDED_COLUMNS["departures"]},
        "reported_people": row["reported_people"],
    }


# 한국은 서머타임이 없어 고정 +9시간. 컨테이너에 tzdata 가 없어도 동작합니다.
KST = timezone(timedelta(hours=9))


def _iso_date_kst(timestamp: str) -> str:
    """ISO 8601 시각 문자열에서 한국 시간 기준 날짜(YYYY-MM-DD)를 뽑습니다."""
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(KST).date().isoformat()
    except ValueError:
        return timestamp[:10]


def list_yachts(data_dir: Path, today: str | None = None) -> list[dict]:
    """등록된 모든 요트 목록과 오늘 출항 건수·최근 출항 기록·운항 중인 기록(``at_sea``)을 조회합니다.

    Args:
        data_dir: 데이터 폴더.
        today: 기준 날짜(YYYY-MM-DD, 한국 시간). 생략하면 지금의 한국 날짜를 씁니다.

    Returns:
        최신 등록순 요트 딕셔너리 목록.
    """
    target_date = today or datetime.now(KST).date().isoformat()
    with closing(connect(data_dir / "app.db")) as connection:
        yachts = connection.execute(
            "SELECT id, name, vessel_number, owner_name, created_at, mint_address, capacity "
            "FROM yachts ORDER BY created_at DESC, id DESC"
        ).fetchall()
        departures = connection.execute(
            f"{SELECT_DEPARTURES} ORDER BY created_at DESC, rowid DESC"
        ).fetchall()

    by_yacht: dict[str, list[dict]] = {}
    for row in departures:
        item = _departure_row_to_dict(row)
        by_yacht.setdefault(item["yacht_id"], []).append(item)

    result = []
    for yacht in yachts:
        yacht_dict = dict(yacht)
        deps = by_yacht.get(yacht_dict["id"], [])
        today_count = sum(1 for dep in deps if _iso_date_kst(dep["created_at"]) == target_date)
        yacht_dict["today_departures_count"] = today_count
        yacht_dict["latest_departure"] = deps[0] if deps else None
        yacht_dict["at_sea"] = next((d for d in deps if d["capacity"] is not None and d["arrived_at"] is None), None)
        result.append(yacht_dict)
    return result


def insert_departure(
    data_dir: Path,
    departure_id: str,
    yacht_id: str,
    inspector_name: str,
    passenger_count: int,
    checks_json: str,
    manifest_file_name: str | None,
    manifest_file_sha256: str | None,
    canonical_json: str,
    sha256: str,
    created_at: str,
    capacity: int | None = None,
    crew_count: int | None = None,
) -> bool:
    """출항 기록 1건을 저장합니다. 이 요트가 이미 운항 중이면 저장하지 않고 ``False``."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        # 동시에 저장해도 하나만 들어가게 먼저 잠급니다.
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(f"SELECT 1 FROM departures WHERE yacht_id = ? AND {AT_SEA}", (yacht_id,)).fetchone():
            return False
        connection.execute(
            "INSERT INTO departures "
            "(id, yacht_id, inspector_name, passenger_count, checks_json, "
            "manifest_file_name, manifest_file_sha256, canonical_json, sha256, created_at, capacity, crew_count) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                departure_id,
                yacht_id,
                inspector_name,
                passenger_count,
                checks_json,
                manifest_file_name,
                manifest_file_sha256,
                canonical_json,
                sha256,
                created_at,
                capacity,
                crew_count,
            ),
        )
        return True


def set_arrival(data_dir: Path, departure_id: str, arrived_at: str, arrival_json: str, arrival_sha256: str) -> bool:
    """운항 중인 출항 기록에 입항을 남깁니다. 이미 입항했거나 운항 중이 아니면 ``False``."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        cursor = connection.execute(
            "UPDATE departures SET arrived_at = ?, arrival_json = ?, arrival_sha256 = ? "
            f"WHERE id = ? AND {AT_SEA}",
            (arrived_at, arrival_json, arrival_sha256, departure_id),
        )
        return cursor.rowcount == 1


def set_departure_signatures(data_dir: Path, departure_id: str, departure: str | None, arrival: str | None) -> None:
    """체인에 올린 출항·입항 트랜잭션 서명을 저장합니다. 이미 있는 서명은 덮어쓰지 않습니다."""
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute(
            "UPDATE departures SET tx_signature = COALESCE(tx_signature, ?), "
            "arrival_tx_signature = COALESCE(arrival_tx_signature, ?) WHERE id = ?",
            (departure, arrival, departure_id),
        )


def find_yacht_departures(data_dir: Path, yacht_id: str) -> list[dict] | None:
    """특정 요트의 출항 체크리스트 이력을 최신순으로 읽습니다. 없는 요트면 ``None``."""
    with closing(connect(data_dir / "app.db")) as connection:
        exists = connection.execute("SELECT 1 FROM yachts WHERE id = ?", (yacht_id,)).fetchone()
        if exists is None:
            return None
        rows = connection.execute(
            f"{SELECT_DEPARTURES} WHERE yacht_id = ? ORDER BY created_at DESC, rowid DESC",
            (yacht_id,),
        ).fetchall()
    return [_departure_row_to_dict(row) for row in rows]


def find_departures_by_vessel(data_dir: Path, vessel_number: str, limit: int = 20) -> list[dict]:
    """선박번호(대소문자 무시)로 최근 출항 기록을 최신순으로 읽습니다. 공개 조회용이라 원본·점검자는 빼고 돌려줍니다."""
    with closing(connect(data_dir / "app.db")) as connection:
        rows = connection.execute(
            "SELECT d.id, d.created_at, d.passenger_count, d.tx_signature, y.name AS yacht_name, y.vessel_number "
            "FROM departures d JOIN yachts y ON y.id = d.yacht_id "
            "WHERE y.vessel_number = ? COLLATE NOCASE ORDER BY d.created_at DESC, d.rowid DESC LIMIT ?",
            (vessel_number, limit),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "yacht_name": row["yacht_name"],
            "vessel_number": row["vessel_number"],
            "created_at": row["created_at"],
            "passenger_count": row["passenger_count"],
            "on_chain": bool(row["tx_signature"]),
        }
        for row in rows
    ]


def find_departure(data_dir: Path, departure_id: str) -> dict | None:
    """출항 기록 1건을 읽습니다. 없으면 ``None``."""
    with closing(connect(data_dir / "app.db")) as connection:
        row = connection.execute(f"{SELECT_DEPARTURES} WHERE id = ?", (departure_id,)).fetchone()
    return _departure_row_to_dict(row) if row else None


def _with_values(original: str, values: dict) -> str:
    """원본 JSON 에서 ``values`` 만 바꾼 문자열. 나머지는 글자 하나까지 그대로입니다."""
    record = json.loads(original)
    if all(record.get(key) == value for key, value in values.items()):
        return original
    return json.dumps({**record, **values}, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _demo_yacht(connection: sqlite3.Connection, yacht_id: str) -> dict | None:
    """시연으로 바꿀 수 있는 요트의 지금 값. ``change_id`` 는 지금 정원을 남긴 이력 행입니다. 체인에 등록이 없으면 ``None``."""
    row = connection.execute(
        "SELECT y.name, y.owner_name, y.registration_json, c.capacity, c.id AS change_id, "
        "c.id = (SELECT MIN(id) FROM capacity_changes WHERE yacht_id = y.id) AS at_registration "
        "FROM yachts y JOIN capacity_changes c ON c.id = (SELECT MAX(id) FROM capacity_changes WHERE yacht_id = y.id) "
        "WHERE y.id = ? AND y.registration_tx_signature IS NOT NULL",
        (yacht_id,),
    ).fetchone()
    return dict(row) if row else None


def _write_demo_yacht(connection: sqlite3.Connection, yacht_id: str, values: dict) -> None:
    connection.execute(
        "UPDATE yachts SET name = :name, owner_name = :owner_name, registration_json = :registration_json, "
        # 그 뒤에 관리자가 정원을 새로 저장했으면 지금 정원은 그대로 둡니다.
        "capacity = CASE WHEN (SELECT MAX(id) FROM capacity_changes WHERE yacht_id = :id) = :change_id THEN :capacity ELSE capacity END "
        "WHERE id = :id",
        {**values, "id": yacht_id},
    )
    connection.execute("UPDATE capacity_changes SET capacity = :capacity WHERE id = :change_id", values)


def demo_tamper(data_dir: Path, record_id: str, changes: dict | None) -> str | None:
    """위변조 시연: DB 를 직접 만진 것처럼, 체인은 그대로 두고 DB 의 기록만 바꾸거나 지웁니다.

    Args:
        record_id: 출항 ID 또는 요트 ID.
        changes: 출항은 ``{passenger_count}``, 요트는 ``{name, owner_name, capacity}`` 중 바꿀 값.
            ``None`` 이면 출항 기록을 입항, 승객 인원과 함께 지웁니다.

    Returns:
        성공하면 ``None``, 못 하면 화면에 보여 줄 이유. 처음 바꾸기 전의 값은 ``demo_backups`` 에 남습니다.
    """
    with closing(connect(data_dir / "app.db")) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        saved = connection.execute("SELECT rows_json FROM demo_backups WHERE record_id = ? AND NOT deleted", (record_id,)).fetchone()
        departure = connection.execute(
            "SELECT * FROM departures WHERE id = ? AND tx_signature IS NOT NULL", (record_id,)
        ).fetchone()
        yacht = None if departure else _demo_yacht(connection, record_id)
        if departure:
            now = {key: departure[key] for key in ("passenger_count", "canonical_json")}
            backup = json.loads(saved["rows_json"]) if saved else now
            if changes is None:
                counts = connection.execute("SELECT * FROM passenger_counts WHERE departure_id = ? ORDER BY id", (record_id,))
                backup = {"departure": {**dict(departure), **backup}, "counts": [dict(count) for count in counts]}
                connection.execute("DELETE FROM departures WHERE id = ?", (record_id,))
            else:
                people = changes.get("passenger_count", now["passenger_count"])
                if people < (departure["crew_count"] or 0):
                    return f"선원 {departure['crew_count']}명보다 적게는 바꿀 수 없어요."
                after = {
                    "passenger_count": people,
                    "canonical_json": _with_values(backup["canonical_json"], {"passenger_count": people}),
                }
                # sha256 은 두어요. 시연 중에 남긴 입항과 승객 인원이 진짜 출항 기록에 이어져야 합니다.
                connection.execute(
                    "UPDATE departures SET passenger_count = ?, canonical_json = ? WHERE id = ?", (*after.values(), record_id)
                )
        elif yacht and changes is not None:
            now = yacht
            backup = {**now, **(json.loads(saved["rows_json"]) if saved else {})}
            if backup["change_id"] != now["change_id"]:
                return "시연 중에 정원을 새로 저장한 요트예요. 먼저 되돌려 주세요."
            after = {**now, **{key: changes[key] for key in ("name", "owner_name", "capacity") if key in changes}}
            # 등록한 뒤 정원을 바꿨다면 지금 정원은 등록 원본이 아니라 정원 이력에 있습니다.
            original = ("name", "owner_name", "capacity") if now["at_registration"] else ("name", "owner_name")
            after["registration_json"] = _with_values(backup["registration_json"], {key: after[key] for key in original})
            _write_demo_yacht(connection, record_id, after)
        else:
            return "Solana에 남긴 출항과 요트 등록만 바꿀 수 있어요."
        if changes is not None and after == now:
            return "바뀐 값이 없어요. 다른 값을 넣어 주세요."
        connection.execute("DELETE FROM demo_backups WHERE record_id = ?", (record_id,))
        if changes is None or after != backup:  # 손으로 원래 값을 다시 넣었으면 되돌린 것과 같습니다.
            connection.execute(
                "INSERT INTO demo_backups (record_id, yacht_id, deleted, rows_json) VALUES (?, ?, ?, ?)",
                (record_id, departure["yacht_id"] if departure else record_id, changes is None, json.dumps(backup)),
            )
    return None


def demo_restore(data_dir: Path, record_id: str) -> str | None:
    """시연으로 바꾸거나 지운 기록을 원래대로 돌립니다. 성공하면 ``None``, 못 하면 이유."""
    def insert(connection: sqlite3.Connection, table: str, row: dict) -> None:
        connection.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))

    try:
        with closing(connect(data_dir / "app.db")) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            saved = connection.execute("SELECT * FROM demo_backups WHERE record_id = ?", (record_id,)).fetchone()
            if saved is None:
                return "되돌릴 기록이 없어요."
            backup = json.loads(saved["rows_json"])
            if saved["deleted"]:
                insert(connection, "departures", backup["departure"])
                for count in backup["counts"]:
                    del count["id"]  # 지운 사이 다른 기록이 같은 번호를 썼을 수 있어 새로 받습니다.
                    insert(connection, "passenger_counts", count)
            elif "registration_json" in backup:
                _write_demo_yacht(connection, record_id, {**_demo_yacht(connection, record_id), **backup})
            else:
                connection.execute(
                    "UPDATE departures SET passenger_count = ?, canonical_json = ? WHERE id = ?",
                    (backup["passenger_count"], backup["canonical_json"], record_id),
                )
            connection.execute("DELETE FROM demo_backups WHERE record_id = ?", (record_id,))
    except sqlite3.IntegrityError:
        return "이 요트가 다시 출항해 운항 중이에요. 입항을 기록한 뒤 되돌려 주세요."
    return None


def find_demo_backups(data_dir: Path, yacht_id: str) -> list[dict]:
    """이 요트에서 시연으로 바꿔 둔 기록 ``[{record_id, deleted, created_at}, ...]``. ``created_at`` 은 지운 출항의 시각입니다."""
    with closing(connect(data_dir / "app.db")) as connection:
        rows = connection.execute(
            "SELECT record_id, deleted, json_extract(rows_json, '$.departure.created_at') AS created_at "
            "FROM demo_backups WHERE yacht_id = ? ORDER BY rowid",
            (yacht_id,),
        ).fetchall()
    return [{**dict(row), "deleted": bool(row["deleted"])} for row in rows]
