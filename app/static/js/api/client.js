/**
 * 프런트엔드 ↔ 백엔드 API 어댑터.
 *
 * 현재는 ``USE_MOCK = true`` 로 동작하며, 나중에 DB/FastAPI 엔드포인트가 준비되면
 * ``USE_MOCK = false`` 로 바꾸면 아래 HTTP 호출 경로가 그대로 연결됩니다.
 *
 * 필요한 백엔드 엔드포인트 계약:
 *   - GET  /yachts                     → 요트 목록 + today_departures_count
 *   - POST /yachts                     → 요트 등록
 *   - GET  /yachts/{id}                → 요트 정보 + documents
 *   - GET  /yachts/{id}/departures     → 출항 체크리스트 이력
 *   - POST /yachts/{id}/documents      → 서류 업로드
 *   - POST /yachts/{id}/departures     → 출항 체크리스트 저장 + record_hash() + tx_signature 반환
 *   - GET  /departures/{id}/verify     → DB 원본 재계산 해시 ↔ 체인 Memo 해시 대조
 *   - GET  /me                         → 로그인한 아이디
 */

import {
  mockCreateDeparture,
  mockGetYachtHistory,
  mockListYachts,
  mockRegisterYacht,
  mockUploadDocument,
  resetMockDb,
} from "./mock.js";

export const USE_MOCK = false;

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || `요청 실패 (${response.status})`);
  }
  return data;
}

export async function listYachts() {
  if (USE_MOCK) return mockListYachts();
  return requestJson("/yachts");
}

export async function getYachtHistory(yachtId) {
  if (USE_MOCK) return mockGetYachtHistory(yachtId);
  const encoded = encodeURIComponent(yachtId);
  const [yacht, departures] = await Promise.all([
    requestJson(`/yachts/${encoded}`),
    requestJson(`/yachts/${encoded}/departures`),
  ]);
  return { ...yacht, departures };
}

export async function registerYacht(payload) {
  if (USE_MOCK) return mockRegisterYacht(payload);
  return requestJson("/yachts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function uploadDocument(yachtId, kind, file) {
  if (USE_MOCK) return mockUploadDocument(yachtId, kind, file);
  const body = new FormData();
  body.append("kind", kind);
  body.append("file", file);
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}/documents`, {
    method: "POST",
    body,
  });
}

export async function createDeparture(yachtId, payload, options = {}) {
  if (USE_MOCK) return mockCreateDeparture(yachtId, payload, options);
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}/departures`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function resetDemoData() {
  if (!USE_MOCK) return null;
  return resetMockDb();
}

export async function getMe() {
  if (USE_MOCK) return { username: "데모 선장" };
  return requestJson("/me");
}

/**
 * "원본과 대조": 서버가 DB 원본으로 해시를 다시 계산해 체인 Memo 해시와 비교합니다.
 * @returns {Promise<{recomputed_sha256: string, chain_sha256: string|null, tx_signature: string|null, match: boolean}>}
 */
export async function verifyDeparture(departureId) {
  if (USE_MOCK) throw new Error("Mock 모드에서는 체인 대조를 지원하지 않습니다.");
  return requestJson(`/departures/${encodeURIComponent(departureId)}/verify`);
}
