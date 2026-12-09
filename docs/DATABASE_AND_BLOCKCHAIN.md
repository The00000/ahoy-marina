# Ahoy Marina 데이터베이스와 블록체인 명세

기준일은 2026-12-08이며, 이 문서가 들어 있는 커밋의 구현을 설명한다. 운영 서버의 실제 DB 내용이나 배포 버전을 조회한 결과는 포함하지 않는다. 구현을 읽을 때는 [데이터 저장 코드](../app/storage.py), [API 코드](../app/main.py), [체인 연동 코드](../chain/)를 함께 참고한다.

## 1. 구성과 데이터 흐름

Ahoy Marina는 FastAPI 서버, SQLite 데이터베이스, 서버의 업로드 파일 저장소, Solana devnet을 사용한다. 관리자와 대여업체는 인증된 화면에서 정보를 등록하고, 일반 사용자는 공개 조회 화면에서 출항 기록을 확인한다.

```text
관리자 ── 요트 등록 ──┬── SQLite yachts에 정보 저장
                     └── Solana에 요트별 SPL 토큰 1개 발행 시도

관리자 ── 서류 업로드 ┬── uploads/에 파일 저장 + SQLite documents에 파일 지문과 기록 지문 저장
                     └── Solana Memo에 요트 ID와 기록 지문 기록 시도

승객 ─── 일행 인원 ───┬── SQLite passenger_counts에 원본 JSON과 해시 저장 (대여업체를 거치지 않음)
                     └── Solana Memo에 요트 ID와 해시 기록 시도

대여업체 ─ 출항·입항 ─┬── SQLite departures에 원본 JSON과 해시 저장
                     └── 출항과 입항마다 Solana Memo에 요트 ID와 해시 기록 시도

일반 사용자 ─ 공개 확인 ┬── 서버에서 출항 원본 JSON과 트랜잭션 서명 조회
                      └── 브라우저에서 해시를 다시 계산하고 Solana Memo, 서명 지갑, 거래 시각과 비교
```

온체인 기록에는 서비스 지갑 주소, 거래 서명, 거래 시각 등 Solana 트랜잭션의 공개 정보도 포함된다. 요트 이름, 선박번호, 선주 이름, 서류 파일과 출항 원본 JSON은 서비스가 Memo에 직접 넣지 않는다. 요트 ID와 해시는 공개된다.

## 2. 저장 위치와 설정

| 항목 | 현재 코드와 Docker Compose의 설정 |
|---|---|
| DB 종류 | SQLite 3 |
| 컨테이너 데이터 디렉터리 | `AHOY_DATA_DIR`, 기본값 `/data` |
| DB 파일 | `<데이터 디렉터리>/app.db` |
| 서류 원본 | `<데이터 디렉터리>/uploads/<서류 ID>.upload` |
| Compose 마운트 | 호스트 `/home/to/ahoy-data`를 컨테이너 `/data`로 연결 |
| 로그인·지갑 파일 | 호스트 `/home/to/ahoy-secrets`를 컨테이너 `/secrets`에 읽기 전용으로 연결 |
| 관리자 계정 | `AHOY_BASIC_AUTH_FILE`, 기본값 `/secrets/basic-auth.txt` |
| 대여업체 계정 | `AHOY_OPERATOR_AUTH_FILE`, 기본값 `/secrets/operator-auth.txt`. 파일이 없으면 해당 계정 없음 |
| Solana 지갑 키 | `AHOY_SOLANA_KEYPAIR`, 기본값 `/secrets/solana-devnet.json` |
| 서버 RPC | `AHOY_SOLANA_RPC_URL`, 기본값 `https://api.devnet.solana.com` |
| 공개 QR 기준 주소 | `AHOY_PUBLIC_URL`. 미설정 시 요청에서 생성한 주소 사용 |
| 위변조 시연 | `AHOY_DEMO=1`일 때만 켜짐. 현재 Compose 파일에서 켜 둠 |

DB 파일은 생성 후 권한 `0600`으로 설정하고 업로드 디렉터리는 생성 시 `0700`, 서류 파일은 `0600`을 요청한다. 계정 파일에는 `아이디:비밀번호`를 한 줄에 한 계정씩 쓴다. 줄을 더하면 같은 권한의 계정이 하나 더 생긴다(예: 심사용 관리자 계정). 계정과 역할은 DB에 저장하지 않는다. Compose의 실제 마운트는 [docker-compose.yml](../docker-compose.yml), 기본 경로는 [app/main.py](../app/main.py), 지갑과 RPC 설정은 [chain/solana_memo.py](../chain/solana_memo.py)에 정의돼 있다.

