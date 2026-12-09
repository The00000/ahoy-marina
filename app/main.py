"""Ahoy Marina 웹 서버 (FastAPI).

이 파일이 하는 일 (전체 흐름은 docs/FLOW.md 참고):
  1. POST /yachts                 요트 등록 → DB 저장 → chain.create_yacht_token() 으로 토큰 발행 + 정원·등록 지문 기록
  2. POST /yachts/{id}/documents  서류 업로드 → 파일 지문·기록 지문 계산 → 파일·DB 저장 → chain.record_hash() 로 온체인 기록
  3. GET  /yachts/{id}            요트 정보 + 서류 목록(해시, 시각) 조회
  4. GET  /                       대여업체 현장 앱(app/index.html) — 출항 전 점검 모바일 화면 3개
  5. GET  /admin                  마리나 관리자 사이트(app/admin.html) — 요트 목록 → 요트별 토큰·서류·출항 기록 (관리자 계정만)
  6. GET  /check                  공개 조회 페이지 — 로그인 없이 선박번호·확인 링크로 출항 기록 찾기
  7. GET  /verify/{id}             공개 확인 페이지 — 로그인 없이, 보는 사람의 브라우저가 해시 재계산·체인 대조

  8. POST /yachts/{id}/departures, /departures/{id}/arrival, /departures/{id}/chain  출항·입항 기록, 체인 다시 보내기
  9. GET  /board/{token}           승객 페이지 — 요트에 붙인 QR 로 로그인 없이, 일행이 몇 명 탔는지 업체와 따로 남김
  10. /demo/records/{id}           위변조 시연 — AHOY_DEMO=1 일 때만. 관리자가 DB 값만 바꾸거나 지웠다가 되돌림

블록체인 코드는 전부 chain/ 폴더에 있고, 이 파일은 chain 의 함수 네 개
(create_yacht_token, record_capacity, record_hash, service_wallet_address)만 부릅니다. 그래서 나중에 chain/ 내부를
Rust 등으로 바꿔도 이 파일은 고칠 필요가 없습니다.

app/ 의 역할 분담:
  - main.py     HTTP: 입력 검사, 상태 코드, 처리 순서
  - storage.py  SQLite DB 와 업로드 파일
  - auth.py     HTTP Basic 인증
"""

import hashlib
import io
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import segno

from app import auth, storage
# app/ 이 아는 chain 함수는 이 네 개뿐 (chain/__init__.py)
from chain import create_yacht_token, record_capacity, record_hash, service_wallet_address

# 로그인 없이 볼 수 있는 경로(GET 만): 공개 조회·확인 페이지, 그 페이지가 읽는 원본과 목록, QR, 정적 파일.
# 쓰기와 업체·관리자 화면은 계속 Basic Auth 로 잠급니다.
PUBLIC_PATH = re.compile(
    r"^/(assets/.+|check|(verify|board)/[0-9a-f]{32}(/qr\.svg)?|public/departures(/[0-9a-f]{32})?|public/boarding/[0-9a-f]{32})$"
)
# 로그인 없이 쓸 수 있는 유일한 기능: 승객이 일행 인원을 남기고(POST) 취소하기(DELETE). 요트에 붙인 QR 의 주소를 알아야 합니다.
PUBLIC_WRITE_PATH = re.compile(r"^/public/boarding/[0-9a-f]{32}$")
# 같은 휴대폰이 한 출항에 두 번 남기지 않게 브라우저에 주는 임의 값. 하루 동안 안 쓰면 사라집니다.
BROWSER_COOKIE = "ahoy_browser"
BROWSER_COOKIE_SECONDS = 24 * 60 * 60
# 관리자 계정만 하는 일: 관리자 화면, 요트 등록, 정원 수정, 서류 업로드. 대여업체 계정은 현장 앱(출항·입항)만 씁니다.
ADMIN_WRITE_PATH = re.compile(r"^/yachts(/[^/]+/documents)?$")
# 출항 전 점검 4항목. 화면(checklist.js)과 같은 이름이고, 서버도 네 개가 모두 있는지 검사합니다.
CHECK_ITEMS = {"manifest_checked", "id_verified", "lifejacket_worn", "safety_weather_briefed"}


def admin_only(method: str, path: str) -> bool:
    """관리자 계정만 허용하는 요청인지 돌려줍니다."""
    return path == "/admin" or path.startswith("/demo/") or method == "PATCH" or (method == "POST" and bool(ADMIN_WRITE_PATH.match(path)))


