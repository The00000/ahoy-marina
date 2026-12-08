/** Solana devnet 공개 RPC 에서 거래를 직접 읽습니다. 공개 확인(verify.js)과 관리자 위변조 확인(chainLog.js)이 씁니다. */

// shortcut: devnet 공개 RPC 고정, 메인넷으로 옮기면 서버가 아닌 공개 RPC 주소를 설정으로 받기.
const RPC_URL = "https://api.devnet.solana.com";
const MEMO_PROGRAM_ID = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr";

async function rpc(method, params) {
  const response = await fetch(RPC_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  return (await response.json()).result;
}

/**
 * 지갑이 남긴 거래 목록 ``[{ signature, memo, blockTime }]``. 읽지 못하면 null.
 * shortcut: 최근 1000건만 봅니다. 기록이 더 많아지면 ``before`` 로 이어 읽기.
 */
export async function readWalletMemos(wallet) {
  try {
    const result = await rpc("getSignaturesForAddress", [wallet, { limit: 1000, commitment: "confirmed" }]);
    // 목록의 메모는 "[길이] 내용" 모양으로 와요.
    return result.filter((tx) => !tx.err && tx.memo).map((tx) => ({
      signature: tx.signature,
      memo: tx.memo.replace(/^\[\d+\] /, ""),
      blockTime: tx.blockTime ? new Date(tx.blockTime * 1000) : null,
    }));
  } catch {
    return null;
  }
}

/** devnet 에서 거래를 직접 읽습니다. 아직 없거나 읽지 못하면 null (불일치로 보이면 안 돼요). */
export async function readChain(signature) {
  try {
    const tx = await rpc("getTransaction", [signature, { encoding: "jsonParsed", commitment: "confirmed", maxSupportedTransactionVersion: 0 }]);
    if (!tx) return null;
    const { instructions, accountKeys } = tx.transaction.message;
    return {
      failed: Boolean(tx.meta?.err),
      memo: instructions.find((ix) => ix.programId === MEMO_PROGRAM_ID)?.parsed,
      signers: accountKeys.filter((key) => key.signer).map((key) => key.pubkey),
      blockTime: tx.blockTime ? new Date(tx.blockTime * 1000) : null,
    };
  } catch {
    return null;
  }
}