서버 RPC 주소 검사는 URL에 `devnet`, `localhost`, `127.0.0.1` 중 하나가 들어 있는지 확인하는 문자열 검사다. 공개 검증 브라우저는 별도로 `https://api.devnet.solana.com`을 고정 사용한다. QR 기준 주소는 현재 Compose 파일에 설정돼 있다.

## 3. DB 관계와 공통 규칙

```mermaid
erDiagram
    YACHTS ||--o{ DOCUMENTS : "yacht_id"
    YACHTS ||--o{ DEPARTURES : "yacht_id"
    YACHTS ||--o{ CAPACITY_CHANGES : "yacht_id"
    DEPARTURES ||--o{ PASSENGER_COUNTS : "departure_id"
```

- 요트, 서류, 출항의 ID는 애플리케이션이 생성하는 UUID4의 하이픈 없는 32자리 소문자 16진 문자열이다.
- 기록 시각은 UTC 기준 ISO 8601 문자열이며 초 단위다. 예를 들면 `2026-12-07T01:02:03+00:00`이다. 요트 목록의 오늘 출항 건수는 한국 시간 UTC+9 날짜로 계산한다.
- SQLite 연결마다 외래 키를 활성화한다. `documents.yacht_id`와 `departures.yacht_id`는 `yachts.id`를 참조하고 `ON DELETE CASCADE`를 지정한다. 현재 요트 삭제 API는 없다. DB에서 요트 행을 삭제해 연결된 서류 행이 삭제되더라도 파일을 함께 삭제하는 처리는 구현돼 있지 않다.
- 선박번호에는 DB의 `UNIQUE` 제약이 없다. 등록할 때 앞뒤 공백을 지우고 영문 대소문자를 무시해 같은 번호가 있으면 저장하지 않는다(409). 이 규칙이 생기기 전에 중복 등록된 요트는 그대로 남아 있고 공개 검색 결과에 함께 나올 수 있다.
- 서버 시작 시 테이블과 인덱스를 `IF NOT EXISTS`로 생성하고, 나중에 늘어난 열(`storage.ADDED_COLUMNS`)이 없으면 빈 값으로 추가한다. 기존 행의 값은 바꾸지 않는다. 그 외 임의의 구형 스키마를 모두 변환하는 일반 마이그레이션 체계는 없다.

### 3.1 `yachts` — 요트 등록

| 열 | SQLite 타입과 제약 | 의미 |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | 서비스가 생성한 요트 식별자 |
| `name` | `TEXT NOT NULL` | 요트 이름 |
| `vessel_number` | `TEXT NOT NULL` | 선박번호 |
| `owner_name` | `TEXT NOT NULL` | 선주 이름. 사용자 계정과 연결되지 않은 문자열 |
| `created_at` | `TEXT NOT NULL` | 등록 시각 |
| `mint_address` | `TEXT`, NULL 가능 | 발행 전송 후 저장한 SPL 토큰 mint 주소. 발행을 건너뛰거나 전송이 실패하면 NULL |
| `capacity` | `INTEGER`, NULL 가능 | 선원을 포함한 최대 승선 인원. 이 열이 생기기 전에 등록한 요트는 관리자가 입력할 때까지 NULL이고 출항 기록을 저장할 수 없다 |
| `capacity_tx_signature` | `TEXT`, NULL 가능 | 지금 정원을 올린 거래 서명. 아직 올리지 않았거나 전송이 실패하면 NULL |
| `boarding_token` | `TEXT`, NULL 가능 | 요트에 붙이는 승객용 QR 주소의 임의 문자열. 요트마다 하나이고 바뀌지 않는다 |
| `registration_json` | `TEXT`, NULL 가능 | 등록 해시를 계산한 원본 문자열(`ahoy:yacht:v1`). 이 열이 생기기 전에 등록한 요트는 NULL |
| `registration_tx_signature` | `TEXT`, NULL 가능 | 토큰 발행 거래 서명. 정원과 등록 해시가 이 거래의 Memo에 있다 |

요트 등록 API는 `name`과 `owner_name`을 각각 1~200자, `vessel_number`를 1~100자, `capacity`를 1~200으로 검사한다. 길이 검사를 통과한 문자열의 앞뒤 공백을 제거하고, 공백만 남으면 거절한다. 정원은 `PATCH /yachts/{id}`로 바꿀 수 있고, 이미 남긴 출항 기록의 정원은 바뀌지 않는다.

### 3.2 `documents` — 요트 서류