# 업로드 파일 최대 크기: 10 MiB
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# 데이터 폴더(DB + 업로드 파일). 서버에서는 /home/to/ahoy-data 가 컨테이너의 /data 로 연결됨
DEFAULT_DATA_DIR = Path(os.environ.get("AHOY_DATA_DIR", "/data"))
# 로그인 아이디:비밀번호 파일. /secrets 는 읽기 전용으로 연결된 비밀값 폴더
DEFAULT_AUTH_FILE = Path(os.environ.get("AHOY_BASIC_AUTH_FILE", "/secrets/basic-auth.txt"))
# 대여업체(현장) 계정 파일. 없으면 업체 계정 없이 관리자 계정만 동작합니다.
DEFAULT_OPERATOR_AUTH_FILE = Path(os.environ.get("AHOY_OPERATOR_AUTH_FILE", "/secrets/operator-auth.txt"))


class YachtCreate(BaseModel):
    """요트 등록(``POST /yachts``) 요청 본문(JSON)의 스키마입니다.

    FastAPI 가 이 규칙으로 입력을 자동 검사하고, 어긋나면 422 를 돌려줍니다.

    예: ``{"name": "Sea Star", "vessel_number": "BC-204", "owner_name": "홍길동", "capacity": 10}``

    Attributes:
        name: 요트 이름 (앞뒤 공백 포함 1~200자).
        vessel_number: 선박번호 (앞뒤 공백 포함 1~100자).
        owner_name: 소유주 이름 (앞뒤 공백 포함 1~200자).
        capacity: 선원을 포함한 최대 승선 인원.
    """

    name: str = Field(min_length=1, max_length=200)
    vessel_number: str = Field(min_length=1, max_length=100)
    owner_name: str = Field(min_length=1, max_length=200)
    capacity: int = Field(ge=1, le=200)

    @field_validator("name", "vessel_number", "owner_name")
    @classmethod
    def strip_text(cls, value: str) -> str:
        """앞뒤 공백을 지우고, 공백만 있는 값은 거절합니다.

        길이 제한(min_length/max_length) 검사를 통과한 값에 대해 실행됩니다.

        Args:
            value: 길이 검사를 통과한 원본 문자열.

        Returns:
            앞뒤 공백을 제거한 문자열.

        Raises:
            ValueError: 공백을 지우니 빈 문자열인 경우 (API 응답은 422).
        """
        value = value.strip()
        if not value:
            raise ValueError("값을 입력해 주세요.")
        return value


class YachtUpdate(BaseModel):
    """요트 정원 수정(``PATCH /yachts/{yacht_id}``) 요청 스키마."""

    capacity: int = Field(ge=1, le=200)


class DepartureCreate(BaseModel):
    """출항 전 체크리스트(``POST /yachts/{yacht_id}/departures``) 요청 스키마.

    ``passenger_count`` 는 선원을 포함한 승선 인원이고, ``crew_count`` 는 그 가운데 선원 수입니다.
    개인정보(점검자·승객 이름)는 받지 않습니다. 모르는 필드는 무시됩니다.
    """

    passenger_count: int = Field(ge=1, le=200)
    crew_count: int = Field(ge=0, le=200)
    checks: dict[str, bool] = Field(min_length=1)


class DemoChange(BaseModel):
    """위변조 시연(``PUT /demo/records/{id}``)에서 DB 에 몰래 넣을 값. 출항은 인원, 요트는 나머지 셋."""

    passenger_count: int = Field(default=1, ge=1, le=200)
    name: str = Field(default="", min_length=1, max_length=200)
    owner_name: str = Field(default="", min_length=1, max_length=200)
    capacity: int = Field(default=1, ge=1, le=200)


class PassengerCount(BaseModel):
    """승객이 남기는 일행 인원(``POST /public/boarding/{token}``) 요청 스키마. 이름이나 연락처는 받지 않습니다."""

    people: int = Field(ge=1, le=50)


def login_required() -> HTMLResponse:
    """401 + 브라우저 로그인 창. 본문은 로그인 창을 닫았을 때 보이는 화면입니다."""
    return HTMLResponse(
        Path(__file__).with_name("login.html").read_text(encoding="utf-8"),
        status_code=401, headers={"WWW-Authenticate": 'Basic realm="Ahoy Marina"'},
    )


