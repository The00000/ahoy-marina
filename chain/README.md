# chain/

All on-chain code lives here. `app/` only calls `record_hash(yacht_id, hash)`.

```
register → chain.create_yacht_token → SPL token (supply 1, decimals 0) → mint address (stored in DB)
upload   → app: SHA-256 → chain.record_hash → Memo tx on Solana devnet → signature
```

- Yacht token: one transaction creates the mint, mints 1 to the service wallet, removes the mint authority (supply stays 1) and adds memo `ahoy:v1:yacht:<yacht_id>`. Linking document hashes to the mint comes later.

- Program: SPL Memo (`MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr`); memo text `ahoy:v1:<yacht_id>:<sha256>`
- Network: devnet only (`AHOY_SOLANA_RPC_URL` must contain `devnet` or be local)
- Wallet: `/secrets/solana-devnet.json` (override with `AHOY_SOLANA_KEYPAIR`). Never printed or logged.
- No wallet or chain error → `record_hash` returns `None` and uploads keep working.

## First run on the server

```bash
# 1. create the wallet (prints only the public key)
docker compose run --rm -v /home/to/ahoy-secrets:/out ahoy-marina python -m chain.keygen /out/solana-devnet.json
# 2. fund the printed wallet at https://faucet.solana.com (Devnet), then start the app
docker compose up -d
# 3. end-to-end check: yacht token, document memo, departure memo, public re-hash (PASS/FAIL per step)
docker compose exec ahoy-marina python -m chain.devnet_check
```

The check leaves one yacht named `점검용-devnet` and its records in the DB and on devnet.