| 열 | SQLite 타입과 제약 | 의미 |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | 서류 식별자 |
| `yacht_id` | `TEXT NOT NULL`, 외래 키 | 관련 요트 ID |
| `kind` | `TEXT NOT NULL`, CHECK | `등록증`, `정비`, `보험` 중 하나 |
| `sha256` | `TEXT NOT NULL` | 파일 바이트의 SHA-256을 소문자 16진수 64자로 표현한 값 |
| `created_at` | `TEXT NOT NULL` | 업로드 시각 |
| `storage_name` | `TEXT NOT NULL` | `uploads/` 아래 파일명. `<서류 ID>.upload` 형식 |
| `file_name` | `TEXT`, NULL 가능 | 올린 파일 이름. 관리자에게만 반환하고 체인에는 올리지 않는다 |
| `canonical_json` | `TEXT`, NULL 가능 | 기록 지문을 계산한 원본 문자열(`ahoy:document:v1`) |
| `record_sha256` | `TEXT`, NULL 가능 | `canonical_json`의 SHA-256. 체인에 올리는 기록 지문 |
| `tx_signature` | `TEXT`, NULL 가능 | Memo 거래 서명. 미전송·오류 시 NULL |

`(yacht_id, created_at)` 인덱스가 있다. 파일 크기는 최대 10 MiB다. MIME 타입과 크기는 저장하지 않는다. 뒤의 네 열은 나중에 추가해서 예전 서류는 NULL이다. 같은 요트에 파일 지문이 같은 서류가 이미 있으면 저장은 하고, 업로드 응답의 `same_as`로 전에 올린 파일 이름과 시각을 알려 준다.

### 3.3 `departures` — 출항 전 점검 기록

| 열 | SQLite 타입과 제약 | 의미 |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | 출항 기록 식별자 |
| `yacht_id` | `TEXT NOT NULL`, 외래 키 | 관련 요트 ID |
| `inspector_name` | `TEXT NOT NULL DEFAULT ''` | 과거 기록 호환 필드. 현재 새 기록에는 빈 문자열 저장 |
| `passenger_count` | `INTEGER NOT NULL` | 승선 인원. 현재 API에서 1~200 |
| `checks_json` | `TEXT NOT NULL` | 점검 항목과 결과를 담은 JSON 문자열 |
| `manifest_file_name` | `TEXT`, NULL 가능 | 과거 호환 필드. 현재 새 기록은 NULL |
| `manifest_file_sha256` | `TEXT`, NULL 가능 | 과거 호환 필드. 현재 새 기록은 NULL |
| `canonical_json` | `TEXT NOT NULL` | 출항 기록 해시를 계산한 정확한 원본 문자열 |
| `sha256` | `TEXT NOT NULL` | `canonical_json` UTF-8 바이트의 SHA-256, 소문자 16진수 64자 |
| `tx_signature` | `TEXT`, NULL 가능 | Memo 트랜잭션 전송 후 받은 서명. 미전송·오류 시 NULL |
| `created_at` | `TEXT NOT NULL` | 기록 생성 시각 |
| `capacity` | `INTEGER`, NULL 가능 | 출항할 때의 정원. 정원 기능 이전 기록은 NULL |
| `arrived_at` | `TEXT`, NULL 가능 | 입항 시각. 입항 전이면 NULL |
| `arrival_json` | `TEXT`, NULL 가능 | 입항 해시를 계산한 원본 문자열(`ahoy:arrival:v1`) |
| `arrival_sha256` | `TEXT`, NULL 가능 | `arrival_json`의 SHA-256 |
| `arrival_tx_signature` | `TEXT`, NULL 가능 | 입항 Memo 거래 서명 |
| `crew_count` | `INTEGER`, NULL 가능 | `passenger_count` 가운데 선원 수. 나눠 적기 전의 기록은 NULL |

`(yacht_id, created_at)` 인덱스가 있다. `capacity`가 있고 `arrived_at`이 NULL인 행이 운항 중인 기록이며, 부분 UNIQUE 인덱스 `idx_departures_at_sea`가 요트당 한 건만 허용한다. 정원 기능 이전 기록은 운항 중으로 세지 않는다. 현재 새 기록의 점검자는 입력받지 않는다. Pydantic 모델은 `passenger_count`, `crew_count`, `checks` 외의 필드를 무시한다. 과거의 `canonical_json`에는 그때 저장한 필드가 그대로 남을 수 있다.

점검은 다음 네 항목이다.

| JSON 키 | 화면의 항목 |
|---|---|
| `manifest_checked` | 승선신고서 확인 |
| `id_verified` | 신분증 확인 |
| `lifejacket_worn` | 구명조끼 전원 착용 |
| `safety_weather_briefed` | 안전·기상 안내 |

