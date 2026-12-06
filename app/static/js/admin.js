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
    const pick = el("button", "btn", "선택");
    pick.type = "button";
    pick.style.minHeight = "36px";
    pick.addEventListener("click", () => {
      document.getElementById("document-yacht-id").value = yacht.id;
      document.getElementById("history-yacht-id").value = yacht.id;
      loadHistory();
    });
    return el("tr", "", [
      el("td", "", `${yacht.name} (${yacht.vessel_number})`),
      el("td", "", [el("span", `badge ${yacht.mint_address ? "badge-ok" : "badge-muted"}`, yacht.mint_address ? "토큰 ✔" : "미발행")]),
      el("td", "", `${yacht.today_departures_count}회`),
      el("td", "", [el("span", "mono", yacht.id)]),
      el("td", "", [pick]),
    ]);
  });
  const head = el("tr", "", ["요트", "토큰", "오늘 출항", "요트 ID", ""].map((t) => el("th", "", t)));
  tableEl.replaceChildren(el("div", "table-wrap", [el("table", "", [el("thead", "", [head]), el("tbody", "", rows)])]));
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

bootstrap().catch((error) => setStatus(error.message || String(error), "error"));
