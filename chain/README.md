# chain/

All on-chain code lives here. `app/` only calls `create_yacht_token`, `record_capacity`, `record_hash` and `service_wallet_address`.

```
register → chain.create_yacht_token → SPL token (supply 1, decimals 0) → mint address (stored in DB)
document, departure, arrival, passenger headcount → app: SHA-256 of the record → chain.record_hash → Memo tx on Solana devnet → signature (stored in DB)
public verify page → chain.service_wallet_address → wallet public key (compared with the transaction signer)
```

- Yacht token: one transaction creates the mint, mints 1 to the service wallet, removes the mint authority (supply stays 1) and adds memo `ahoy:v1:yacht:<yacht_id>:capacity:<number>:<sha256 of the registration data>`. Linking document hashes to the mint comes later.

- Program: SPL Memo (`MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr`); memo text `ahoy:v1:<yacht_id>:<sha256>`, or `ahoy:v1:capacity:<yacht_id>:<number>` when a capacity is changed later
- Network: devnet only (`AHOY_SOLANA_RPC_URL` must contain `devnet` or be local)
- Wallet: `/secrets/solana-devnet.json` (override with `AHOY_SOLANA_KEYPAIR`). Never printed or logged.
- No wallet or chain error → `record_hash` returns `None` and uploads and departures keep working. Departures and arrivals can be resent with `POST /departures/{id}/chain`.

## First run on the server

```bash
# 1. create the wallet (prints only the public key)
docker compose run --rm -v /home/to/ahoy-secrets:/out ahoy-marina python -m chain.keygen /out/solana-devnet.json
# 2. fund the printed wallet at https://faucet.solana.com (Devnet), then start the app
docker compose up -d
# 3. end-to-end check: yacht token, document, departure and arrival memos, public re-hash (PASS/FAIL per step)
docker compose exec ahoy-marina python -m chain.devnet_check
```

Each run leaves a new yacht named `점검용-devnet` (vessel number `CHECK-<time>`) and its records in the DB and on devnet.