서버는 네 키가 정확히 있고 값이 모두 참일 때만 저장한다(아니면 422). 승선 인원이 정원을 넘으면 422, `crew_count`가 `passenger_count`보다 많으면 422, 정원이 없거나 이미 운항 중이면 409로 거절한다. 실제로 점검했는지는 서버가 알 수 없다. [요청 모델과 저장 처리](../app/main.py)

### 3.4 `capacity_changes` — 정원 이력

정원을 등록하거나 저장할 때마다 한 줄씩 쌓는다. `capacity`, 저장 시각 `changed_at`, 그 정원을 올린 거래 서명 `tx_signature`(실패하면 NULL)가 있다. 이 테이블이 생기기 전의 정원은 시작할 때 한 줄로 옮기고, 언제 저장했는지 모르므로 `changed_at`은 NULL이다.

### 3.5 `passenger_counts` — 승객이 남긴 인원

승객이 요트에 붙은 QR로 로그인 없이 남긴 일행 인원이다. 업체가 출항을 기록한 뒤 입항하기 전까지만 받고, 정원을 넘어도 받는다. 대여업체와 관리자가 고치거나 지우는 API는 없다.

| 열 | 의미 |
|---|---|
| `departure_id` | 어느 출항에 남겼는지 |
| `party` | 브라우저 쿠키와 출항 ID로 만든 일행 번호. 쿠키 값은 저장하지 않고, 출항마다 달라 서로 이어지지 않는다 |
| `people` | 일행 인원. 취소하면 같은 크기의 음수 행을 더한다. 출항의 합계는 이 열의 합이다 |
| `canonical_json`, `sha256`, `tx_signature`, `created_at` | 다른 기록과 같다 |

같은 브라우저는 출항 한 번에 한 번만 남긴다. 시크릿 창이나 다른 브라우저까지 막지는 못한다. 한 출항에 200건까지만 받는다.

화면은 이 합계가 업체가 적은 승객 수(`passenger_count - crew_count`)보다 많으면 "인원 확인 필요"를 띄운다. 장난이나 실수일 수 있어 위반으로 단정하지 않는다. 적은 것은 남기지 않은 승객이 있다는 뜻이라 문제로 보지 않는다.

이름, 생년월일, 연락처는 받지 않는다. 승선신고서와 신분증 확인은 대여업체가 따로 한다. 잠시 승객 명단을 받던 버전(커밋 `afeadbc`)을 실행한 DB에는 `boarding_forms` 테이블이 남아 있을 수 있다. 앱은 이 테이블을 읽지 않고, 석 달이 지난 행만 시작할 때 지운다.

### 3.6 `demo_backups` — 위변조 시연

`AHOY_DEMO=1`이면 관리자에게 DB 수정 메뉴(`/admin#/db`)가 보인다. 실제 DB의 출항 인원, 요트 이름, 선주, 정원을 원본 JSON까지 바꾸고, 출항 기록을 입항과 승객 인원까지 지울 수 있다. 체인에는 아무것도 보내지 않으므로 바로 어긋난다. 처음 바꾸기 전의 값은 이 테이블에 JSON으로 남고, 되돌리면 사라진다. 끄기 전에 바꿔 둔 기록을 먼저 되돌려야 한다.

지운 기록은 위변조 확인 화면의 [위변조 검증하기]가 서비스 지갑의 최근 거래 1000건에서 찾는다. 이 요트의 Memo인데 거래 서명도 해시도 DB에 없으면 "DB에서 사라진 기록"으로 보여 준다. 시연을 꺼도 이 검사는 한다. 해시만 있으므로 지운 내용은 알 수 없고, 있었다는 사실과 시각만 알 수 있다.

## 4. 원본 JSON과 해시 계산

출항 기록은 다음 일곱 키로 원본 객체를 만든다.

| 키 | 값 |
|---|---|
| `schema` | 고정 문자열 `ahoy:departure:v4`. 예전 기록은 선원 수가 없는 `v2`, 정원도 없는 `v1`이다. `v3`은 승객 명단을 받던 때의 형식으로 `boarding_forms`가 더 있다 |
| `yacht_id` | 서비스의 요트 ID |
| `passenger_count` | 선원을 포함한 승선 인원 |
| `crew_count` | 선원 수 |
| `capacity` | 출항할 때의 정원 |
| `checks` | 제출된 점검 항목과 불리언 값 |
| `created_at` | 서버가 생성한 UTC 시각 |

요트 등록, 입항, 서류, 승객 인원도 같은 방식으로 원본을 만든다.

