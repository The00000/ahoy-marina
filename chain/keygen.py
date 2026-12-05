"""서비스 지갑 파일을 새로 만듭니다. 화면에는 공개키(지갑 주소)만 출력합니다.

사용법 (서버에서 1번만): python -m chain.keygen /path/to/solana-devnet.json
"""

import json
import os
import sys

from solders.keypair import Keypair


def main(argv: list[str]) -> int:
    """새 지갑 키를 만들어 파일에 저장하고 공개키(지갑 주소)를 출력합니다.

    파일은 본인만 읽을 수 있게(0600) 만들며, 기존 파일은 절대 덮어쓰지 않습니다.

    Args:
        argv: ``sys.argv`` 형식의 목록. ``argv[1]`` 이 저장할 파일 경로입니다.

    Returns:
        종료 코드. 성공 0, 인자 개수가 틀리면 2.

    Raises:
        FileExistsError: 해당 경로에 파일이 이미 있는 경우.
    """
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
