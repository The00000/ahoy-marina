# Ahoy Marina 동작 흐름

> 요트 등록 → 토큰 발행 → 서류 업로드 → 해시 계산 → Memo 기록
> README.md 의 Mermaid 그림과 같은 내용입니다. 함수 이름 옆 경로가 실제 코드 위치예요.

## 0. 전체 그림

```
 ┌──────────── 서버 alpha (Docker) ─────────────────────────────────────────┐
 │                                                                          │
 │  브라우저 ──HTTPS──▶ Cloudflare Tunnel ──▶ 컨테이너 :8000                 │
 │                                            │                             │
 │                     ┌──────────────────────┴───────────────┐             │
 │                     │ app/main.py  (FastAPI)               │             │
 │                     │  - Basic 로그인 검사                  │             │
 │                     │  - 요트/서류 API                      │             │
 │                     └───────┬───────────────┬──────────────┘             │
 │                             │               │ create_yacht_token()       │
 │                 SQLite + 파일│               │ record_hash()              │
 │                             ▼               ▼                            │
 │        /data (= /home/to/ahoy-data)    chain/  ──── 지갑 키 읽기 ──▶ /secrets │
 │          app.db, uploads/                   │        (= /home/to/ahoy-secrets, 읽기 전용)
 └─────────────────────────────────────────────┼────────────────────────────┘
                                               │ JSON-RPC (HTTPS)
                                               ▼
                                   Solana devnet (api.devnet.solana.com)
                                    - SPL Token 프로그램 (요트 토큰)
                                    - Memo 프로그램     (서류 해시)
```

규칙: `app/` 은 `chain/` 의 **함수 2개만** 압니다. 블록체인 세부사항은 전부 `chain/` 안에 있어요.

## 1. 요트 등록 → 토큰 발행

```
브라우저 "등록" 클릭
   │  POST /yachts  {"name","vessel_number","owner_name"}
   ▼
register_yacht()                         app/main.py
   ├─ ① yacht_id = uuid4 (랜덤 32자)
   ├─ ② storage.insert_yacht()           app/storage.py   INSERT yachts (DB)
   ├─ ③ create_yacht_token(yacht_id)     chain/__init__.py
   │       ├─ 지갑 파일 없음? → None (끝)
   │       └─ mint_yacht_token(yacht_id) chain/solana_token.py
   │             ├─ load_keypair()       chain/solana_memo.py   지갑 읽기
   │             ├─ Keypair()            새 mint 키
   │             ├─ getMinimumBalanceForRentExemption  보증금 조회
   │             ├─ latest_blockhash()
   │             ├─ build_yacht_token_transaction()
   │             │     ┌─ 트랜잭션 1개 (전부 성공 or 전부 취소) ─┐
   │             │     │ ① create_account        mint 계정 생성 │
   │             │     │ ② _initialize_mint2     소수점 0       │
   │             │     │ ③ _create_token_account 보관함(ATA)    │
   │             │     │ ④ _mint_to              1개 발행       │
   │             │     │ ⑤ _remove_mint_authority 추가 발행 금지 │
   │             │     │ ⑥ memo "ahoy:v1:yacht:<yacht_id>"      │
   │             │     └────────────────────────────────────────┘
   │             └─ send_transaction()   → (mint 주소, 서명)
   ├─ ④ 성공 시 storage.set_mint_address()  app/storage.py
   ▼
응답 {id, ..., mint_address}   (실패하면 mint_address = null, 등록은 성공)
```

## 2. 서류 업로드 → 해시 → Memo 기록

```
브라우저 "서류 업로드"
   │  POST /yachts/{yacht_id}/documents  (kind, file)
   ▼
upload_document()                        app/main.py
   ├─ ① 종류(등록증/정비/보험)·요트 존재 확인
   ├─ ② 파일 읽기 (10MiB 넘으면 413)
   ├─ ③ digest = SHA-256(파일)  → 64자 지문
   ├─ ④ storage.save_document()          app/storage.py
   │       uploads/<문서ID>.upload 저장 + INSERT documents (실패하면 파일 삭제)
   ├─ ⑤ record_hash(yacht_id, digest)    chain/__init__.py
   │       ├─ 지갑 파일 없음? → None
   │       └─ send_memo(yacht_id, digest) chain/solana_memo.py
   │             ├─ load_keypair()
   │             ├─ latest_blockhash()
   │             ├─ build_memo_transaction()  memo "ahoy:v1:<yacht_id>:<digest>"
   │             └─ send_transaction()   → 서명
   ▼
응답 {id, kind, sha256, created_at}   (서명은 아직 DB에 저장 안 함)
```

## 3. 조회

