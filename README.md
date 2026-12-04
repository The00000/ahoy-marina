# Ahoy Marina records the history of one token per yacht.

## Run

```bash
docker compose up -d
```

## Structure

- `app/` — FastAPI application
- `chain/` — isolated on-chain logic (currently a placeholder)
- `Dockerfile`, `docker-compose.yml` — container build and runtime
- `/home/to/ahoy-data` — persistent application data, mounted at `/data`
- `/home/to/ahoy-secrets` — private files, mounted read-only at `/secrets`