| 기록 | `schema` | 나머지 키 |
|---|---|---|
| 요트 등록 | `ahoy:yacht:v1` | `yacht_id`, `name`, `vessel_number`, `owner_name`, `capacity`, `created_at` |
| 승객 인원 | `ahoy:passengers:v1` | `yacht_id`, `departure_id`, `departure_sha256`, `party`(일행 번호), `people`(취소는 음수), `created_at` |
| 입항 | `ahoy:arrival:v1` | `yacht_id`, `departure_id`, `departure_sha256`(출항 해시), `arrived_at` |
| 서류 | `ahoy:document:v1` | `document_id`, `yacht_id`, `kind`, `file_sha256`(파일 지문), `created_at` |

서류 원본에는 서류마다 다른 `document_id`가 들어가므로, 같은 파일을 다시 올려도 기록 지문은 달라진다. 파일 지문은 같은 파일이면 항상 같다.

서버는 Python `json.dumps`에 `ensure_ascii=False`, `separators=(",", ":")`, `sort_keys=True`를 적용한다. 이렇게 만든 문자열을 UTF-8로 인코딩하고 SHA-256을 계산한다. `checks_json`도 같은 정렬·구분자 규칙을 쓴다. 기록 ID, 요트 이름, 선박번호, 선주 이름, 현재 로그인 계정, 문서 파일은 현재 출항 해시의 입력에 포함되지 않는다.

다음 값은 형식을 보여 주기 위해 만든 예시다. 줄바꿈 없이 표시한 JSON 문자열 자체가 해시 입력이다.

```json
{"capacity":10,"checks":{"id_verified":true,"lifejacket_worn":true,"manifest_checked":true,"safety_weather_briefed":true},"created_at":"2026-12-08T01:02:03+00:00","crew_count":1,"passenger_count":5,"schema":"ahoy:departure:v4","yacht_id":"0123456789abcdef0123456789abcdef"}
```

이 문자열의 SHA-256은 `7c716b86d4239d74dcb20f9053b03cdf59672150d2262a0ef101daaf92b1b8f7`다. 공백이나 키 순서가 다른 문자열은 같은 JSON 객체로 해석돼도 해시가 달라질 수 있다. 공개 검증은 객체를 다시 직렬화하지 않고 서버가 반환한 `canonical_json` 문자열 자체를 해시한다. 과거 기록은 그 당시 저장한 원본 문자열을 기준으로 검증한다.

## 5. Solana에 기록되는 정보

### 5.1 네트워크와 프로그램

기본 네트워크는 테스트용 **Solana devnet**이다. 서버는 Solana JSON-RPC로 전송하며 수수료와 계정 생성에 필요한 SOL은 서비스 지갑에서 지불한다. 코드는 Solana의 기존 SPL Token 프로그램과 Memo 프로그램을 호출한다. 별도로 배포한 Ahoy Marina 스마트컨트랙트는 없다.

| 항목 | 주소 |
|---|---|
| 기본 devnet RPC | `https://api.devnet.solana.com` |
| SPL Token 프로그램 | `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA` |
| Memo 프로그램 | `MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr` |

### 5.2 요트 등록과 토큰 발행

관리자가 요트를 등록하면 서버가 먼저 `yachts` 행을 저장하고 신규 mint 키를 만든다. 하나의 트랜잭션에 다음 명령을 묶어 보낸다.

1. 82바이트 mint 계정을 만들고 유지에 필요한 잔액을 넣는다.
2. 소수점 0, 초기 발행 권한은 서비스 지갑, 동결 권한 없음으로 초기화한다.
3. 서비스 지갑의 해당 토큰 보관 계정(Associated Token Account)을 만든다.
4. 토큰을 서비스 지갑에 1개 발행한다.
5. 추가 발행 권한을 제거한다.
6. Memo에 `ahoy:v1:yacht:<요트ID>:capacity:<정원>:<등록 원본의 SHA-256>`을 기록한다.

트랜잭션은 서비스 지갑과 신규 mint 키로 서명한다. 전송 후 반환된 mint 주소와 거래 서명을 `yachts.mint_address`와 `yachts.registration_tx_signature`에 저장한다. 정원은 탐색기에서 바로 읽히고, 이름과 선박번호, 선주는 해시로만 들어간다. 토큰은 일반 SPL Token으로 발행되며 코드에는 별도의 메타데이터 계정, 요트 이름·선박번호 메타데이터, 전송 금지 규칙이 없다. 서비스 지갑이 발행된 토큰을 보유한다. 해당 mint의 공급량은 발행 시 1개이며 추가 발행 권한이 없다. [발행 트랜잭션](../chain/solana_token.py)

