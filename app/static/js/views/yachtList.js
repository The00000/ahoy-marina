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
    el("div", "screen-title", [el("h2", "", "오늘 출항할 요트"), el("p", "", "요트를 고르고 출항 전 안전 체크를 시작하세요.")])
  );

  if (!yachts.length) {
    const empty = el("div", "panel", [el("p", "", "등록된 요트가 없어요. 마리나 관리자 사이트에서 먼저 요트를 등록해 주세요.")]);
    const link = el("a", "btn btn-block", "🏢 관리자 사이트 열기");
    link.href = "/admin";
    empty.append(link);
    container.append(empty);
    return;
  }

  for (const yacht of yachts) {
    const tokenBadge = yacht.mint_address
      ? el("span", "badge badge-ok", "토큰 ✔")
      : el("span", "badge badge-muted", "토큰 미발행");

    const prepareBtn = el("button", "btn btn-primary btn-xl btn-block", "출항 준비 →");
    prepareBtn.type = "button";
    prepareBtn.addEventListener("click", () => onStartChecklist(yacht));
    const buttons = el("div", "btn-stack", [prepareBtn]);

    if (yacht.latest_departure) {
      const recordBtn = el("button", "btn btn-ghost btn-block", "최근 출항 기록 보기");
      recordBtn.type = "button";
      recordBtn.addEventListener("click", () => onViewLatestRecord(yacht));
      buttons.append(recordBtn);
    }

    container.append(
      el("article", "panel yacht-card", [
        el("div", "yacht-card-head", [
          el("div", "", [
            el("h3", "", `${yacht.name} ⛵`),
            el("p", "yacht-meta", `${yacht.vessel_number} · 선주 ${yacht.owner_name}`),
          ]),
          tokenBadge,
        ]),
        el("p", "yacht-stats", ["오늘 출항", el("strong", "", String(yacht.today_departures_count ?? 0)), "회"]),
        buttons,
      ])
    );
  }
}
