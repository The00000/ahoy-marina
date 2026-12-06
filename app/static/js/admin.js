/**
 * 마리나 관리자 사이트(``/admin``): 등록된 요트 표, 요트 등록, 서류 업로드, 이력 조회.
 */

import { getMe, listYachts } from "./api/client.js";
import { initLegacyPanel } from "./views/legacyPanel.js";
import { el } from "./views/dom.js";

const statusEl = document.getElementById("status");
const tableEl = document.getElementById("yacht-table");

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

async function renderYachtTable(loadHistory) {
  const yachts = await listYachts();
  if (!yachts.length) {
    tableEl.replaceChildren(el("p", "muted", "아직 등록된 요트가 없어요."));
    return;
  }
  const rows = yachts.map((yacht) => {
    const pick = el("button", "btn btn-small", "선택");
    pick.type = "button";
    pick.setAttribute("aria-label", `${yacht.name} 선택`);
    pick.addEventListener("click", () => {
      document.getElementById("document-yacht-id").value = yacht.id;
      document.getElementById("history-yacht-id").value = yacht.id;
      loadHistory();
    });
    const name = el("th", "", [el("strong", "", yacht.name), el("small", "", yacht.vessel_number)]);
    name.scope = "row";
    return el("tr", "", [
      name,
      el("td", yacht.mint_address ? "" : "is-missing", yacht.mint_address ? "발행됨" : "미발행"),
      el("td", "figure", `${yacht.today_departures_count}회`),
      el("td", "", [el("code", "", yacht.id)]),
      el("td", "", [pick]),
    ]);
  });
  const head = el("tr", "", ["요트", "토큰", "오늘 출항", "요트 ID", "작업"].map((label) => {
    const th = el("th", "", label);
    th.scope = "col";
    return th;
  }));
  // 좁은 화면에서는 표를 행 단위 카드로 쌓아요. 키보드로 스크롤할 수 있게 tabindex 를 둡니다.
  const wrap = el("div", "table-wrap", [el("table", "", [el("thead", "", [head]), el("tbody", "", rows)])]);
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-labelledby", "registry-title");
  tableEl.replaceChildren(wrap);
}

async function bootstrap() {
  const loadHistory = initLegacyPanel({
    onStatus: setStatus,
    onDataChanged: () => renderYachtTable(loadHistory),
  });
  const me = await getMe();
  document.getElementById("user-name").textContent = me.username;
  await renderYachtTable(loadHistory);
}

tableEl.append(el("p", "muted", "등록된 요트를 불러오는 중이에요."));
bootstrap().catch((error) => {
  tableEl.replaceChildren();
  setStatus(error.message || String(error), "error");
});
