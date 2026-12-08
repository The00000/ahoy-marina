/**
 * 공개 확인 판정. 화면과 떼어 두어 규칙만 따로 테스트합니다 (``tests/verdict.test.mjs``).
 *
 * 해시가 같다는 것은 "올린 뒤 안 바뀌었다"는 뜻일 뿐이라, 체인 시각과 서명 지갑까지 맞아야 초록입니다.
 * 체인 시각은 지갑 주인도 과거로 돌릴 수 없어서, 사고 뒤에 만든 기록은 여기서 드러납니다.
 */

const MEMO_PATTERN = /^ahoy:v1:([^:]+):([0-9a-f]{64})$/;
/** 전송 지연과 시계 오차를 넉넉히 본 허용 범위 */
const TOLERANCE_MS = 5 * 60 * 1000;

/** Memo 에서 요트 ID 와 해시를 꺼냅니다. Ahoy 기록이 아니면 null. */
export function parseMemo(memo) {
  const match = typeof memo === "string" ? memo.match(MEMO_PATTERN) : null;
  return match && { yachtId: match[1], hash: match[2] };
}

/**
 * 체인에는 있는데 DB 에는 없는 이 요트의 기록(지운 기록)을 찾습니다.
 * 거래 번호와 해시 중 하나라도 DB 에 있으면 지운 것이 아니에요(내용을 바꾼 기록은 줄마다 따로 비교해요).
 */
export function missingFromDb(transactions, { id, documents, departures, passenger_counts: counts }) {
  const known = new Set([
    ...documents.flatMap((doc) => [doc.tx_signature, doc.record_sha256, doc.sha256]),
    ...departures.flatMap((dep) => [dep.tx_signature, dep.sha256, dep.arrival_tx_signature, dep.arrival_sha256]),
    ...counts.flatMap((count) => [count.tx_signature, count.sha256]),
  ]);
  return transactions.filter(({ signature, memo }) => {
    const record = parseMemo(memo);
    return record?.yachtId === id && !known.has(signature) && !known.has(record.hash);
  });
}

/** 밀리초를 ``3시간 12분`` 처럼 큰 단위 두 개로 적습니다. */
export function formatElapsed(ms) {
  const minutes = Math.max(0, Math.floor(ms / 60000));
  const units = [[Math.floor(minutes / 1440), "일"], [Math.floor(minutes / 60) % 24, "시간"], [minutes % 60, "분"]];
  const from = units.findIndex(([value]) => value > 0);
  if (from < 0) return "0분";
  return units.slice(from, from + 2).filter(([value]) => value > 0).map(([value, unit]) => `${value}${unit}`).join(" ");
}

/**
 * @param {object} input
 * @param {{ failed: boolean, memo?: string, signers: string[], blockTime: Date|null }|null} input.chain 체인에서 읽은 거래
 * @param {string} input.hash 이 기기에서 계산한 해시
 * @param {string} input.yachtId 원본에 적힌 요트 ID
 * @param {string} input.recordedAt 원본에 적힌 시각
 * @param {string|null} input.serviceWallet Ahoy Marina 지갑 주소
 * @returns {{ kind: "match"|"caution"|"mismatch"|"unknown", text: string }}
 */
export function judge({ chain, hash, yachtId, recordedAt, serviceWallet }) {
  if (!chain) return { kind: "unknown", text: "공개 기록을 읽지 못해 아직 판정할 수 없어요" };
  const recorded = parseMemo(chain.memo);
  if (chain.failed || !recorded) return { kind: "unknown", text: "공개 기록에 Ahoy Marina 기록이 없어 확인할 수 없어요" };
  if (recorded.hash !== hash || recorded.yachtId !== yachtId) {
    return { kind: "mismatch", text: "일치하지 않아요. 저장한 뒤 내용이 바뀌었어요" };
  }
  if (!serviceWallet) return { kind: "caution", text: "내용은 같지만 누가 올렸는지 확인할 수 없어요" };
  if (!chain.signers.includes(serviceWallet)) {
    return { kind: "mismatch", text: "Ahoy Marina가 올린 기록이 아니에요" };
  }
  const delay = chain.blockTime ? chain.blockTime.getTime() - new Date(recordedAt).getTime() : NaN;
  if (Number.isNaN(delay)) return { kind: "caution", text: "내용은 같지만 언제 남겼는지 확인할 수 없어요" };
  if (delay > TOLERANCE_MS) {
    return { kind: "caution", text: `내용은 같지만 적힌 시각보다 ${formatElapsed(delay)} 뒤에 남긴 기록이에요` };
  }
  if (delay < -TOLERANCE_MS) return { kind: "caution", text: "내용은 같지만 적힌 시각과 남긴 시각이 맞지 않아요" };
  return { kind: "match", text: "일치해요. 그때 남긴 기록이고, 그 뒤로 바뀌지 않았어요" };
}

/**
 * 승객들이 직접 남긴 인원이 업체가 적은 승객 수보다 많은지. 안 남긴 승객도 있어서 적은 것은 정상입니다.
 * 선원 수를 따로 적지 않던 예전 기록은 승선 인원 전체와 비교해요.
 *
 * @param {{ passenger_count: number, crew_count?: number|null }} record
 * @param {number} reported
 */
export function needsHeadcountCheck(record, reported) {
  return reported > record.passenger_count - (record.crew_count || 0);
}
