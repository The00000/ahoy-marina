/**
 * ① 요트 목록 화면: 지금 바다에 몇 척·몇 명인지, 요트마다 [출항 준비] 또는 [입항] 버튼.
 */

import { el } from "./dom.js";
import { atSeaFirst, seaStatus, seaSummary } from "./seaStatus.js";

/**
 * @param {HTMLElement} container
 * @param {Array<object>} yachts
 * @param {{ onStartChecklist: (yacht: object) => void, onArrive: (yacht: object, button: HTMLButtonElement) => void }} handlers
 */
export function renderYachtList(container, yachts, { onStartChecklist, onArrive }) {
  container.replaceChildren(
    el("div", "screen-title", [el("h1", "", "오늘 출항할 요트"), el("p", "", "출항 전에 안전을 점검하고, 돌아오면 입항을 눌러 주세요.")])
  );

  if (!yachts.length) {
    const empty = el("div", "panel", [el("p", "", "등록된 요트가 없어요. 마리나 관리자 사이트에서 먼저 요트를 등록해 주세요.")]);
    const link = el("a", "btn", "관리자 사이트 열기");
    link.href = "/admin";
    empty.append(link);
    container.append(empty);
    return;
  }

  const list = el("ul", "yacht-list");
  for (const yacht of atSeaFirst(yachts)) {
    const out = yacht.at_sea;
    const action = el("button", "btn", out ? "입항" : "출항 준비");
    action.setAttribute("aria-label", `${yacht.name} ${action.textContent}`);
    action.type = "button";
    action.disabled = !out && !yacht.capacity;
    action.addEventListener("click", () => (out ? onArrive(yacht, action) : onStartChecklist(yacht)));
    const stats = out
      ? [el("dt", "", "승선 / 정원"), el("dd", "", [el("strong", "figure", String(out.passenger_count)), `/ ${out.capacity}명`])]
      : [el("dt", "", "오늘 출항"), el("dd", "", [el("strong", "figure", String(yacht.today_departures_count ?? 0)), "회"])];
    const meta = [el("span", "", yacht.vessel_number)];
    if (!out && yacht.capacity) meta.push(el("span", "", `정원 ${yacht.capacity}명`));
    meta.push(seaStatus(yacht));
    list.append(
      el("li", "yacht-row", [
        el("div", "yacht-name", [el("h2", "", yacht.name), el("p", "yacht-meta", meta)]),
        el("dl", "yacht-stats", stats),
        action,
      ])
    );
  }
  container.append(seaSummary(yachts), list);
}