def fingerprint(record: dict) -> tuple[str, str]:
    """기록을 항상 같은 문자열로 만들고 그 SHA-256 을 계산합니다.

    Returns:
        ``(원본 JSON 문자열, SHA-256 16진수 64자)``. 대조할 때 쓰도록 문자열도 그대로 저장합니다.
    """
    canonical = json.dumps(record, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def now_utc() -> str:
    """현재 시각을 UTC ISO 8601 문자열로 돌려줍니다.

    Returns:
        초 단위까지의 문자열. 예: ``2026-12-05T03:30:00+00:00``
    """
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_app(
    data_dir: Path = DEFAULT_DATA_DIR,
    auth_file: Path = DEFAULT_AUTH_FILE,
    operator_auth_file: Path = DEFAULT_OPERATOR_AUTH_FILE,
    demo: bool = os.environ.get("AHOY_DEMO") == "1",
) -> FastAPI:
    """FastAPI 앱을 만들어 돌려줍니다 (앱 팩토리).

    인증 미들웨어와 모든 API 함수는 이 안에서 정의됩니다. 경로를 인자로 받으므로
    테스트에서는 임시 폴더를 넣어 서로 격리된 앱을 만들 수 있습니다.

    Args:
        data_dir: DB 와 업로드 파일을 둘 폴더.
        auth_file: 관리자 로그인 정보 파일. 서버가 시작할 때(lifespan) 읽습니다.
        operator_auth_file: 대여업체 로그인 정보 파일. 없으면 업체 계정 없음.
        demo: 위변조 시연을 켤지. 끄면 ``/demo`` 주소 자체가 없습니다.

    Returns:
        uvicorn 이 실행할 앱 객체.
    """
    data_dir = Path(data_dir)
    auth_file = Path(auth_file)
    operator_auth_file = Path(operator_auth_file)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """서버가 켜질 때 1번, 로그인 정보를 읽고 폴더/DB 를 준비합니다.

        ``yield`` 앞은 서버 시작 시점, 뒤는 종료 시점입니다 (지금은 정리할 것이 없습니다).

        Args:
            _app: FastAPI 가 넘겨주는 앱 객체 (바깥의 ``app`` 을 쓰므로 사용하지 않음).
        """
        app.state.basic_auth = auth.load_basic_auth(auth_file)
        app.state.operator_auth = auth.load_basic_auth(operator_auth_file) if operator_auth_file.is_file() else None
        storage.initialize_storage(data_dir)
        yield

    app = FastAPI(title="Ahoy Marina", lifespan=lifespan)
    app.state.data_dir = data_dir
    static_dir = Path(__file__).with_name("static")
    if static_dir.is_dir():
        # 주소가 /static 이 아닌 이유: 캐시 지시 없이 배포했던 예전 /static 파일이 브라우저에 남아 있어요.
        app.mount("/assets", StaticFiles(directory=static_dir), name="assets")

    @app.middleware("http")
    async def require_basic_auth(request: Request, call_next):
        """모든 요청 앞에서 HTTP Basic 로그인을 검사하는 문지기(미들웨어)입니다.

        검사 자체는 ``auth.is_authorized`` 가 하고, 여기서는 HTTP 응답만 정합니다.

        Args:
            request: 들어온 HTTP 요청.
            call_next: 인증을 통과한 요청을 다음 처리 단계로 넘기는 함수.

        Returns:
            인증 성공이면 원래 API 의 응답. 실패면 401 + ``WWW-Authenticate`` 헤더
            (브라우저가 로그인 창을 띄웁니다).
        """
        public = {"GET": PUBLIC_PATH, "POST": PUBLIC_WRITE_PATH, "DELETE": PUBLIC_WRITE_PATH}.get(request.method)
        if public and public.match(request.url.path):
            return await call_next(request)
        authorization = request.headers.get("authorization", "")
        operator = getattr(app.state, "operator_auth", None)
        if auth.is_authorized(authorization, *getattr(app.state, "basic_auth", (None, None))):
            request.state.role = "admin"
        elif operator and auth.is_authorized(authorization, *operator):
            if request.url.path == "/admin":
                # 푸터에서 관리자로 넘어온 경우: 403 으로 막지 않고 관리자 로그인 창을 띄워 계정을 바꾸게 해요.
                return login_required()
            if admin_only(request.method, request.url.path):
                return HTMLResponse("관리자만 쓸 수 있어요.", status_code=403)
            request.state.role = "operator"
        else:
            return login_required()
        return await call_next(request)

    @app.middleware("http")
    async def revalidate_cache(request: Request, call_next):
        """배포 뒤 새 HTML 과 예전 JS·CSS 가 섞이지 않게, 쓰기 전에 항상 최신인지 묻게 합니다 (그대로면 304)."""
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/", response_class=HTMLResponse)
    def homepage() -> str:
        """``GET /`` : 웹 화면(``app/index.html``)을 그대로 돌려줍니다.

        Returns:
            HTML 문서 문자열. 요청마다 파일을 새로 읽습니다.
        """
        return Path(__file__).with_name("index.html").read_text(encoding="utf-8")

    @app.get("/admin", response_class=HTMLResponse)
    def admin_page() -> str:
        """``GET /admin`` : 마리나 관리자 사이트(``app/admin.html``)를 돌려줍니다."""
        return Path(__file__).with_name("admin.html").read_text(encoding="utf-8")

    @app.get("/verify/{departure_id}", response_class=HTMLResponse)
    def verify_page(departure_id: str) -> str:
        """``GET /verify/{id}`` : 공개 확인 페이지. 로그인 없이 열리고, 검증은 브라우저가 합니다."""
        return Path(__file__).with_name("verify.html").read_text(encoding="utf-8")

    def qr_code(request: Request, path: str) -> Response:
        """우리 사이트의 ``path`` 주소를 담은 QR 코드(SVG)."""
        # Funnel 같은 HTTPS 프록시 뒤에서는 요청 주소가 http:// 로 보여서, 외부 주소를 설정으로 받습니다.
        public_url = os.environ.get("AHOY_PUBLIC_URL", "").rstrip("/")
        url = f"{public_url or str(request.base_url).rstrip('/')}{path}"
        buffer = io.BytesIO()
        segno.make(url, error="m").save(buffer, kind="svg", scale=6, border=2, dark="#0d1b2a", xmldecl=False)
        return Response(buffer.getvalue(), media_type="image/svg+xml")

    @app.get("/verify/{departure_id}/qr.svg")
    def verify_qr(departure_id: str, request: Request) -> Response:
        """``GET /verify/{id}/qr.svg`` : 공개 확인 페이지 QR."""
        return qr_code(request, f"/verify/{departure_id}")

    @app.get("/board/{token}/qr.svg")
    def board_qr(token: str, request: Request) -> Response:
        """``GET /board/{token}/qr.svg`` : 요트에 붙이는 승객용 QR. 요트마다 하나이고 바뀌지 않습니다."""
        return qr_code(request, f"/board/{token}")

    @app.get("/board/{token}", response_class=HTMLResponse)
    def board_page(token: str) -> str:
        """``GET /board/{token}`` : 승객이 자기 휴대폰으로 여는 인원 남기기 페이지(``app/board.html``)."""
        return Path(__file__).with_name("board.html").read_text(encoding="utf-8")

    def party_of(request: Request, departure_id: str) -> str | None:
        """이 브라우저가 이 출항에서 쓰는 일행 번호. 쿠키 값은 저장하지 않고, 출항마다 달라 서로 이어지지 않습니다."""
        browser = request.cookies.get(BROWSER_COOKIE, "")
        if not re.fullmatch(r"[0-9a-f]{32}", browser):
            return None
        return hashlib.sha256(f"{browser}:{departure_id}".encode()).hexdigest()[:32]

    @app.get("/public/boarding/{token}")
    def public_boarding(token: str, request: Request, response: Response) -> dict:
        """``GET /public/boarding/{token}`` : 승객 페이지가 보여 줄 요트와 지금 운항.

        Returns:
            ``{yacht_name, vessel_number, departure}``. 운항 중이 아니면 ``departure`` 는 ``None``, 운항 중이면
            ``{id, created_at, passenger_count, crew_count, capacity, reported_people, my_people}``.
        """
        yacht = storage.find_boarding(data_dir, token)
        if yacht is None:
            raise HTTPException(status_code=404, detail="없는 주소예요. 요트에 붙은 QR을 다시 찍어 주세요.")
        browser = request.cookies.get(BROWSER_COOKIE, "")
        if not re.fullmatch(r"[0-9a-f]{32}", browser):
            browser = uuid.uuid4().hex
        response.set_cookie(
            BROWSER_COOKIE, browser, max_age=BROWSER_COOKIE_SECONDS, path="/public/boarding", httponly=True, samesite="lax"
        )
        departure = None
        departure_id = yacht.pop("departure_id")
        if departure_id:
            record = storage.find_departure(data_dir, departure_id)
            party = party_of(request, departure_id)
            departure = {
                **{key: record[key] for key in ("id", "created_at", "passenger_count", "crew_count", "capacity", "reported_people")},
                "my_people": storage.find_party_people(data_dir, departure_id, party) if party else 0,
            }
        return {**yacht, "departure": departure}

    def save_passenger_count(token: str, request: Request, response: Response, people: int | None) -> dict:
        """일행 인원을 남기거나(``people``) 남긴 인원을 취소(``None``)하고 체인에 올립니다. 업체는 이 기록을 고칠 수 없습니다."""
        departure = public_boarding(token, request, response)["departure"]
        if departure is None:
            raise HTTPException(status_code=409, detail="지금은 운항 중이 아니라 남길 수 없어요.")
        party = party_of(request, departure["id"])
        if party is None:
            raise HTTPException(status_code=400, detail="쿠키가 꺼져 있어 남길 수 없어요. 쿠키를 켜고 다시 열어 주세요.")
        mine = departure["my_people"]
        if people and mine:
            raise HTTPException(status_code=409, detail=f"이미 {mine}명으로 남겼어요.")
        if not people and not mine:
            raise HTTPException(status_code=409, detail="취소할 인원이 없어요.")
        created_at = now_utc()
        record = storage.find_departure(data_dir, departure["id"])
        canonical_json, digest = fingerprint({
            "schema": "ahoy:passengers:v1",
            "yacht_id": record["yacht_id"],
            "departure_id": record["id"],
            "departure_sha256": record["sha256"],
            "party": party,
            "people": people or -mine,
            "created_at": created_at,
        })
        count_id = storage.insert_passenger_count(
            data_dir, record["id"], party, people or -mine, canonical_json, digest, created_at
        )
        if count_id is None:
            raise HTTPException(status_code=409, detail="이미 남겼거나 더 받을 수 없는 운항이에요. 새로고침해 주세요.")
        signature = record_hash(record["yacht_id"], digest)
        if signature:
            storage.set_passenger_count_signature(data_dir, count_id, signature)
        return public_boarding(token, request, response)

    @app.post("/public/boarding/{token}", status_code=201)
    def add_passengers(token: str, payload: PassengerCount, request: Request, response: Response) -> dict:
        """``POST /public/boarding/{token}`` : 우리 일행이 몇 명 탔는지 남깁니다. 브라우저마다 출항 한 번에 한 번."""
        return save_passenger_count(token, request, response, payload.people)

    @app.delete("/public/boarding/{token}")
    def cancel_passengers(token: str, request: Request, response: Response) -> dict:
        """``DELETE /public/boarding/{token}`` : 이 브라우저가 남긴 인원을 취소합니다. 취소한 사실도 기록에 남습니다."""
        return save_passenger_count(token, request, response, None)

    @app.get("/check", response_class=HTMLResponse)
    def check_page() -> str:
        """``GET /check`` : 공개 조회 페이지(``app/check.html``). 선박번호나 확인 링크를 입력해 찾습니다."""
        return Path(__file__).with_name("check.html").read_text(encoding="utf-8")

    @app.get("/public/departures")
    def public_departures(vessel_number: str = "") -> list[dict]:
        """``GET /public/departures?vessel_number=`` : 선박번호로 최근 출항 기록 목록(공개, 개인정보 없음)."""
        vessel_number = vessel_number.strip()
        if not vessel_number:
            raise HTTPException(status_code=422, detail="선박번호를 입력해 주세요.")
        return storage.find_departures_by_vessel(data_dir, vessel_number)

    @app.get("/public/departures/{departure_id}")
    def public_departure(departure_id: str) -> dict:
        """``GET /public/departures/{id}`` : 공개 확인용 원본.

        판정에 필요한 원본 JSON 과 체인 서명만 줍니다. 해시 계산과 체인 조회는 보는
        사람의 브라우저가 직접 하므로, 이 서버를 믿지 않아도 됩니다.
        """
        departure = storage.find_departure(data_dir, departure_id)
        if departure is None:
            raise HTTPException(status_code=404, detail="출항 기록을 찾을 수 없습니다.")
        yacht = storage.find_yacht_history(data_dir, departure["yacht_id"])
        return {
            "id": departure["id"],
            "yacht_name": yacht["name"],
            "vessel_number": yacht["vessel_number"],
            "canonical_json": departure["canonical_json"],
            "tx_signature": departure["tx_signature"],
            "arrival_json": departure["arrival_json"],
            "arrival_tx_signature": departure["arrival_tx_signature"],
            "passenger_counts": storage.find_passenger_counts(data_dir, departure_id),
            "service_wallet": service_wallet_address(),
        }

    @app.get("/me")
    def me(request: Request) -> dict:
        """``GET /me`` : 로그인한 계정과 역할(``admin`` 관리자 / ``operator`` 대여업체), 위변조 시연을 쓸 수 있는지를 돌려줍니다."""
        role = request.state.role
        account = app.state.basic_auth if role == "admin" else app.state.operator_auth
        return {"username": account[0], "role": role, "demo": demo and role == "admin"}

    @app.get("/yachts")
    def list_yachts_endpoint() -> list[dict]:
        """``GET /yachts`` : 등록된 요트 목록과 오늘 출항 건수를 돌려줍니다."""
        return storage.list_yachts(data_dir)

    @app.post("/yachts", status_code=201)
    def register_yacht(payload: YachtCreate) -> dict:
        """``POST /yachts`` : 요트를 등록하고 요트 토큰을 발행합니다.

        순서:
            ① 요트 ID(랜덤 32자) 만들기
            ② 이름·선박번호·선주·정원·시각으로 등록 원본을 만들고 지문 계산, ``yachts`` 테이블에 저장
            ③ ``chain.create_yacht_token`` 으로 Solana devnet 에 토큰 1개 발행. 같은 거래에 정원과 등록 지문을 남김
            ④ 발행에 성공하면 받은 mint 주소와 거래 번호를 DB 에 저장

        토큰 발행이 실패해도 요트 등록 자체는 성공(201)으로 처리합니다.
        그때 정원은 관리자가 정원을 다시 저장하면 따로 올라갑니다.

        Args:
            payload: 요트 이름, 선박번호, 소유주 이름, 정원.

        Returns:
            요트 정보 ``{id, name, vessel_number, owner_name, created_at, mint_address, capacity,
            capacity_tx_signature, registration_json, registration_tx_signature}``.
            ``mint_address`` 는 지갑이 없거나 발행에 실패하면 ``None`` 입니다.

        Raises:
            HTTPException: 같은 선박번호가 이미 있는 경우(409).
        """
        # ① 요트 고유 ID
        yacht_id = uuid.uuid4().hex
        created_at = now_utc()
        # ② 등록 원본과 지문, DB 저장
        registration_json, digest = fingerprint({
            "schema": "ahoy:yacht:v1",
            "yacht_id": yacht_id,
            "name": payload.name,
            "vessel_number": payload.vessel_number,
            "owner_name": payload.owner_name,
            "capacity": payload.capacity,
            "created_at": created_at,
        })
        if not storage.insert_yacht(
            data_dir, yacht_id, payload.name, payload.vessel_number, payload.owner_name, created_at, payload.capacity,
            registration_json,
        ):
            raise HTTPException(status_code=409, detail=f"선박번호 {payload.vessel_number}는 이미 등록돼 있어요.")

        # ③ 블록체인: 요트 토큰 발행 (chain/__init__.py → chain/solana_token.py)
        mint_address, signature = create_yacht_token(yacht_id, payload.capacity, digest) or (None, None)
        # ④ 발행 성공 시 토큰 주소와 거래 번호 저장. 정원도 이 거래에 들어 있습니다.
        if mint_address:
            storage.set_mint_address(data_dir, yacht_id, mint_address, signature)
            storage.set_capacity_tx_signature(data_dir, yacht_id, payload.capacity, signature)
        return {
            "id": yacht_id,
            "name": payload.name,
            "vessel_number": payload.vessel_number,
            "owner_name": payload.owner_name,
            "created_at": created_at,
            "mint_address": mint_address,
            "capacity": payload.capacity,
            "capacity_tx_signature": signature,
            "registration_json": registration_json,
            "registration_tx_signature": signature,
        }

    def send_capacity(yacht_id: str, capacity: int) -> str | None:
        """바꾼 정원을 체인에 올리고, 지금 정원의 거래 번호를 돌려줍니다. 못 올렸으면 ``None``."""
        signature = record_capacity(yacht_id, capacity)
        if signature:
            storage.set_capacity_tx_signature(data_dir, yacht_id, capacity, signature)
        return storage.find_yacht_history(data_dir, yacht_id)["capacity_tx_signature"]

    @app.patch("/yachts/{yacht_id}")
    def update_yacht(yacht_id: str, payload: YachtUpdate) -> dict:
        """``PATCH /yachts/{yacht_id}`` : 정원을 바꾸고 체인에 올립니다. 이미 남긴 출항 기록에는 당시 정원이 그대로 남습니다.

        체인이 실패해도 정원은 저장합니다. 같은 정원을 다시 저장하면 다시 올립니다.
        """
        if not storage.set_capacity(data_dir, yacht_id, payload.capacity, now_utc()):
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")
        return {
            "id": yacht_id,
            "capacity": payload.capacity,
            "capacity_tx_signature": send_capacity(yacht_id, payload.capacity),
        }

    @app.post("/yachts/{yacht_id}/documents", status_code=201)
    def upload_document(
        yacht_id: str,
        kind: str = Form(...),
        file: UploadFile = File(...),
    ) -> dict:
        """``POST /yachts/{yacht_id}/documents`` : 서류를 업로드하고 기록 지문을 온체인에 남깁니다.

        순서:
            ① 서류 종류·요트 존재 확인
            ② 파일 읽기 (10 MiB 초과면 거절)
            ③ 파일 지문과 기록 지문 계산
            ④ 파일을 ``uploads/`` 에 저장하고 ``documents`` 행 추가
            ⑤ ``chain.record_hash(yacht_id, 기록 지문)`` 으로 Solana devnet Memo 기록

        지문이 두 개인 이유: 파일 지문은 같은 파일이면 항상 같아 원본 확인에 쓰고, 기록 지문은
        서류 ID·종류·시각까지 묶어서 같은 파일을 다시 올려도 달라지고 DB 에서 고치면 드러납니다.

        해시란? 파일 내용을 64자 지문으로 바꾼 값입니다. 파일이 1바이트만 바뀌어도
        해시가 완전히 달라지므로, 나중에 같은 파일의 해시를 다시 계산해 온체인 기록과
        비교하면 위변조 여부를 알 수 있습니다. 파일 자체는 체인에 올리지 않고
        (개인정보·비용 문제) 해시만 올립니다.

        Args:
            yacht_id: 서류를 붙일 요트 ID.
            kind: 서류 종류. ``등록증``, ``정비``, ``보험`` 중 하나.
            file: 업로드한 파일 (최대 10 MiB).

        Returns:
            저장한 서류 정보 ``{id, kind, sha256, created_at, record_sha256, tx_signature, same_as}``.
            ``same_as`` 는 이 요트에 전에 올린, 내용이 같은 서류 ``{file_name, created_at}`` 또는 ``None``.
            체인 기록에 실패해도 업로드는 성공(201)입니다.

        Raises:
            HTTPException: 지원하지 않는 종류(422), 없는 요트(404), 파일 크기 초과(413).
            Exception: DB 저장에 실패하면 저장한 파일을 지운 뒤 원래 예외를 다시 던집니다.
        """
        # ① 입력 검사
        if kind not in {"등록증", "정비", "보험"}:
            raise HTTPException(status_code=422, detail="지원하지 않는 서류 종류입니다.")

        yacht = storage.find_yacht_history(data_dir, yacht_id)
        if yacht is None:
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")

        # ② 최대 크기 + 1바이트까지만 읽어서, 넘치면 너무 큰 파일로 판단
        content = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="파일 크기는 10MiB 이하여야 합니다.")

        # ③ 파일 지문, 그리고 파일 지문을 포함한 기록 지문
        digest = hashlib.sha256(content).hexdigest()
        created_at = now_utc()
        document_id = uuid.uuid4().hex
        canonical_json, record_sha256 = fingerprint({
            "schema": "ahoy:document:v1",
            "document_id": document_id,
            "yacht_id": yacht_id,
            "kind": kind,
            "file_sha256": digest,
            "created_at": created_at,
        })
        same = next((doc for doc in reversed(yacht["documents"]) if doc["sha256"] == digest), None)
        # 브라우저에 따라 경로가 붙어 올 수 있어 이름만 남깁니다.
        file_name = re.split(r"[/\\]", file.filename or "")[-1][:255]
        # ④ 파일 저장 + DB 행 추가
        try:
            storage.save_document(
                data_dir, document_id, yacht_id, kind, digest, created_at, content, file_name, canonical_json, record_sha256
            )
        finally:
            file.file.close()

        # ⑤ 블록체인: 기록 지문을 Memo 로 기록 (chain/__init__.py → chain/solana_memo.py). 실패해도 업로드는 성공.
        tx_signature = record_hash(yacht_id, record_sha256)
        if tx_signature:
            storage.set_document_tx_signature(data_dir, document_id, tx_signature)
        return {
            "id": document_id,
            "kind": kind,
            "sha256": digest,
            "created_at": created_at,
            "record_sha256": record_sha256,
            "tx_signature": tx_signature,
            "same_as": same and {"file_name": same["file_name"], "created_at": same["created_at"]},
        }

    @app.get("/yachts/{yacht_id}")
    def yacht_history(yacht_id: str, request: Request) -> dict:
        """``GET /yachts/{yacht_id}`` : 요트 정보와 서류 이력을 조회합니다.

        Args:
            yacht_id: 조회할 요트 ID.

        Returns:
            ``storage.find_yacht_history`` 결과. 서류는 올린 순이고, 파일명과 승객용 QR 주소는 관리자에게만 줍니다.
            관리자에게는 지운 기록을 체인에서 찾을 때 쓰는 ``service_wallet`` 과, 시연을 켰으면 ``demo`` (바꿔 둔 기록)도 줍니다.

        Raises:
            HTTPException: 없는 요트인 경우(404).
        """
        history = storage.find_yacht_history(data_dir, yacht_id)
        if history is None:
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")
        if request.state.role != "admin":
            del history["boarding_token"]
            for document in history["documents"]:
                del document["file_name"]
            return history
        history["service_wallet"] = service_wallet_address()
        if demo:
            history["demo"] = storage.find_demo_backups(data_dir, yacht_id)
        return history

    @app.get("/yachts/{yacht_id}/departures")
    def yacht_departures(yacht_id: str) -> list[dict]:
        """``GET /yachts/{yacht_id}/departures`` : 출항 체크리스트 이력을 최신순으로 조회합니다."""
        departures = storage.find_yacht_departures(data_dir, yacht_id)
        if departures is None:
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")
        return departures

    @app.post("/yachts/{yacht_id}/departures", status_code=201)
    def create_departure(yacht_id: str, payload: DepartureCreate) -> dict:
        """``POST /yachts/{yacht_id}/departures`` : 출항 체크리스트를 저장하고 해시를 온체인에 기록합니다.

        Raises:
            HTTPException: 없는 요트(404), 점검 누락·정원 초과·잘못된 선원 수(422), 정원 미입력·이미 운항 중(409).
        """
        yacht = storage.find_yacht_history(data_dir, yacht_id)
        if yacht is None:
            raise HTTPException(status_code=404, detail="요트를 찾을 수 없습니다.")
        if set(payload.checks) != CHECK_ITEMS or not all(payload.checks.values()):
            raise HTTPException(status_code=422, detail="안전 점검 4가지를 모두 완료해 주세요.")
        if payload.crew_count > payload.passenger_count:
            raise HTTPException(status_code=422, detail="선원 수가 승선 인원보다 많아요.")
        capacity = yacht["capacity"]
        if capacity is None:
            raise HTTPException(status_code=409, detail="이 요트는 정원이 없어요. 마리나 관리자에게 정원 입력을 요청해 주세요.")
        if payload.passenger_count > capacity:
            raise HTTPException(
                status_code=422, detail=f"정원 {capacity}명을 넘었어요. 선원을 포함해 {capacity}명까지 탈 수 있어요."
            )

        departure_id = uuid.uuid4().hex
        created_at = now_utc()
        canonical_json, digest = fingerprint({
            "schema": "ahoy:departure:v4",
            "yacht_id": yacht_id,
            "passenger_count": payload.passenger_count,
            "crew_count": payload.crew_count,
            "capacity": capacity,
            "checks": payload.checks,
            "created_at": created_at,
        })
        saved = storage.insert_departure(
            data_dir=data_dir,
            departure_id=departure_id,
            yacht_id=yacht_id,
            inspector_name="",
            passenger_count=payload.passenger_count,
            checks_json=json.dumps(payload.checks, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
            manifest_file_name=None,
            manifest_file_sha256=None,
            canonical_json=canonical_json,
            sha256=digest,
            created_at=created_at,
            capacity=capacity,
            crew_count=payload.crew_count,
        )
        if not saved:
            raise HTTPException(status_code=409, detail="이미 운항 중인 요트예요. 입항을 먼저 기록해 주세요.")
        return send_to_chain(departure_id)

    @app.post("/departures/{departure_id}/arrival", status_code=201)
    def create_arrival(departure_id: str) -> dict:
        """``POST /departures/{departure_id}/arrival`` : 지금 시각으로 입항을 남기고 해시를 온체인에 기록합니다."""
        departure = storage.find_departure(data_dir, departure_id)
        if departure is None:
            raise HTTPException(status_code=404, detail="출항 기록을 찾을 수 없습니다.")
        arrived_at = now_utc()
        arrival_json, digest = fingerprint({
            "schema": "ahoy:arrival:v1",
            "yacht_id": departure["yacht_id"],
            "departure_id": departure_id,
            "departure_sha256": departure["sha256"],
            "arrived_at": arrived_at,
        })
        if not storage.set_arrival(data_dir, departure_id, arrived_at, arrival_json, digest):
            raise HTTPException(status_code=409, detail="이미 입항했거나 운항 중이 아닌 기록이에요.")
        return send_to_chain(departure_id)

    @app.post("/departures/{departure_id}/chain")
    def send_to_chain(departure_id: str) -> dict:
        """``POST /departures/{departure_id}/chain`` : 아직 체인에 없는 출항·입항 해시를 (다시) 보냅니다.

        출항·입항을 저장한 직후에도 같은 함수로 보냅니다. 늦게 보낸 기록은 체인 시각도 늦게 찍혀
        공개 확인 페이지에 그만큼 늦었다고 나옵니다.
        """
        departure = storage.find_departure(data_dir, departure_id)
        if departure is None:
            raise HTTPException(status_code=404, detail="출항 기록을 찾을 수 없습니다.")
        yacht_id = departure["yacht_id"]
        departed = arrived = None
        if not departure["tx_signature"]:
            departed = record_hash(yacht_id, departure["sha256"])
        if departure["arrival_sha256"] and not departure["arrival_tx_signature"]:
            arrived = record_hash(yacht_id, departure["arrival_sha256"])
        if departed or arrived:
            storage.set_departure_signatures(data_dir, departure_id, departed, arrived)
        return storage.find_departure(data_dir, departure_id)

    if demo:
        def demo_result(error: str | None) -> dict:
            if error:
                raise HTTPException(status_code=409, detail=error)
            return {"ok": True}

        @app.put("/demo/records/{record_id}")
        def demo_change(record_id: str, payload: DemoChange) -> dict:
            """``PUT /demo/records/{id}`` : 시연. 체인은 그대로 두고 DB 의 출항 인원이나 요트 등록 정보만 바꿉니다."""
            return demo_result(storage.demo_tamper(data_dir, record_id, payload.model_dump(exclude_unset=True)))

        @app.delete("/demo/records/{record_id}")
        def demo_delete(record_id: str) -> dict:
            """``DELETE /demo/records/{id}`` : 시연. 출항 기록을 DB 에서 지웁니다."""
            return demo_result(storage.demo_tamper(data_dir, record_id, None))

        @app.post("/demo/records/{record_id}/restore")
        def demo_restore(record_id: str) -> dict:
            """``POST /demo/records/{id}/restore`` : 시연으로 바꾸거나 지운 기록을 원래대로 돌립니다."""
            return demo_result(storage.demo_restore(data_dir, record_id))

    return app


# uvicorn app.main:app 이 실행하는 실제 앱 (Dockerfile 의 CMD 참고)
app = create_app()
