"""Mint one SPL token per yacht on Solana devnet (supply 1, decimals 0).

One transaction: create mint → init mint → create token account → mint 1 →
remove mint authority (supply fixed at 1) → memo linking the yacht id.
The token is held by the service wallet for now.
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

TOKEN_PROGRAM_ID = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
ASSOCIATED_TOKEN_PROGRAM_ID = Pubkey.from_string("ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL")
MINT_ACCOUNT_SIZE = 82


def _initialize_mint2(mint: Pubkey, authority: Pubkey) -> Instruction:
    # InitializeMint2 = 20: decimals, mint authority, no freeze authority
    data = bytes([20, 0]) + bytes(authority) + bytes([0])
    return Instruction(TOKEN_PROGRAM_ID, data, [AccountMeta(mint, False, True)])


def _create_token_account(payer: Pubkey, owner: Pubkey, mint: Pubkey) -> Instruction:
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
    data = bytes([6, 0, 0])  # SetAuthority = 6, MintTokens = 0, new authority = None
    return Instruction(
        TOKEN_PROGRAM_ID,
        data,
        [AccountMeta(mint, False, True), AccountMeta(authority, True, False)],
    )


def yacht_memo(yacht_id: str) -> str:
    return f"{solana_memo.MEMO_PREFIX}:yacht:{yacht_id}"


def build_yacht_token_transaction(
    payer: Keypair, mint: Keypair, yacht_id: str, rent_lamports: int, blockhash: Hash
) -> Transaction:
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
    """Send the mint transaction. Returns (mint address, signature)."""
    payer = payer or solana_memo.load_keypair(solana_memo.keypair_path())
    rpc = rpc or solana_memo.SolanaRpc(solana_memo.rpc_url())
    mint = Keypair()
    rent = rpc.call("getMinimumBalanceForRentExemption", [MINT_ACCOUNT_SIZE])
    transaction = build_yacht_token_transaction(
        payer, mint, yacht_id, rent, rpc.latest_blockhash()
    )
    signature = rpc.send_transaction(transaction)
    return str(mint.pubkey()), signature
