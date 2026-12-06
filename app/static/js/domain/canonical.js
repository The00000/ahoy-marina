/**
 * 체크리스트 원본 정규화(Canonical JSON) 및 브라우저 내 SHA-256 계산.
 *
 * 백엔드의 ``chain.record_hash(yacht_id, sha256)`` 규격과 동일하게
 * ``ahoy:v1:<yacht_id>:<sha256>`` 메모 문자열 생성 및 원본 대조에 사용합니다.
 */

/**
 * 객체의 키를 알파벳 순으로 재귀 정렬해 일관된 JSON 문자열을 만듭니다.
 *
 * @param {unknown} value - 직렬화할 값
 * @returns {string} 공백 없는 정규화 JSON 문자열
 */
export function canonicalizeJson(value) {
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalizeJson(item)).join(",")}]`;
  }
  if (value !== null && typeof value === "object") {
    const keys = Object.keys(value).sort();
    const entries = keys.map((key) => `${JSON.stringify(key)}:${canonicalizeJson(value[key])}`);
    return `{${entries.join(",")}}`;
  }
  return JSON.stringify(value);
}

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
 * 브라우저 ``File`` 객체의 SHA-256을 계산합니다.
 *
 * @param {File} file - 첨부 또는 대조용 파일
 * @returns {Promise<string>} 64자리 16진수 SHA-256
 */
export async function hashFile(file) {
  const buffer = await file.arrayBuffer();
  return sha256Hex(buffer);
}

/**
 * 출항 체크리스트의 박제 대상 원본 객체를 구성합니다.
 *
 * @param {object} params
 * @param {string} params.yachtId
 * @param {string} params.inspectorName
 * @param {number} params.passengerCount
 * @param {object} params.checks
 * @param {string} params.checkedAt
 * @param {string|null} [params.manifestFileName]
 * @param {string|null} [params.manifestFileSha256]
 * @returns {object}
 */
export function buildChecklistPayload({
  yachtId,
  inspectorName,
  passengerCount,
  checks,
  checkedAt,
  manifestFileName = null,
  manifestFileSha256 = null,
}) {
  return {
    schema: "ahoy:departure:v1",
    yacht_id: yachtId,
    inspector_name: inspectorName.trim(),
    passenger_count: Number(passengerCount),
    checks: {
      manifest_checked: Boolean(checks.manifest_checked),
      id_verified: Boolean(checks.id_verified),
      lifejacket_worn: Boolean(checks.lifejacket_worn),
      safety_weather_briefed: Boolean(checks.safety_weather_briefed),
    },
    manifest_file_name: manifestFileName,
    manifest_file_sha256: manifestFileSha256,
    checked_at: checkedAt,
  };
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
 * Solana devnet Memo 문자열을 생성합니다.
 *
 * @param {string} yachtId
 * @param {string} sha256
 * @returns {string}
 */
export function buildMemoString(yachtId, sha256) {
  return `ahoy:v1:${yachtId}:${sha256}`;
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
