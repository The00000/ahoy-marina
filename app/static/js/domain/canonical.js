/**
 * 브라우저 SHA-256 계산(공개 확인 페이지의 원본 재계산)과 해시·탐색기 표기 도우미.
 */

/**
 * 임의의 바이트 배열 또는 UTF-8 문자열의 SHA-256 해시(소문자 64자리 hex)를 계산합니다.
 *
 * @param {string|ArrayBuffer|Uint8Array} input - 해시할 원본 데이터
 * @returns {Promise<string>} 64자리 16진수 SHA-256
 */
export async function sha256Hex(input) {
  const bytes = typeof input === "string"
    ? new TextEncoder().encode(input)
    : input instanceof Uint8Array
      ? input
      : new Uint8Array(input);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/**
 * 해시를 축약 표기(예: ``9f3a…c21``)로 줄여 보여줍니다.
 *
 * @param {string} hex
 * @returns {string}
 */
export function shortHash(hex) {
  if (!hex || hex.length < 12) return hex || "-";
  return `${hex.slice(0, 6)}…${hex.slice(-4)}`;
}

/**
 * Solana Explorer 트랜잭션 URL을 생성합니다.
 *
 * @param {string|null} txSignature
 * @returns {string|null}
 */
export function explorerTxUrl(txSignature) {
  if (!txSignature) return null;
  return `https://explorer.solana.com/tx/${encodeURIComponent(txSignature)}?cluster=devnet`;
}
