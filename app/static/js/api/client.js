/**
 * 프런트엔드 ↔ 백엔드 API 어댑터.
 *
 * 백엔드 엔드포인트:
 *   - GET  /yachts                     → 요트 목록 + today_departures_count
 *   - POST /yachts                     → 요트 등록
 *   - GET  /yachts/{id}                → 요트 정보 + documents
 *   - GET  /yachts/{id}/departures     → 출항 체크리스트 이력
 *   - POST /yachts/{id}/documents      → 서류 업로드
 *   - PATCH /yachts/{id}               → 정원 수정 (관리자)
 *   - POST /yachts/{id}/departures     → 출항 체크리스트 저장 + record_hash() + tx_signature 반환
 *   - POST /departures/{id}/arrival    → 입항 기록
 *   - POST /departures/{id}/chain      → 공개 기록에 못 남긴 출항·입항 다시 보내기
 *   - GET  /yachts/{id}/boarding       → 다음 출항의 승선 신고 링크 토큰과 승객 이름
 *   - DELETE /yachts/{id}/boarding/{신고ID} → 타지 않는 승객 빼기
 *   - GET  /departures/{id}/boarding   → 그 출항의 승객 명단
 *   - /public/boarding/{token}         → 승객의 승선 신고 (로그인 없음, board.js 가 사용)
 *   - GET  /public/departures/{id}     → 공개 확인용 원본 (로그인 없음, verify.js 가 사용)
 */

export async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) {
    // 입력 형식 오류는 detail 이 문장이 아니라 목록으로 와요.
    throw new Error(typeof data.detail === "string" ? data.detail : `입력한 값을 확인해 주세요 (${response.status})`);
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

export async function setCapacity(yachtId, capacity) {
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ capacity }),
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

export async function recordArrival(departureId) {
  return requestJson(`/departures/${encodeURIComponent(departureId)}/arrival`, { method: "POST" });
}

export async function resendToChain(departureId) {
  return requestJson(`/departures/${encodeURIComponent(departureId)}/chain`, { method: "POST" });
}

export async function getBoarding(yachtId) {
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}/boarding`);
}

export async function removeBoarding(yachtId, formId) {
  return requestJson(`/yachts/${encodeURIComponent(yachtId)}/boarding/${encodeURIComponent(formId)}`, { method: "DELETE" });
}

export async function getDepartureBoarding(departureId) {
  return requestJson(`/departures/${encodeURIComponent(departureId)}/boarding`);
}
