"""Mint one test yacht token, then record one test hash linked to it, on devnet.

Usage: python -m chain.try_devnet [--airdrop]
"""

import hashlib
import sys

from chain import solana_memo, solana_token

LAMPORTS_PER_SOL = 1_000_000_000


def main(argv: list[str]) -> int:
    payer = solana_memo.load_keypair(solana_memo.keypair_path())
    rpc = solana_memo.SolanaRpc(solana_memo.rpc_url())
    print(f"wallet: {payer.pubkey()}")

    if "--airdrop" in argv:
        try:
            airdrop = rpc.request_airdrop(payer.pubkey(), LAMPORTS_PER_SOL)
            rpc.wait_confirmed(airdrop)
        except Exception as error:  # the public faucet is often rate limited
            print(f"airdrop failed ({type(error).__name__}); "
                  "fund the wallet at https://faucet.solana.com", file=sys.stderr)
    balance = rpc.balance(payer.pubkey())
    print(f"balance: {balance / LAMPORTS_PER_SOL} SOL")
    if balance == 0:
        print("wallet is empty: rerun with --airdrop or use https://faucet.solana.com",
              file=sys.stderr)
        return 1

    mint, mint_signature = solana_token.mint_yacht_token("test-yacht", rpc=rpc, payer=payer)
    minted = rpc.wait_confirmed(mint_signature)
    print(f"yacht token mint: {mint}")
    print(f"confirmed: {minted}")
    print(f"explorer: https://explorer.solana.com/address/{mint}?cluster=devnet")
    if not minted:
        return 1

    digest = hashlib.sha256(b"ahoy-marina devnet test").hexdigest()
    signature = solana_memo.send_memo(mint, digest, rpc=rpc, payer=payer)
    confirmed = rpc.wait_confirmed(signature)
    print(f"document memo: {solana_memo.memo_text(mint, digest)}")
    print(f"signature: {signature}")
    print(f"confirmed: {confirmed}")
    print(f"explorer: {solana_memo.explorer_url(signature)}")
    return 0 if confirmed else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv))
