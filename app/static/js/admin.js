/**
 * 마리나 관리자 사이트(``/admin``). 화면은 주소의 # 뒤로 나눕니다 (뒤로 가기·새로고침 그대로 동작):
 *   #/                         요트 목록
 *   #/new                      요트 등록
 *   #/yachts/{id}              요트 상세 (토큰·서류 목록·출항 기록)
 *   #/yachts/{id}/documents    서류 올리기
 */

import { getMe, getYachtHistory, listYachts, registerYacht, uploadDocument } from "./api/client.js";
import { shortHash } from "./domain/canonical.js";
import { el, formatDateTime } from "./views/dom.js";

const statusEl = document.getElementById("status");
const views = ["list-view", "new-view", "detail-view", "upload-view"].map((id) => document.getElementById(id));
const tableEl = document.getElementById("yacht-table");
const yachtForm = document.getElementById("yacht-form");
const documentForm = document.getElementById("document-form");
// 화면을 옮긴 뒤 보여 줄 안내. hashchange 가 이전 안내를 지우기 때문에 여기 잠시 맡겨 둬요.
let nextStatus = ["", ""];

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

function externalLink(text, href) {
  const link = el("a", "", text);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

async function renderList() {
  const yachts = await listYachts();
  if (!yachts.length) {
    tableEl.replaceChildren(el("p", "muted", "아직 등록된 요트가 없어요. 메뉴의 요트 등록으로 시작하세요."));
    return;
  }
  const rows = yachts.map((yacht) => {
    const open = el("a", "btn btn-small", "열기");
    open.href = `#/yachts/${encodeURIComponent(yacht.id)}`;
    open.setAttribute("aria-label", `${yacht.name} 열기`);
    const name = el("th", "", [el("strong", "", yacht.name), el("small", "", yacht.vessel_number)]);
    name.scope = "row";
    return el("tr", "", [
      name,
      el("td", yacht.mint_address ? "" : "is-missing", yacht.mint_address ? "발행됨" : "미발행"),
      el("td", "figure", `${yacht.today_departures_count}회`),
      el("td", "", [open]),
    ]);
  });
  const head = el("tr", "", ["요트", "토큰", "오늘 출항", ""].map((label) => {
    const th = el("th", "", label);
    th.scope = "col";
    return th;
  }));
  // 좁은 화면에서는 표를 행 단위 카드로 쌓아요. 키보드로 스크롤할 수 있게 tabindex 를 둡니다.
  const wrap = el("div", "table-wrap", [el("table", "", [el("thead", "", [head]), el("tbody", "", rows)])]);
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", "등록된 요트");
  tableEl.replaceChildren(wrap);
}

async function renderDetail(yachtId) {
  const yacht = await getYachtHistory(yachtId);
  document.getElementById("detail-name").textContent = yacht.name;
  document.getElementById("upload-link").href = `#/yachts/${encodeURIComponent(yachtId)}/documents`;
  document.getElementById("detail-meta").replaceChildren(
    el("span", "", yacht.vessel_number), el("span", "", `선주 ${yacht.owner_name}`), el("span", "", `${formatDateTime(yacht.created_at)} 등록`)
  );

  document.getElementById("detail-token").replaceChildren(...(yacht.mint_address
    ? [
      el("p", "", [el("strong", "badge-ok", "토큰 발행됨"), "이 요트 몫으로 1개만 발행했어요. 체인에는 요트 ID만 있고 이름은 없어요."]),
      externalLink("Solana 탐색기에서 토큰 보기", `https://explorer.solana.com/address/${encodeURIComponent(yacht.mint_address)}?cluster=devnet`),
    ]
    : [el("p", "", [el("strong", "badge-warn", "토큰 미발행"), "등록할 때 체인 발행에 실패했어요. 지갑과 네트워크 설정을 확인해 주세요."])]));

  const docs = yacht.documents || [];
  document.getElementById("documents").replaceChildren(...(docs.length
    ? [...docs].reverse().map((doc) => {
      const hash = el("code", "badge", shortHash(doc.sha256));
      hash.title = doc.sha256;
      return el("li", "", [el("div", "", [el("strong", "", doc.kind), el("span", "", formatDateTime(doc.created_at)), hash])]);
    })
    : [el("li", "muted", "올린 서류가 없어요.")]));

  const departures = yacht.departures || [];
  document.getElementById("departures").replaceChildren(...(departures.length
    ? departures.map((dep) => {
      const link = externalLink("", `/verify/${encodeURIComponent(dep.id)}`);
      link.append(
        el("strong", "", formatDateTime(dep.created_at)),
        el("span", "", `${dep.passenger_count}명 승선`),
        el("span", `badge ${dep.tx_signature ? "badge-ok" : "badge-warn"}`, dep.tx_signature ? "체인 기록됨" : "체인 미기록"),
      );
      return el("li", "", [link]);
    })
    : [el("li", "muted", "아직 출항 기록이 없어요.")]));
}

function parseHash() {
  const [, yachtId, upload] = location.hash.match(/^#\/yachts\/([^/]+)(\/documents)?$/) || [];
  if (yachtId) return { view: upload ? "upload-view" : "detail-view", yachtId: decodeURIComponent(yachtId) };
  return { view: location.hash === "#/new" ? "new-view" : "list-view" };
}

async function route() {
  const { view, yachtId } = parseHash();
  views.forEach((section) => { section.hidden = section.id !== view; });
  document.querySelectorAll(".gnb [data-route]").forEach((link) => {
    const current = (link.dataset.route === "new") === (view === "new-view");
    if (current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  if (view === "list-view") await renderList();
  if (view === "detail-view") await renderDetail(yachtId);
  if (view === "upload-view") {
    const yacht = await getYachtHistory(yachtId);
    const detail = `#/yachts/${encodeURIComponent(yachtId)}`;
    document.getElementById("upload-for").textContent = `${yacht.name} (${yacht.vessel_number})`;
    document.getElementById("upload-back").href = detail;
  }
  window.scrollTo({ top: 0 });
}

yachtForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const yacht = await registerYacht(Object.fromEntries(new FormData(yachtForm).entries()));
    yachtForm.reset();
    nextStatus = yacht.mint_address
      ? [`${yacht.name}을 등록하고 토큰을 발행했어요.`, "success"]
      : [`${yacht.name}을 등록했지만 토큰은 발행하지 못했어요.`, ""];
    location.hash = `#/yachts/${encodeURIComponent(yacht.id)}`;
  } catch (error) {
    setStatus(error.message || String(error), "error");
  }
});

documentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const { yachtId } = parseHash();
  const file = documentForm.elements.file.files?.[0];
  if (!yachtId || !file) return;
  try {
    await uploadDocument(yachtId, documentForm.elements.kind.value, file);
    documentForm.reset();
    nextStatus = ["서류를 올렸어요.", "success"];
    location.hash = `#/yachts/${encodeURIComponent(yachtId)}`;
  } catch (error) {
    setStatus(error.message || String(error), "error");
  }
});

window.addEventListener("hashchange", () => {
  setStatus(...nextStatus);
  nextStatus = ["", ""];
  route().catch((error) => setStatus(error.message || String(error), "error"));
});

tableEl.append(el("p", "muted", "등록된 요트를 불러오는 중이에요."));
Promise.all([getMe(), route()])
  .then(([me]) => { document.getElementById("user-name").textContent = me.username; })
  .catch((error) => setStatus(error.message || String(error), "error"));
