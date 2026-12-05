"""devnet 동작 확인용 스크립트: 테스트 해시 1건 기록 + 테스트 요트 토큰 1개 발행.

웹 앱과 별개로, 서버에서 손으로 한 번 돌려 체인 연결이 되는지 확인할 때 씁니다.

Usage: python -m chain.try_devnet [--airdrop]
"""

import hashlib
import sys

from chain import solana_memo, solana_token

LAMPORTS_PER_SOL = 1_000_000_000


def main(argv: list[str]) -> int:
    """지갑 확인 → (선택) 무료 SOL 받기 → 잔액 확인 → Memo 기록 → 토큰 발행, 결과를 출력."""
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
    if not confirmed:
        return 1

    mint, mint_signature = solana_token.mint_yacht_token("test-yacht", rpc=rpc, payer=payer)
    minted = rpc.wait_confirmed(mint_signature)
    print(f"yacht token mint: {mint}")
    print(f"confirmed: {minted}")
    print(f"explorer: https://explorer.solana.com/address/{mint}?cluster=devnet")
    return 0 if minted else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
