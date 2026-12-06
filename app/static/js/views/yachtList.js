/**
 * ① 요트 목록 화면: 요트마다 토큰 발행 여부, 오늘 출항 수, 큰 [출항 준비] 버튼.
 */

import { el } from "./dom.js";

/**
 * @param {HTMLElement} container
 * @param {Array<object>} yachts
 * @param {{ onStartChecklist: (yacht: object) => void, onViewLatestRecord: (yacht: object) => void }} handlers
 */
export function renderYachtList(container, yachts, { onStartChecklist, onViewLatestRecord }) {
  container.replaceChildren(
    el("div", "screen-title", [el("h1", "", "오늘 출항할 요트"), el("p", "", "요트를 고르고 출항 전 안전 점검을 시작하세요.")])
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
  for (const yacht of yachts) {
    const prepareBtn = el("button", "btn", "출항 준비");
    prepareBtn.type = "button";
    prepareBtn.addEventListener("click", () => onStartChecklist(yacht));
    const buttons = el("div", "yacht-actions", [prepareBtn]);

    if (yacht.latest_departure) {
      const recordBtn = el("button", "btn btn-ghost", "최근 기록");
      recordBtn.type = "button";
      recordBtn.addEventListener("click", () => onViewLatestRecord(yacht));
      buttons.append(recordBtn);
    }

    list.append(
      el("li", "yacht-row", [
        el("div", "yacht-name", [
          el("h2", "", yacht.name),
          el("p", "yacht-meta", [
            el("span", "", yacht.vessel_number),
            el("span", "", `선주 ${yacht.owner_name}`),
            el("span", yacht.mint_address ? "" : "is-missing", yacht.mint_address ? "토큰 발행됨" : "토큰 미발행"),
          ]),
        ]),
        el("dl", "yacht-stats", [
          el("dt", "", "오늘 출항"),
          el("dd", "", [el("strong", "figure", String(yacht.today_departures_count ?? 0)), "회"]),
        ]),
        buttons,
      ])
    );
  }
  container.append(list);
}
