# Ahoy Marina

A yacht registry that records the history of one token per yacht.

## Run locally

```bash
docker compose up -d
```

Open <http://localhost:8000> and authenticate with the `username:password` stored in `/home/to/ahoy-secrets/basic-auth.txt`. The service binds to loopback only and requires HTTP Basic authentication on every route. The credentials file is mounted read-only at `/secrets/basic-auth.txt`; startup fails if it is missing or invalid. Never commit or print the credentials.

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
- `tests/` — API and UI tests (`python3 -m unittest discover -s tests -v`)
- `Dockerfile`, `docker-compose.yml` — container build and local-only runtime
