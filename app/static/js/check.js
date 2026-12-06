/**
 * 공개 조회 페이지(``/check``): 로그인 없이 선박번호나 확인 링크로 출항 기록을 찾습니다.
 *
 * 폼은 ``/check?q=...`` 로 그대로 제출되므로 브라우저 뒤로 가기·새로고침이 자연스럽게 동작합니다.
 */

import { el, formatDateTime } from "./views/dom.js";

const statusEl = document.getElementById("status");
const resultsEl = document.getElementById("results");
const input = document.getElementById("q");
const query = (new URLSearchParams(location.search).get("q") || "").trim();

async function search() {
  input.value = query;
  // 확인 링크나 기록 ID를 붙여 넣었으면 바로 그 기록의 확인 페이지로 가요.
  const id = query.match(/(?:^|\/verify\/)([0-9a-f]{32})(?:$|[/?#])/i)?.[1];
  if (id) {
    location.replace(`/verify/${id.toLowerCase()}`);
    return;
  }
  const response = await fetch(`/public/departures?vessel_number=${encodeURIComponent(query)}`);
  if (!response.ok) throw new Error(`기록을 찾지 못했어요 (${response.status}).`);
  const records = await response.json();
  if (!records.length) {
    statusEl.textContent = `선박번호 ${query}로 찾은 출항 기록이 없어요. 번호를 다시 확인해 주세요.`;
    statusEl.className = "status-banner";
    return;
  }
  const list = el("ul", "history-list", records.map((rec) => {
    const link = el("a", "", [
      el("span", "", formatDateTime(rec.created_at, { seconds: true })),
      el("span", "", `${rec.passenger_count}명`),
    ]);
    link.href = `/verify/${rec.id}`;
    return el("li", "", [
      link,
      el("span", `badge ${rec.on_chain ? "badge-ok" : "badge-warn"}`, rec.on_chain ? "체인 기록" : "체인 미기록"),
    ]);
  }));
  resultsEl.replaceChildren(el("section", "record-history", [
    el("h2", "", `${records[0].yacht_name} (${records[0].vessel_number}) 최근 출항 ${records.length}건`),
    el("p", "muted", "기록을 누르면 바뀌지 않았는지 직접 확인해요."),
    list,
  ]));
}

if (query) {
  search().catch((error) => {
    statusEl.textContent = error.message || String(error);
    statusEl.className = "status-banner error";
  });
}
