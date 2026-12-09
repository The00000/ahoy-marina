# Ahoy Marina

요트 출항·입항과 승선 인원을 기록하고, 그 지문을 Solana devnet에 남기는 서비스입니다.
DB 기록을 고치거나 지우면 체인 기록과 맞지 않아 드러납니다.

## 하는 일

| 누가 | 화면 | 하는 일 |
|---|---|---|
| 마리나 관리자 | `/admin` | 요트 등록(요트마다 토큰 1개 발행), 서류 등록, 위변조 확인 |
| 대여업체 | `/` | 출항·입항 기록 |
| 승객 | `/board/{token}` | 요트에 붙은 QR로 승선 인원 신고. 이름과 연락처는 받지 않음 |
| 누구나 | `/check`, `/verify/{id}` | 선박번호로 기록 조회와 검증. 로그인 없음 |

기록을 저장할 때마다 SHA-256 지문을 Solana Memo로 남깁니다. 위변조 확인 화면은 브라우저에서 DB와 체인을 직접 비교해 바뀐 기록과 지워진 기록을 찾습니다.

## 실행

```bash
docker compose up -d
```

<http://localhost:8000>에서 열립니다. 외부에는 직접 열리지 않습니다(127.0.0.1).

`/home/to/ahoy-secrets/`에 아래 파일이 필요합니다. 컨테이너에는 읽기 전용으로 연결되며, 커밋하거나 출력하지 않습니다.

| 파일 | 내용 |
|---|---|
| `basic-auth.txt` (필수) | 관리자 계정. 한 줄에 `아이디:비밀번호` 하나, 모든 줄이 같은 권한 |
| `operator-auth.txt` (선택) | 대여업체 계정. 업체 화면만 사용 |
| `solana-devnet.json` | devnet 지갑. [chain/README.md](chain/README.md) 참고 |

데이터는 `/home/to/ahoy-data/`의 `app.db`(DB)와 `uploads/`(서류)에 저장됩니다. 업데이트 전에는 이 폴더를 백업하세요. 새 테이블과 열은 시작할 때 자동으로 추가됩니다.

## 위변조 시연

`docker-compose.yml`에 `AHOY_DEMO: "1"`이 있으면 관리자 화면에 DB 수정 메뉴가 생깁니다.

1. DB 수정에서 승선 인원을 바꾸거나 기록을 지웁니다. Solana에는 알리지 않습니다.
2. 위변조 확인에서 위변조 검증하기를 누르면 바뀐 기록과 지워진 기록이 표시됩니다.
3. DB 수정의 원래대로 되돌리기로 복구합니다.

시연이 끝나면 기록을 되돌린 뒤 `AHOY_DEMO`를 지우세요.

## 테스트

```bash
python3 -m pip install -r requirements-test.txt
python3 -m unittest discover -s tests -v
node --test tests/verdict.test.mjs
```

## 폴더

- `app/` FastAPI 서버와 화면
- `chain/` Solana 연동 (토큰 발행, Memo 기록)
- `docs/` 문서
- `tests/` 테스트

## 문서

- [docs/FLOW.md](docs/FLOW.md) 동작 흐름과 Solana 용어
- [docs/DATABASE_AND_BLOCKCHAIN.md](docs/DATABASE_AND_BLOCKCHAIN.md) 테이블, 기록 형식, 검증 규칙, API
- [app/DESIGN.md](app/DESIGN.md) 화면 디자인
- [chain/README.md](chain/README.md) Solana 연동과 서버 첫 설정
