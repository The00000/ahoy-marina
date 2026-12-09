/**
 * 마리나 관리자 사이트(``/admin``). 화면은 주소의 # 뒤로 나눕니다 (뒤로 가기·새로고침 그대로 동작):
 *   #/                         요트 목록
 *   #/new                      요트 등록
 *   #/yachts/{id}              요트 상세 (토큰·서류 목록·출항 기록)
 *   #/yachts/{id}/documents    서류 올리기
 *   #/chain                    위변조 확인할 요트 고르기
 *   #/yachts/{id}/chain        위변조 확인 (등록·정원·서류·출항·승객 인원의 원본과 체인 값 비교)
 *   #/db/{id}                  DB 수정 (위변조 시연. 서버를 AHOY_DEMO=1 로 켰을 때만)
 */

import { getMe, getYachtHistory, listYachts, registerYacht, setCapacity, uploadDocument } from "./api/client.js";
import { explorerTxUrl, shortHash } from "./domain/canonical.js";
import { needsHeadcountCheck } from "./domain/verdict.js";
import { renderChainLog } from "./views/chainLog.js";
import { renderDbEditor } from "./views/dbEditor.js";
import { el, formatDateTime, recordBadge } from "./views/dom.js";

const statusEl = document.getElementById("status");
const views = ["list-view", "new-view", "detail-view", "upload-view", "pick-view", "chain-view", "db-view"].map((id) => document.getElementById(id));
const tableEl = document.getElementById("yacht-table");
const yachtForm = document.getElementById("yacht-form");
const capacityForm = document.getElementById("capacity-form");
const documentForm = document.getElementById("document-form");
const dbSelect = document.getElementById("db-yacht");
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
    const open = el("a", "btn btn-small", "정원·서류 관리");
    open.href = `#/yachts/${encodeURIComponent(yacht.id)}`;
    open.setAttribute("aria-label", `${yacht.name} 정원·서류 관리`);
    const name = el("th", "", [
      el("strong", "", yacht.name), el("small", "", yacht.vessel_number), ...headcountFlag(yacht.latest_departure),
    ]);
    name.scope = "row";
    const capacity = el("td", yacht.capacity ? "figure" : "figure is-missing", yacht.capacity ? `${yacht.capacity}명` : "입력 필요");
    capacity.dataset.label = "정원"; // 좁은 화면에서는 표 머리글이 없어서 이름표를 붙여요 (main.css 의 data-label)
    return el("tr", "", [
      name,
      el("td", "", yacht.owner_name),
      capacity,
      el("td", "", yacht.at_sea ? "운항 중" : "정박 중"),
      el("td", "", [open]),
    ]);
  });
  const head = el("tr", "", ["요트", "선주", "정원", "지금", ""].map((label) => {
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

async function renderPick() {
  const yachts = await listYachts();
  document.getElementById("chain-yachts").replaceChildren(...(yachts.length
    ? yachts.map((yacht) => {
      const link = el("a", "", [el("strong", "", yacht.name), el("span", "", yacht.vessel_number)]);
      link.href = `#/yachts/${encodeURIComponent(yacht.id)}/chain`;
      return el("li", "", [link]);
    })
    : [el("li", "muted", "아직 등록된 요트가 없어요.")]));
}

async function renderDb(yachtId) {
  const editorEl = document.getElementById("db-editor");
  const yachts = await listYachts();
  dbSelect.replaceChildren(...yachts.map((yacht) => new Option(`${yacht.name} (${yacht.vessel_number})`, yacht.id)));
  if (!yachts.length) {
    editorEl.replaceChildren(el("p", "empty", "아직 등록된 요트가 없어요."));
    return;
  }
  const current = yachtId || yachts[0].id;
  dbSelect.value = current;
  const yacht = await getYachtHistory(current);
  if (parseHash().view !== "db-view" || dbSelect.value !== current) return;
  if (!yacht.demo) throw new Error("이 서버는 DB 수정 시연을 꺼 두었어요.");
  renderDbEditor(editorEl, yacht, () => renderDb(current));
}

/** 승객이 남긴 인원이 업체 기록보다 많은 출항에 붙이는 표시 */
function headcountFlag(dep) {
  return dep && needsHeadcountCheck(dep, dep.reported_people) ? [el("span", "is-missing headcount-flag", "인원 확인 필요")] : [];
}

function departureNote(dep) {
  if (!dep.capacity) return `${dep.passenger_count}명 승선`;
  return `${dep.passenger_count} / ${dep.capacity}명, ${dep.arrived_at ? `${formatDateTime(dep.arrived_at).slice(5)} 입항` : "운항 중"}`;
}

/** 정원 입력칸과, 그 정원이 공개 기록에 있는지 한 줄 */
function renderCapacity({ capacity, capacity_tx_signature: signature }) {
  capacityForm.elements.capacity.value = capacity ?? "";
  capacityForm.classList.toggle("is-needed", !capacity);
  const note = document.getElementById("capacity-note");
  if (signature) {
    note.replaceChildren(`공개 기록에 ${capacity}명으로 남겼어요. `, externalLink("Solana 탐색기에서 보기", explorerTxUrl(signature)));
  } else {
    note.textContent = capacity ? "이 정원은 아직 공개 기록에 없어요. 저장을 누르면 남겨요." : "정원을 저장해야 출항할 수 있어요.";
  }
}

async function renderDetail(yachtId) {
  const yacht = await getYachtHistory(yachtId);
  document.getElementById("detail-name").textContent = yacht.name;
  document.getElementById("upload-link").href = `#/yachts/${encodeURIComponent(yachtId)}/documents`;
  document.getElementById("chain-link").href = `#/yachts/${encodeURIComponent(yachtId)}/chain`;
  document.getElementById("detail-meta").replaceChildren(
    el("span", "", yacht.vessel_number), el("span", "", `선주 ${yacht.owner_name}`), el("span", "", `${formatDateTime(yacht.created_at)} 등록`)
  );

  renderCapacity(yacht);

  const board = `/board/${yacht.boarding_token}`;
  document.getElementById("passenger-qr").src = `${board}/qr.svg`;
  document.getElementById("passenger-qr-file").href = `${board}/qr.svg`;
  document.getElementById("passenger-page").href = board;

  document.getElementById("detail-token").replaceChildren(...(yacht.mint_address
    ? [
      el("p", "", [el("strong", "badge-ok", "토큰 발행됨"), yacht.registration_json
        ? "이 요트 몫으로 1개만 발행했고, 정원과 등록 정보의 지문을 함께 남겼어요. 이름과 선주는 올라가지 않아요."
        : "이 요트 몫으로 1개만 발행했어요. 토큰에는 요트 ID만 있고 이름은 없어요."]),
      externalLink("Solana 탐색기에서 토큰 보기", `https://explorer.solana.com/address/${encodeURIComponent(yacht.mint_address)}?cluster=devnet`),
    ]
    : [el("p", "", [el("strong", "badge-warn", "토큰 미발행"), "등록할 때 체인 발행에 실패했어요. 지갑과 네트워크 설정을 확인해 주세요."])]));

  const docs = yacht.documents || [];
  document.getElementById("documents").replaceChildren(...(docs.length
    ? [...docs].reverse().map((doc) => {
      // 예전 서류는 기록 지문이 없어 파일 지문을 보여 줘요.
      const value = doc.record_sha256 || doc.sha256;
      const hash = el("code", "badge", shortHash(value));
      hash.title = `${doc.record_sha256 ? "기록 지문" : "파일 지문"} ${value}`;
      const parts = [
        el("strong", "", doc.file_name ? `${doc.kind} ${doc.file_name}` : doc.kind),
        el("span", "", `${formatDateTime(doc.created_at)}${doc.record_sha256 && !doc.tx_signature ? ", 공개 기록에 없음" : ""}`),
        hash,
      ];
      if (!doc.tx_signature) return el("li", "", [el("div", "", parts)]);
      const link = externalLink("", explorerTxUrl(doc.tx_signature));
      link.append(...parts);
      return el("li", "", [link]);
    })
    : [el("li", "muted", "올린 서류가 없어요.")]));

  const departures = yacht.departures || [];
  document.getElementById("departures").replaceChildren(...(departures.length
    ? departures.map((dep) => {
      const link = externalLink("", `/verify/${encodeURIComponent(dep.id)}`);
      link.append(
        el("strong", "", formatDateTime(dep.created_at)),
        el("span", "", [departureNote(dep), ...headcountFlag(dep)]),
        recordBadge(dep.tx_signature),
      );
      return el("li", "", [link]);
    })
    : [el("li", "muted", "아직 출항 기록이 없어요.")]));
}

function parseHash() {
  const [db, dbYacht = ""] = location.hash.match(/^#\/db(?:\/([^/]+))?$/) || [];
  if (db) return { view: "db-view", yachtId: decodeURIComponent(dbYacht) };
  const [, yachtId, page = ""] = location.hash.match(/^#\/yachts\/([^/]+)(?:\/(documents|chain))?$/) || [];
  const view = { documents: "upload-view", chain: "chain-view" }[page] || "detail-view";
  if (yachtId) return { view, yachtId: decodeURIComponent(yachtId) };
  return { view: { "#/new": "new-view", "#/chain": "pick-view" }[location.hash] || "list-view" };
}

async function route() {
  const { view, yachtId } = parseHash();
  views.forEach((section) => { section.hidden = section.id !== view; });
  const menu = { "new-view": "new", "pick-view": "chain", "chain-view": "chain", "db-view": "db" }[view] || "list";
  document.querySelectorAll(".gnb [data-route]").forEach((link) => {
    if (link.dataset.route === menu) link.setAttribute("aria-current", "page");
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
  if (view === "pick-view") await renderPick();
  if (view === "db-view") await renderDb(yachtId);
  if (view === "chain-view") {
    const yacht = await getYachtHistory(yachtId);
    document.getElementById("chain-name").textContent = `${yacht.name} 위변조 확인`;
    document.getElementById("chain-number").textContent = yacht.vessel_number;
    renderChainLog(document.getElementById("chain-log"), yacht);
  }
  window.scrollTo({ top: 0 });
}

/** 체인 전송에 몇 초 걸려서, 끝날 때까지 버튼을 잠가 두 번 눌러도 한 번만 보냅니다. */
function onSubmit(form, busyText, send) {
  const button = form.querySelector("button");
  const label = button.textContent;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = busyText;
    try {
      await send();
    } catch (error) {
      setStatus(error.message || String(error), "error");
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      button.textContent = label;
    }
  });
}

onSubmit(yachtForm, "등록하는 중", async () => {
  const fields = Object.fromEntries(new FormData(yachtForm).entries());
  const yacht = await registerYacht({ ...fields, capacity: Number(fields.capacity) });
  yachtForm.reset();
  nextStatus = yacht.mint_address
    ? [`${yacht.name} 등록과 토큰 발행을 마쳤어요.`, "success"]
    : [`${yacht.name} 등록은 마쳤지만 토큰은 발행하지 못했어요.`, ""];
  location.hash = `#/yachts/${encodeURIComponent(yacht.id)}`;
});

onSubmit(capacityForm, "저장 중", async () => {
  const { yachtId } = parseHash();
  const saved = await setCapacity(yachtId, Number(capacityForm.elements.capacity.value));
  if (parseHash().yachtId !== yachtId) return;
  renderCapacity(saved);
  setStatus(...(saved.capacity_tx_signature
    ? [`정원을 ${saved.capacity}명으로 저장하고 공개 기록에 남겼어요.`, "success"]
    : [`정원을 ${saved.capacity}명으로 저장했지만 공개 기록에는 남기지 못했어요.`, ""]));
});

onSubmit(documentForm, "올리는 중", async () => {
  const { yachtId } = parseHash();
  const file = documentForm.elements.file.files?.[0];
  if (!yachtId || !file) return;
  const { same_as: same } = await uploadDocument(yachtId, documentForm.elements.kind.value, file);
  documentForm.reset();
  nextStatus = same
    ? [`서류를 올렸어요. ${formatDateTime(same.created_at)}에 올린 ${same.file_name || "서류"}와 내용이 같은 파일이에요.`, ""]
    : ["서류를 올렸어요.", "success"];
  location.hash = `#/yachts/${encodeURIComponent(yachtId)}`;
});

dbSelect.addEventListener("change", () => { location.hash = `#/db/${encodeURIComponent(dbSelect.value)}`; });
getMe().then(({ demo }) => { document.getElementById("db-menu").hidden = !demo; }).catch(() => {});

window.addEventListener("hashchange", () => {
  setStatus(...nextStatus);
  nextStatus = ["", ""];
  route().catch((error) => setStatus(error.message || String(error), "error"));
});

tableEl.append(el("p", "muted", "등록된 요트를 불러오는 중이에요."));
route().catch((error) => setStatus(error.message || String(error), "error"));