예를 들어 요트 ID가 `0123456789abcdef0123456789abcdef`이고 정원이 10명이면 토큰 발행 거래의 Memo는 `ahoy:v1:yacht:0123456789abcdef0123456789abcdef:capacity:10:<해시>`다. 등록 원본을 남기기 전에 발행한 토큰의 Memo는 요트 ID에서 끝난다. 한 등록 건의 ID와 토큰을 연결하는 값이며, 실제 선박과의 관계는 관리자가 입력한 DB 정보를 통해 확인한다. 중복 차단 이전에 같은 선박번호로 여러 번 등록한 요트에는 토큰도 여러 개 있을 수 있다.

### 5.3 서류, 출항, 입항, 승객 인원의 Memo

서류, 출항, 입항, 승객 인원 모두 각각 별도 거래로 같은 형식의 UTF-8 Memo를 남긴다.

```text
ahoy:v1:<요트ID>:<SHA-256 64자리 소문자 16진수>
```

- 해시는 4절의 원본 JSON 문자열을 UTF-8로 인코딩한 바이트의 SHA-256이다. 서류는 기록 지문(`record_sha256`)을 올린다. 기록 지문이 생기기 전의 서류는 파일 지문을 올렸다.
- Memo 자체에는 서류·출항·입항의 종류, 기록 ID, mint 주소가 없다. 같은 요트 ID 형식을 사용한다.
- Memo 명령에는 서비스 지갑을 서명자로 넣고, 서비스 지갑이 거래 수수료를 부담한다.
- 거래 서명은 서류는 `documents.tx_signature`, 출항은 `departures.tx_signature`, 입항은 `departures.arrival_tx_signature`, 승객 인원은 `passenger_counts.tx_signature`에 저장한다. 예전 서류의 거래 서명은 저장하지 않았다.

### 5.4 정원의 Memo

등록할 때의 정원은 토큰 발행 거래의 Memo에 숫자 그대로 들어간다(5.2). 그 뒤 정원을 저장할 때마다 별도 거래로 남긴다.

```text
ahoy:v1:capacity:<요트ID>:<정원>
```

출항 인원은 체인이 아니라 서버가 DB의 정원으로 제한한다. 이전 정원과 거래 서명은 `capacity_changes`에 남고, 관리자 메뉴의 위변조 확인 화면(`/admin#/yachts/{id}/chain`)이 등록, 정원, 서류, 출항, 입항, 승객 인원의 DB 값과 devnet의 Memo를 나란히 보여 준다. 이 화면은 값이 같은지만 보고, 올린 지갑과 시각까지 보는 판정은 공개 확인 화면이 한다. 공개 확인 화면은 정원 Memo를 대조하지 않는다.

## 6. 저장과 체인 전송의 순서 및 실패 시 상태

| 작업 | 순서 | 체인 실패 시 애플리케이션 상태 |
|---|---|---|
| 요트 등록 | DB에 요트와 등록 원본 추가 → 정원과 등록 해시를 담아 토큰 전송 → 반환된 mint 주소와 서명 저장 | 요트 등록은 성공하며 `mint_address`는 NULL로 남을 수 있다. 주소가 있으면 RPC 전송 후 반환된 값이다. |
| 정원 변경 | DB에 정원 저장 → Memo 전송 → 반환된 서명 저장 | 정원은 저장되고 `capacity_tx_signature`는 NULL이다. 관리자가 다시 저장하면 다시 전송한다. |
| 서류 업로드 | 파일 저장 → 서류 행 저장 → Memo 전송 → 반환된 서명 저장 | 파일과 서류 행은 남고 `tx_signature`는 NULL이다. 서류는 다시 보내기가 없다. |
| 승객 인원 | 원본 JSON과 해시를 DB에 저장 → Memo 전송 → 반환된 서명 저장 | 인원은 저장되고 `tx_signature`는 NULL이다. 다시 보내기가 없다. |
| 출항·입항 | 원본 JSON과 해시를 DB에 저장 → Memo 전송 → 반환된 서명 저장 | 기록은 남고 서명은 NULL이다. 화면의 [다시 보내기](`POST /departures/{id}/chain`)로 다시 전송한다. |

서류 저장 중 파일 쓰기 또는 DB 삽입이 실패하면 생성한 파일을 삭제하고 오류를 전달한다. 지갑 파일이 없거나 체인 전송 중 예외가 나면 체인 함수는 `None`을 반환하고 오류 유형을 로그에 남긴다. DB 저장과 체인 전송은 하나의 원자적 트랜잭션으로 묶여 있지 않다. 전송 후 DB 업데이트 전 장애가 나면 체인과 DB 상태가 어긋날 수 있고, 자동 재시도는 없다. 다시 보내기는 DB에 서명이 없는 해시만 전송하며, 늦게 보낸 기록은 거래 시각도 늦어 공개 확인 화면에 그만큼 늦었다고 나온다.

