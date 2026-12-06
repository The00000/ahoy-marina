/**
 * 프런트엔드 ↔ 백엔드 API 어댑터.
 *
 * 백엔드 엔드포인트:
 *   - GET  /yachts                     → 요트 목록 + today_departures_count
 *   - POST /yachts                     → 요트 등록
 *   - GET  /yachts/{id}                → 요트 정보 + documents
 *   - GET  /yachts/{id}/departures     → 출항 체크리스트 이력
 *   - POST /yachts/{id}/documents      → 서류 업로드
 *   - POST /yachts/{id}/departures     → 출항 체크리스트 저장 + record_hash() + tx_signature 반환
 *   - GET  /public/departures/{id}     → 공개 확인용 원본 (로그인 없음, verify.js 가 사용)
 *   - GET  /me                         → 로그인한 아이디
 */

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || `요청 실패 (${response.status})`);
  }
  return data;
}

export async function listYachts() {
  return requestJson("/yachts");
}

export async function getYachtHistory(yachtId) {
  const encoded = encodeURIComponent(yachtId);
  const [yacht, departures] = await Promise.all([
    requestJson(`/yachts/${encoded}`),
    requestJson(`/yachts/${encoded}/departures`),
  ]);
  return { ...yacht, departures };
}

export async function registerYacht(payload) {
  return requestJson("/yachts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function uploadDocument(yachtId, kind, file) {
  const body = new FormData();
  body.append("kind", kind);
  body.append("file", file);
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}/documents`, {
    method: "POST",
    body,
  });
}

export async function createDeparture(yachtId, payload) {
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}/departures`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function getMe() {
  return requestJson("/me");
}
