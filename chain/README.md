# chain/

All on-chain code lives here. `app/` only calls `record_hash(yacht_id, hash)`.

```
register → chain.create_yacht_token → SPL token (supply 1, decimals 0) → mint address (stored in DB)
upload   → app: SHA-256 → chain.record_hash(mint) → Memo tx on Solana devnet → signature (stored in DB)
```

- Yacht token: one transaction creates the mint, mints 1 to the service wallet, removes the mint authority (supply stays 1) and adds memo `ahoy:v1:yacht:<yacht_id>`. Document memos point at this mint.

- Program: SPL Memo (`MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr`); memo text `ahoy:v1:<mint>:<sha256>` (the yacht token's mint; falls back to the yacht id if the yacht has no token)
- Network: devnet only (`AHOY_SOLANA_RPC_URL` must contain `devnet` or be local)
- Wallet: `/secrets/solana-devnet.json` (override with `AHOY_SOLANA_KEYPAIR`). Never printed or logged.
- No wallet or chain error → `record_hash` returns `None` and uploads keep working.

## First run on the server

```bash
# 1. create the wallet (prints only the public key)
docker compose run --rm -v /home/to/ahoy-secrets:/out ahoy-marina python -m chain.keygen /out/solana-devnet.json
# 2. fund it, record one test hash and mint one test yacht token (prints signatures and explorer links)
docker compose run --rm ahoy-marina python -m chain.try_devnet --airdrop
```

If the airdrop is rate limited, fund the printed wallet at https://faucet.solana.com and rerun without `--airdrop`.