RPC의 `sendTransaction`은 사전 검사에 `confirmed` 수준을 요청하고 트랜잭션 서명을 반환한다. 저장 API는 거래가 `confirmed` 또는 `finalized`에 도달할 때까지 기다리지 않는다. 따라서 `mint_address`나 `tx_signature`가 있다는 사실만으로 확정이 보장되지는 않는다. 공개 검증의 `getTransaction`은 `confirmed` 수준으로 조회하므로 전송 직후에는 아직 못 찾거나 RPC 오류가 날 수 있다. [전송 코드](../chain/solana_memo.py) · [애플리케이션 처리](../app/main.py)

## 7. 공개 조회와 검증

| 경로 | 인증 | 응답 또는 역할 |
|---|---|---|
| `GET /check` | 없음 | 선박번호 또는 출항 확인 링크를 입력하는 화면 |
| `GET /public/departures?vessel_number=...` | 없음 | 선박번호 대소문자를 구분하지 않고 최근 출항 최대 20건 조회. 각 항목은 `id`, `yacht_name`, `vessel_number`, `created_at`, `passenger_count`, `on_chain` |
| `GET /public/departures/{id}` | 없음 | `id`, 현재 DB의 `yacht_name`과 `vessel_number`, 저장된 `canonical_json`, `tx_signature`, `arrival_json`, `arrival_tx_signature`, 승객이 남긴 인원 기록 `passenger_counts`, 서비스 지갑 공개 주소 `service_wallet` |
| `GET /verify/{id}` | 없음 | 출항 기록 공개 확인 화면 |
| `GET /verify/{id}/qr.svg` | 없음 | 위 확인 화면 주소를 담은 SVG QR. `AHOY_PUBLIC_URL`이 있으면 그 주소를 우선 사용 |
| `GET /board/{token}`, `GET /board/{token}/qr.svg` | 없음 | 승객이 여는 인원 남기기 화면과 그 주소의 QR |
| `GET /public/boarding/{token}` | 없음 | 요트 이름과 선박번호, 운항 중이면 업체 기록 인원, 승객이 남긴 인원, 이 브라우저가 남긴 인원. 브라우저 쿠키를 준다 |
| `POST /public/boarding/{token}` | 없음 | `{"people": 3}`으로 일행 인원 저장. 운항 중이 아니거나 이 브라우저가 이미 남겼으면 409 |
| `DELETE /public/boarding/{token}` | 없음 | 이 브라우저가 남긴 인원 취소. 취소 기록이 한 줄 더 쌓인다 |
| `GET /yachts` 및 `GET /yachts/{id}` | 관리자 또는 대여업체 | 요트 목록(정원, 운항 중인 기록 `at_sea` 포함) 또는 요트 정보와 서류·정원·승객 인원 이력. 서류 파일 이름과 승객용 QR 주소는 관리자에게만 |
| `GET /yachts/{id}/departures` | 관리자 또는 대여업체 | 해당 요트의 출항 이력과 원본·해시·서명 |
| `POST /yachts`, `PATCH /yachts/{id}`, `POST /yachts/{id}/documents` | 관리자 | 요트 등록, 정원 수정, 서류 업로드 |
| `POST /yachts/{id}/departures` | 관리자 또는 대여업체 | 출항 점검 기록 저장 |
| `POST /departures/{id}/arrival` | 관리자 또는 대여업체 | 지금 시각으로 입항 기록. 출항 한 건에 한 번 |
| `POST /departures/{id}/chain` | 관리자 또는 대여업체 | 서명이 없는 출항·입항 해시를 다시 전송 |
| `PUT`, `DELETE /demo/records/{id}`, `POST /demo/records/{id}/restore` | 관리자, `AHOY_DEMO=1`일 때만 | 위변조 시연. DB 값 바꾸기(출항 `{"passenger_count": 8}`, 요트 `{"name", "owner_name", "capacity"}` 중 일부), 출항 지우기, 되돌리기 |

공개 경로는 지정된 형식의 GET 요청과 승객 인원의 POST, DELETE에만 적용된다. `/admin`에 대여업체 계정으로 접근하면 관리자 재인증을 유도하는 401을 반환하고, 관리자 전용 쓰기 요청은 403을 반환한다. 로그인은 서버에 설정된 공용 관리자 계정과 선택적인 대여업체 계정으로 이루어지며, 업체별·요트별 접근 범위나 개별 사용자 계정은 구현돼 있지 않다.

공개 확인의 순서는 다음과 같다.

