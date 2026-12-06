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

/** ISO 시각을 ``2026-12-06 19:12`` 형태의 현지 시각으로 바꿉니다. */
export function formatDateTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
