# chain/

All on-chain code lives here. `app/` only calls `record_hash(yacht_id, hash)`.

```
upload → app: SHA-256 → chain.record_hash → Memo tx on Solana devnet → signature
```

- Program: SPL Memo (`MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr`); memo text `ahoy:v1:<yacht_id>:<sha256>`
- Network: devnet only (`AHOY_SOLANA_RPC_URL` must contain `devnet` or be local)
- Wallet: `/secrets/solana-devnet.json` (override with `AHOY_SOLANA_KEYPAIR`). Never printed or logged.
- No wallet or chain error → `record_hash` returns `None` and uploads keep working.

## First run on the server

```bash
# 1. create the wallet (prints only the public key)
docker compose run --rm -v /home/to/ahoy-secrets:/out ahoy-marina python -m chain.keygen /out/solana-devnet.json
# 2. fund it and record one test hash (prints the signature and an explorer link)
docker compose run --rm ahoy-marina python -m chain.try_devnet --airdrop
```

If the airdrop is rate limited, fund the printed wallet at https://faucet.solana.com and rerun without `--airdrop`.