1. 브라우저가 공개 API에서 원본 문자열, 거래 서명, 서비스 지갑 주소를 받는다.
2. 받은 JSON 문자열의 UTF-8 SHA-256을 브라우저에서 계산한다.
3. 브라우저가 devnet RPC `getTransaction`을 `jsonParsed`, `confirmed`로 호출해 첫 번째 Memo, 서명 지갑, 거래 시각, 실패 여부를 읽는다.
4. 아래 표를 위에서부터 적용한다. 입항 기록이 있으면 같은 방식으로 따로 판정하고, 그 원본의 `departure_id`와 `departure_sha256`이 이 출항과 같은지도 본다.

| 조건 | 판정 |
|---|---|
| 거래를 읽지 못함, 실패한 거래, Ahoy 형식의 Memo가 아님 | 확인할 수 없음 |
| Memo의 해시나 요트 ID가 원본과 다름 | 불일치 |
| 서비스 지갑 주소를 받지 못함 | 주의: 누가 올렸는지 확인할 수 없음 |
| 서명 지갑이 서비스 지갑이 아님 | 불일치 |
| 거래 시각이 없거나 원본 시각과 5분 넘게 차이 남 | 주의: 내용은 같지만 시각이 맞지 않음 |
| 모두 통과 | 일치 |

이 판정이 보여 주는 것은 원본이 **적힌 시각 무렵에 서비스 지갑으로 올라갔고 그 뒤로 바뀌지 않았다**는 것이다. 거래 시각은 Solana 네트워크가 정하므로 서버나 DB를 다룰 수 있는 사람도 과거 시각으로 만들 수 없다.

증명하지 못하는 것도 있다. 처음부터 사실과 다르게 입력한 기록, 점검을 실제로 했는지는 알 수 없다. 화면의 요트 이름과 선박번호는 별도 DB 필드라 해시에 포함되지 않는다. 서비스 지갑 주소도 서버가 주는 값이라, 그 자체로 독립적인 증거가 되려면 다른 곳에 공개한 주소와 비교해야 한다. 지갑을 바꾸면 예전 지갑으로 올린 기록은 불일치로 나온다. [판정 규칙](../app/static/js/domain/verdict.js) · [검증 화면](../app/static/js/verify.js)

## 8. 공개 범위와 과거 데이터

공개 조회는 선박번호를 아는 누구나 최근 출항 기록의 요트 이름, 선박번호, 시각, 인원과 기록 ID를 조회할 수 있다. `on_chain`은 저장된 서명이 있는지 나타내며 확정 여부를 직접 조회한 값이 아니다. 출항 기록 ID를 알면 공개 API에서 `canonical_json` 전체를 받을 수 있다.

새 출항 원본에는 점검자나 승객 이름을 넣지 않는다. 과거 원본은 생성 당시 내용을 그대로 보존하며, 공개 API가 해당 JSON을 그대로 반환한다. 과거 기록에 점검자 이름이나 승선신고서 파일명 등이 들어 있다면 그 값도 공개될 수 있다. 기존 JSON을 수정하면 기존 체인 해시와 달라지므로 이력 처리 시 기존 검증 관계를 함께 고려해야 한다. 서류 원본은 현재 공개 출항 API에 포함되지 않는다.

요트·서류·출항의 SHA-256은 원본 자체를 올리지 않고 내용 일치 여부를 비교하기 위한 값이다. 체인의 요트 ID는 공개 식별자이며, 해시도 공개 데이터다. 실제 출항 여부나 서류의 진위는 별도로 확인해야 한다.

## 9. 관련 코드와 확인 방법

- DB 스키마, 인덱스, 파일·출항 저장 및 조회는 [app/storage.py](../app/storage.py)에 있다.
- 입력 모델, 인증·공개 경로, 저장 순서, QR 생성은 [app/main.py](../app/main.py)에 있다.
- 토큰 거래는 [chain/solana_token.py](../chain/solana_token.py), Memo와 RPC는 [chain/solana_memo.py](../chain/solana_memo.py), 실패 처리 경계는 [chain/__init__.py](../chain/__init__.py)에 있다.
- 현장 점검 항목은 [checklist.js](../app/static/js/views/checklist.js), 공개 검증은 [verify.js](../app/static/js/verify.js), 판정 규칙은 [verdict.js](../app/static/js/domain/verdict.js)에 있다.
- 자동 테스트는 `python3 -m unittest discover -s tests -v`와 `node --test tests/verdict.test.mjs`로 실행한다. 실제 devnet에서 요트·서류·출항·입항을 확인하는 `chain.devnet_check`는 DB와 체인에 점검 데이터를 생성한다. [체인 안내](../chain/README.md)