```
GET /yachts/{yacht_id} → yacht_history()   app/main.py
   → storage.find_yacht_history()          app/storage.py
   → {요트 정보, mint_address, documents:[{kind, sha256, created_at}]}
   → 관리자 사이트(app/admin.html, admin.js 요트 상세)가 토큰 주소를 Explorer 링크로 표시
```

## 4. 위변조 확인 원리

```
나중에 받은 파일 ──SHA-256──▶ 해시 A
체인의 Memo 기록  ─────────▶ 해시 B   (기록 시각도 체인에 남음)
A == B → 그때 그 파일 그대로 ✅      A != B → 바뀐 파일 ❌
```
파일은 체인에 올리지 않고 해시만 올립니다 (개인정보·비용).

## 5. 파일 지도

| 파일 | 역할 | 주요 함수 |
|---|---|---|
| `app/main.py` | HTTP API (검사, 상태 코드, 처리 순서) | `create_app`, `register_yacht`, `upload_document`, `yacht_history` |
| `app/storage.py` | SQLite DB, 업로드 파일 | `initialize_storage`, `insert_yacht`, `save_document`, `find_yacht_history` |
| `app/auth.py` | HTTP Basic 인증 | `load_basic_auth`, `is_authorized` |
| `app/index.html` | 대여업체 현장 앱 (요트 선택 → 안전 체크 → 기록 확인·QR), 업체·관리자 계정 | `app.js` |
| `app/admin.html` | 마리나 관리자 사이트 (요트 목록 → 요트별 토큰·서류·출항 기록), 관리자 계정만 | `admin.js` |
| `app/check.html` | 공개 조회 (로그인 없음, 선박번호·확인 링크로 찾기) | `check.js` |
| `app/verify.html` | 공개 확인 페이지 (로그인 없음, 브라우저가 해시 계산·체인 조회) | `verify.js` |
| `chain/__init__.py` | app ↔ chain 입구 | `create_yacht_token`, `record_hash`, `read_recorded_hash` |
| `chain/solana_token.py` | 요트 토큰 발행 | `mint_yacht_token`, `build_yacht_token_transaction` |
| `chain/solana_memo.py` | 지갑, RPC, Memo | `load_keypair`, `SolanaRpc`, `send_memo`, `read_memo` |
| `chain/keygen.py` | 지갑 파일 만들기 (1번만) | `main` |
| `chain/devnet_check.py` | 실행 중인 서버로 devnet 쓰기·읽기 점검 | `main` |

## 6. Solana 용어 짧은 풀이

| 용어 | 한 줄 풀이 | 이 프로젝트에서 |
|---|---|---|
| **devnet** | 테스트용 Solana 네트워크. SOL 에 돈 가치 없음 | 지금은 devnet 만 씀 (`rpc_url`이 다른 곳 거부) |
| **지갑 키 (Keypair)** | 공개키(=주소, 공개해도 됨) + 비밀키(=도장, 절대 비공개) 묶음 | `/secrets/solana-devnet.json`, `keygen.py`가 만듦 |
| **SOL / lamport** | Solana 화폐. 1 SOL = 1,000,000,000 lamport | 수수료·보증금으로 아주 조금 씀 |
| **rent (보증금)** | 계정을 체인에 유지하려고 넣어 두는 SOL | mint 계정 82바이트분 |
| **트랜잭션** | 체인에 보내는 요청 묶음. 안의 명령이 전부 성공하거나 전부 취소 | 토큰 발행 1개, Memo 기록 1개 |
| **signature (서명)** | 트랜잭션의 고유 ID. Explorer 에서 이걸로 검색 | `send_transaction()` 반환값 |
| **blockhash** | 최근 블록 번호표. 트랜잭션은 이걸 넣고 1~2분 안에 보내야 유효 | `latest_blockhash()` |
| **program** | 체인에 올라간 프로그램(스마트컨트랙트) | 이미 있는 SPL Token·Memo 를 씀 (직접 배포 X) |
| **Memo** | 트랜잭션에 글자를 남겨 주는 공용 프로그램 | `ahoy:v1:<yacht_id>:<sha256>` |
| **SPL Token** | Solana 표준 토큰 프로그램 | 요트 토큰 |
| **mint** | 토큰 종류 하나의 "원본 장부". mint 주소 = 그 토큰의 고유 ID | 요트 1척 = mint 1개, 공급량 1 |
| **mint authority** | 토큰을 더 찍을 수 있는 권한 | 1개 찍고 바로 삭제 → 영원히 1개 |
| **ATA (보관함)** | 지갑이 특정 토큰을 담아 두는 계정 | 지금은 서비스 지갑 보관함에 있음 |
| **Explorer** | 체인 기록을 보는 웹사이트 | `explorer.solana.com/...?cluster=devnet` |
