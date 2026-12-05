"""Create a devnet wallet file. Prints only the public key.

Usage: python -m chain.keygen /path/to/solana-devnet.json
"""

import json
import os
import sys

from solders.keypair import Keypair


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m chain.keygen PATH", file=sys.stderr)
        return 2
    path = argv[1]
    keypair = Keypair()
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(list(bytes(keypair)), handle)
    print(f"public key: {keypair.pubkey()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
