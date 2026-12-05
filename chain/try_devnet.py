"""Record one test hash on devnet and print the transaction signature.

Usage: python -m chain.try_devnet [--airdrop]
"""

import hashlib
import sys

from chain import solana_memo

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

    digest = hashlib.sha256(b"ahoy-marina devnet test").hexdigest()
    signature = solana_memo.send_memo("test-yacht", digest, rpc=rpc, payer=payer)
    confirmed = rpc.wait_confirmed(signature)
    print(f"signature: {signature}")
    print(f"confirmed: {confirmed}")
    print(f"explorer: {solana_memo.explorer_url(signature)}")
    return 0 if confirmed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
