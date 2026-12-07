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
