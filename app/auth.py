"""HTTP Basic 인증: 로그인 파일 읽기와 ``Authorization`` 헤더 검사.

FastAPI 를 몰라도 되는 함수만 둡니다. 401 응답을 만드는 일은 ``app/main.py`` 가 합니다.
"""

import hmac
from base64 import b64decode
from pathlib import Path


def load_basic_auth(auth_file: Path) -> list[tuple[str, str]]:
    """로그인 정보 파일("아이디:비밀번호", 한 줄에 한 계정)을 읽습니다.

    ``create_app`` 의 lifespan 에서 호출합니다. 설정이 잘못됐으면 인증 없이 뜨는 대신
    서버 시작 자체를 실패시킵니다. 여러 줄이면 모두 같은 권한의 계정입니다 (예: 심사용 계정 추가).

    Args:
        auth_file: 로그인 정보 파일 경로.

    Returns:
        ``(아이디, 비밀번호)`` 튜플 목록. 첫 번째 ``:`` 에서만 나누므로 비밀번호에는
        ``:`` 가 들어가도 됩니다. 빈 줄은 건너뜁니다.

    Raises:
        RuntimeError: 파일을 읽을 수 없거나, 계정이 없거나, 형식이 틀린 줄이 있는 경우.
    """
    try:
        lines = auth_file.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError(f"Required Basic Auth credentials file is unavailable: {auth_file}") from exc
    accounts = []
    for line in filter(None, (line.rstrip("\r") for line in lines)):
        username, _, password = line.partition(":")
        if not username or not password:
            raise RuntimeError("Basic Auth credentials file must contain username:password on each line")
        accounts.append((username, password))
    if not accounts:
        raise RuntimeError("Basic Auth credentials file contains no credentials")
    return accounts


def find_account(authorization: str, accounts: list[tuple[str, str]] | None) -> str | None:
    """``Authorization`` 헤더와 맞는 계정의 아이디를 돌려줍니다. 맞는 계정이 없으면 ``None`` 입니다."""
    return next((username for username, password in accounts or [] if is_authorized(authorization, username, password)), None)


def is_authorized(authorization: str, username: str | None, password: str | None) -> bool:
    """``Authorization`` 헤더가 설정된 아이디·비밀번호와 맞는지 검사합니다.

    브라우저가 보낸 ``Basic base64(아이디:비밀번호)`` 를 풀어 비교합니다.
    ``hmac.compare_digest`` 는 비교 시간 차이로 비밀번호를 추측하는 공격(타이밍 공격)을
    막아 주는 비교 함수입니다.

    Args:
        authorization: ``Authorization`` 헤더 값 (없으면 빈 문자열).
        username: 설정된 아이디.
        password: 설정된 비밀번호.

    Returns:
        맞으면 ``True``. 헤더 형식이 깨졌어도 예외 없이 ``False`` 입니다.

    Note:
        ``compare_digest`` 는 ``str`` 이면 ASCII 만 받으므로(그 외에는 ``TypeError``),
        한글 아이디·비밀번호도 처리할 수 있게 UTF-8 바이트로 바꿔 비교합니다.
    """
    try:
        scheme, encoded = authorization.split(" ", 1)
        supplied = b64decode(encoded, validate=True).decode("utf-8")
        supplied_username, supplied_password = supplied.split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return False
    return (
        scheme.lower() == "basic"
        and hmac.compare_digest(supplied_username.encode("utf-8"), (username or "").encode("utf-8"))
        and hmac.compare_digest(supplied_password.encode("utf-8"), (password or "").encode("utf-8"))
    )
