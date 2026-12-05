"""요트 1척 = 토큰 1개 발행 (Solana devnet, 공급량 1, 소수점 0).

트랜잭션 1개 안에 명령 6개를 순서대로 넣습니다 (하나라도 실패하면 전부 취소):
  ① create_account          새 mint 계정(토큰의 "원본 장부") 만들기
  ② _initialize_mint2       그 계정을 토큰 mint 로 설정 (소수점 0, 발행 권한 = 우리 지갑)
  ③ _create_token_account   우리 지갑의 토큰 보관함(ATA) 만들기
  ④ _mint_to                보관함에 토큰 1개 발행
  ⑤ _remove_mint_authority  발행 권한 삭제 → 아무도 더 못 찍음 → 공급량 영원히 1
  ⑥ memo_instruction        "ahoy:v1:yacht:<요트ID>" 메모로 이 토큰이 어느 요트 것인지 표시

지금은 토큰을 서비스 지갑이 보관합니다. 소유주 지갑으로 옮기는 건 다음 단계.
SPL Token 은 Solana 의 표준 토큰 프로그램이라 직접 스마트컨트랙트를 만들 필요가 없습니다.
명령 데이터의 첫 바이트(20, 7, 6)는 SPL Token 프로그램이 정한 명령 번호입니다.
"""

import struct

from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import ID as SYSTEM_PROGRAM_ID
from solders.system_program import CreateAccountParams, create_account
from solders.token.associated import get_associated_token_address
from solders.transaction import Transaction

from chain import solana_memo

# Solana 표준 토큰 프로그램 주소
TOKEN_PROGRAM_ID = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
# "지갑마다 토큰별 보관함 주소를 정해 주는" 표준 프로그램 주소
ASSOCIATED_TOKEN_PROGRAM_ID = Pubkey.from_string("ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL")
# mint 계정 크기(바이트). 이 크기만큼 rent(보관료) 보증금을 넣어야 계정이 유지됨
MINT_ACCOUNT_SIZE = 82


def _initialize_mint2(mint: Pubkey, authority: Pubkey) -> Instruction:
    """② mint 설정 명령. 데이터 = [명령번호 20, 소수점 0, 발행권한 주소(32바이트), 동결권한 없음(0)]"""
    data = bytes([20, 0]) + bytes(authority) + bytes([0])
    return Instruction(TOKEN_PROGRAM_ID, data, [AccountMeta(mint, False, True)])


def _create_token_account(payer: Pubkey, owner: Pubkey, mint: Pubkey) -> Instruction:
    """③ owner 지갑의 이 토큰 전용 보관함(ATA, Associated Token Account) 만들기.

    보관함 주소는 (지갑 주소, mint 주소)로 계산되어 항상 같습니다. 이미 있으면 그냥 통과(Idempotent).
    """
    account = get_associated_token_address(owner, mint)
    return Instruction(
        ASSOCIATED_TOKEN_PROGRAM_ID,
        bytes([1]),  # CreateIdempotent
        [
            AccountMeta(payer, True, True),
            AccountMeta(account, False, True),
            AccountMeta(owner, False, False),
            AccountMeta(mint, False, False),
            AccountMeta(SYSTEM_PROGRAM_ID, False, False),
            AccountMeta(TOKEN_PROGRAM_ID, False, False),
        ],
    )


def _mint_to(mint: Pubkey, destination: Pubkey, authority: Pubkey, amount: int) -> Instruction:
    """④ 토큰 발행 명령. 데이터 = [명령번호 7, 수량(8바이트 little-endian)]"""
    data = bytes([7]) + struct.pack("<Q", amount)  # MintTo = 7
    return Instruction(
        TOKEN_PROGRAM_ID,
        data,
        [
            AccountMeta(mint, False, True),
            AccountMeta(destination, False, True),
            AccountMeta(authority, True, False),
        ],
    )


def _remove_mint_authority(mint: Pubkey, authority: Pubkey) -> Instruction:
    """⑤ 발행 권한 삭제 명령. 데이터 = [명령번호 6, 권한종류 0(발행), 새 권한 없음(0)]"""
    data = bytes([6, 0, 0])  # SetAuthority = 6, MintTokens = 0, new authority = None
    return Instruction(
        TOKEN_PROGRAM_ID,
        data,
        [AccountMeta(mint, False, True), AccountMeta(authority, True, False)],
    )


def yacht_memo(yacht_id: str) -> str:
    """⑥ 토큰 발행 트랜잭션에 남길 메모. 예: ahoy:v1:yacht:3f2a..."""
    return f"{solana_memo.MEMO_PREFIX}:yacht:{yacht_id}"


def build_yacht_token_transaction(
    payer: Keypair, mint: Keypair, yacht_id: str, rent_lamports: int, blockhash: Hash
) -> Transaction:
    """명령 ①~⑥을 담은 트랜잭션을 만들고 서명합니다.

    서명자 2명: payer(우리 지갑, 수수료·보증금 지불) + mint(새로 만든 mint 계정 키 —
    새 계정을 만들 때는 그 계정 주인도 서명해야 함)
    """
    owner = payer.pubkey()
    instructions = [
        create_account(
            CreateAccountParams(
                from_pubkey=owner,
                to_pubkey=mint.pubkey(),
                lamports=rent_lamports,
                space=MINT_ACCOUNT_SIZE,
                owner=TOKEN_PROGRAM_ID,
            )
        ),
        _initialize_mint2(mint.pubkey(), owner),
        _create_token_account(owner, owner, mint.pubkey()),
        _mint_to(mint.pubkey(), get_associated_token_address(owner, mint.pubkey()), owner, 1),
        _remove_mint_authority(mint.pubkey(), owner),
        solana_memo.memo_instruction(payer, yacht_memo(yacht_id)),
    ]
    message = Message.new_with_blockhash(instructions, owner, blockhash)
    return Transaction([payer, mint], message, blockhash)


def mint_yacht_token(
    yacht_id: str, rpc: solana_memo.SolanaRpc | None = None, payer: Keypair | None = None
) -> tuple[str, str]:
    """요트 토큰을 발행합니다. 출력: (mint 주소, 트랜잭션 서명)

    순서: 지갑 읽기 → 새 mint 키 생성 → rent 보증금 조회 → blockhash 받기
          → 트랜잭션 만들기·서명 → 보내기
    호출하는 곳: chain/__init__.py create_yacht_token, chain/try_devnet.py
    mint 키는 이 트랜잭션 서명에만 쓰고 버립니다 (발행 권한을 지웠으니 더 쓸 일이 없음).
    """
    payer = payer or solana_memo.load_keypair(solana_memo.keypair_path())
    rpc = rpc or solana_memo.SolanaRpc(solana_memo.rpc_url())
    mint = Keypair()
    rent = rpc.call("getMinimumBalanceForRentExemption", [MINT_ACCOUNT_SIZE])
    transaction = build_yacht_token_transaction(
        payer, mint, yacht_id, rent, rpc.latest_blockhash()
    )
    signature = rpc.send_transaction(transaction)
    return str(mint.pubkey()), signature
