import { needsHeadcountCheck } from "../domain/verdict.js";

/**
 * 작은 DOM 헬퍼. ``text`` 가 배열이면 자식 노드(문자열 또는 Node)로 붙입니다.
 *
 * @param {string} tag
 * @param {string} [className]
 * @param {string|Array<string|Node>} [content]
 * @returns {HTMLElement}
 */
export function el(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (Array.isArray(content)) node.append(...content);
  else if (content !== undefined) node.textContent = content;
  return node;
}

/**
 * 시각을 마리나 기준인 한국 시간 ``2026-12-06 19:12`` 형태로 바꿉니다.
 * 보는 기기의 시간대와 상관없이 직원 화면과 공개 확인 페이지가 같은 시각을 보여 줘요.
 */
export function formatDateTime(value, { seconds = false } = {}) {
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("ko-KR", {
      timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    }).formatToParts(d).map((p) => [p.type, p.value])
  );
  const time = seconds ? `${parts.hour}:${parts.minute}:${parts.second}` : `${parts.hour}:${parts.minute}`;
  return `${parts.year}-${parts.month}-${parts.day} ${time}`;
}

/** 목록의 오른쪽 상태: 공개 기록에 올라가 누구나 위변조를 확인할 수 있는지 */
export function recordBadge(ready) {
  return el("span", `badge ${ready ? "badge-ok" : "badge-warn"}`, ready ? "위변조 확인 가능" : "확인 준비 안 됨");
}

/** 64자리 해시를 8자씩 끊어 보여 줍니다. 공백 문자를 넣지 않아 복사하면 원래 값 그대로예요. */
export function hashCode(hex) {
  return el("code", "hash", hex.match(/.{1,8}/g).map((part) => el("span", "", part)));
}

/** 업체가 적은 인원과 승객이 직접 남긴 인원을 나란히 적습니다. ``<dl class="facts">`` 에 넣어요. */
export function headcountFacts(record, reported) {
  const fact = (label, value) => el("div", "", [el("dt", "", label), el("dd", "", value)]);
  const facts = [fact("승선 인원", record.capacity ? `${record.passenger_count}명 / 정원 ${record.capacity}명` : `${record.passenger_count}명`)];
  // 선원을 나눠 적기 전의 기록에는 구성이 없어요.
  if (Number.isInteger(record.crew_count)) {
    facts.push(fact("업체가 적은 인원", `승객 ${record.passenger_count - record.crew_count}명, 선원 ${record.crew_count}명`));
  }
  if (record.capacity) facts.push(fact("승객이 남긴 인원", reported ? `${reported}명` : "없음"));
  return facts;
}

/** 승객이 남긴 인원이 더 많을 때의 안내. 장난이나 실수일 수도 있어 위반이라고 하지 않아요. 문제없으면 빈 배열. */
export function headcountWarning(record, reported) {
  if (!needsHeadcountCheck(record, reported)) return [];
  const recorded = record.passenger_count - (record.crew_count || 0);
  return [el("div", "verdict caution headcount-warning", [
    el("strong", "", "인원 확인 필요"),
    ` 승객이 남긴 인원은 ${reported}명인데 업체 기록은 ${recorded}명이에요. 잘못 누른 것일 수도 있으니 실제 인원을 확인해 주세요.`,
  ])];
}
