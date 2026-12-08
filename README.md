# Ahoy Marina

A yacht registry that records the history of one token per yacht.

## How it works

```mermaid
flowchart TD
    subgraph A["① 요트 등록 + 토큰 발행"]
        A1["POST /yachts<br/>register_yacht()<br/>app/main.py"] --> A2["yachts 테이블에 저장<br/>(SQLite)"]
        A2 --> A3["create_yacht_token(yacht_id, 정원, hash)<br/>chain/__init__.py"]
        A3 --> A4["mint_yacht_token()<br/>chain/solana_token.py<br/>토큰 1개 발행 · 추가 발행 금지<br/>Memo: 정원 + 등록 정보 지문"]
        A4 --> A5["mint 주소를 DB에 저장"]
    end
    subgraph B["② 서류 업로드 + 해시 기록"]
        B1["POST /yachts/{id}/documents<br/>upload_document()<br/>app/main.py"] --> B2["파일 지문 + 기록 지문 계산<br/>(SHA-256)"]
        B2 --> B3["파일 저장 + documents 테이블"]
        B3 --> B4["record_hash(yacht_id, hash)<br/>chain/__init__.py"]
        B4 --> B5["send_memo()<br/>chain/solana_memo.py<br/>Memo: ahoy:v1:yacht_id:기록 지문"]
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

Anyone can use `/check` (look up by vessel number or verify link) and `/verify/{id}` without logging in. Passengers open `/board/{token}` from the QR on the yacht page in `/admin`, meant to be printed and fixed to the yacht, and record how many people are in their party. If passengers report more people than the company did, the record shows that the headcount needs checking.

## API

Register a yacht:

```bash
curl -X POST http://localhost:8000/yachts \
  -H 'Content-Type: application/json' \
  -d '{"name":"Sea Star","vessel_number":"BC-204","owner_name":"Example Owner","capacity":10}'
```

`capacity` is the maximum number of people on board, crew included (1-200). The transaction that mints the yacht token also records it in a readable memo with the hash of the registration data, `ahoy:v1:yacht:<yacht_id>:capacity:10:<sha256>`. A vessel number that is already registered returns 409.

Upload a document (the kind must be `등록증`, `정비`, or `보험`; maximum size 10 MiB):

```bash
curl -X POST http://localhost:8000/yachts/YACHT_ID/documents \
  -F 'kind=등록증' -F 'file=@registration.pdf'
```

Read the yacht record and document hashes/timestamps:

```bash
curl http://localhost:8000/yachts/YACHT_ID
```

Other writes:

| Request | Who | What |
|---|---|---|
| `PATCH /yachts/{id}` with `{"capacity":10}` | admin | set or change the capacity and write it on chain; saving the same number sends it again |
| `POST /public/boarding/{token}` with `{"people":3}` | passengers, no login | record how many people are in their party, from the QR on the yacht; once per browser and departure, only while at sea |
| `DELETE /public/boarding/{token}` | same browser | cancel that headcount; the cancellation is kept as another record |
| `POST /yachts/{id}/departures` | admin, operator | save a departure check; rejected if over capacity, without a capacity, or already at sea. `passenger_count` includes `crew_count` |
| `POST /departures/{id}/arrival` | admin, operator | record the arrival, once per departure |
| `POST /departures/{id}/chain` | admin, operator | resend a departure or arrival hash that did not reach Solana |

Table columns, record formats and verification rules (in Korean): [docs/DATABASE_AND_BLOCKCHAIN.md](docs/DATABASE_AND_BLOCKCHAIN.md).

## Upgrading an existing server

Back up `/home/to/ahoy-data/app.db` first. New tables and columns are added at startup and existing rows keep their values. Yachts registered before capacities existed cannot depart until an admin enters the capacity on the yacht page in `/admin`. Capacities saved before they were written on chain go on chain when an admin presses save there.

## Tests

```bash
python3 -m pip install -r requirements-test.txt
python3 -m unittest discover -s tests -v
node --test tests/verdict.test.mjs
```

## Storage

- SQLite database: `/home/to/ahoy-data/app.db` (mounted at `/data/app.db`)
- Uploaded files: `/home/to/ahoy-data/uploads/` (mounted at `/data/uploads/`)
- `/home/to/ahoy-secrets` is mounted read-only at `/secrets`; the application does not expose this directory.
- Passengers leave only a headcount. No names or phone numbers are collected.

## Structure

- `app/` — FastAPI API and minimal browser UI
- `chain/` — on-chain integration: mints one devnet token per yacht and records document, departure and arrival hashes with the Memo program (see `chain/README.md`)
- `docs/FLOW.md` — step-by-step flow diagrams, file map and Solana glossary (Korean)
- `tests/` — API and UI tests (`python3 -m unittest discover -s tests -v`)
- `Dockerfile`, `docker-compose.yml` — container build and local-only runtime
