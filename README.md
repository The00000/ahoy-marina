# Ahoy Marina

A yacht registry that records the history of one token per yacht.

## How it works

```mermaid
flowchart TD
    subgraph A["① 요트 등록 + 토큰 발행"]
        A1["POST /yachts<br/>register_yacht()<br/>app/main.py"] --> A2["yachts 테이블에 저장<br/>(SQLite)"]
        A2 --> A3["create_yacht_token(yacht_id)<br/>chain/__init__.py"]
        A3 --> A4["mint_yacht_token()<br/>chain/solana_token.py<br/>토큰 1개 발행 · 추가 발행 금지"]
        A4 --> A5["mint 주소를 DB에 저장"]
    end
    subgraph B["② 서류 업로드 + 해시 기록"]
        B1["POST /yachts/{id}/documents<br/>upload_document()<br/>app/main.py"] --> B2["SHA-256 해시 계산"]
        B2 --> B3["파일 저장 + documents 테이블"]
        B3 --> B4["record_hash(yacht_id, hash)<br/>chain/__init__.py"]
        B4 --> B5["send_memo()<br/>chain/solana_memo.py<br/>Memo: ahoy:v1:yacht_id:hash"]
    end
    A5 --> B1
    A4 -. 트랜잭션 .-> SOL{{"Solana devnet"}}
    B5 -. 트랜잭션 .-> SOL
    KEY["/secrets/solana-devnet.json<br/>지갑 키 (읽기 전용)"] -. 서명 .-> A4
    KEY -. 서명 .-> B5
```

Step-by-step diagrams, a file map and a short Solana glossary (in Korean): [docs/FLOW.md](docs/FLOW.md).

## Run locally

```bash
docker compose up -d
```

Open <http://localhost:8000> and authenticate with the `username:password` stored in `/home/to/ahoy-secrets/basic-auth.txt`. The service binds to loopback only and requires HTTP Basic authentication on every route. The credentials file is mounted read-only at `/secrets/basic-auth.txt`; startup fails if it is missing or invalid. Never commit or print the credentials.

Two accounts, one `username:password` line per file:

| File (in `/home/to/ahoy-secrets/`) | Who | Can use |
|---|---|---|
| `basic-auth.txt` (required) | Marina admin | everything, including `/admin`, yacht registration and document upload |
| `operator-auth.txt` (optional) | Rental company staff | field app `/` and departure checks; `/admin` asks for the admin login, yacht registration and uploads return 403 |

Anyone can use `/check` (look up by vessel number or verify link) and `/verify/{id}` without logging in.

## API

Register a yacht:

```bash
curl -X POST http://localhost:8000/yachts \
  -H 'Content-Type: application/json' \
  -d '{"name":"Sea Star","vessel_number":"BC-204","owner_name":"Example Owner"}'
```

Upload a document (the kind must be `등록증`, `정비`, or `보험`; maximum size 20 MiB):

```bash
curl -X POST http://localhost:8000/yachts/YACHT_ID/documents \
  -F 'kind=등록증' -F 'file=@registration.pdf'
```

Read the yacht record and document hashes/timestamps:

```bash
curl http://localhost:8000/yachts/YACHT_ID
```

## Tests

```bash
python3 -m pip install -r requirements-test.txt
python3 -m unittest discover -s tests -v
```

## Storage

- SQLite database: `/home/to/ahoy-data/app.db` (mounted at `/data/app.db`)
- Uploaded files: `/home/to/ahoy-data/uploads/` (mounted at `/data/uploads/`)
- `/home/to/ahoy-secrets` is mounted read-only at `/secrets`; the application does not expose this directory.

## Structure

- `app/` — FastAPI API and minimal browser UI
- `chain/` — on-chain integration: mints one devnet token per yacht and records each document hash with the Memo program (see `chain/README.md`)
- `docs/FLOW.md` — step-by-step flow diagrams, file map and Solana glossary (Korean)
- `tests/` — API and UI tests (`python3 -m unittest discover -s tests -v`)
- `Dockerfile`, `docker-compose.yml` — container build and local-only runtime
