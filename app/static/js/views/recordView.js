/**
 * ③ 기록 확인 화면(업체용): 기록 1건과 공개 확인 링크·QR. 그 요트의 기록 목록은 ``renderHistoryView`` 로 따로 봅니다.
 *
 * 검증은 공개 확인 페이지(``/verify/{id}``, ``verify.js``)에서 보는 사람의 브라우저가 합니다.
 */

import { explorerTxUrl } from "../domain/canonical.js";
import { el, formatDateTime, hashCode } from "./dom.js";

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {object|null} record
 * @param {{ onNewChecklist: () => void, onShowHistory: () => void }} handlers
 */
export function renderRecordView(container, yacht, record, { onNewChecklist, onShowHistory }) {
  container.replaceChildren();

  if (!record) {
    container.append(el("div", "panel", [el("h1", "", "기록 확인"), el("p", "", "아직 출항 기록이 없어요.")]));
    return;
  }

  const onChain = Boolean(record.tx_signature);
  const facts = [fact("요트", yacht.name), fact("승선 인원", `${record.passenger_count}명`)];
  // 예전 기록에만 점검자 이름이 남아 있어요. 새 기록은 개인정보를 받지 않아요.
  if (record.inspector_name) facts.push(fact("점검자", record.inspector_name));

  const sheet = el("section", `sheet crop ${onChain ? "ok" : "warn"}`, [
    el("div", "sheet-head", [
      el("h1", "", "출항 기록"),
      el("p", "sheet-state", onChain ? "체인에 기록됨" : "체인 미기록, 마리나 DB에만 저장"),
    ]),
    el("time", "figure sheet-time", formatDateTime(record.created_at)),
    el("dl", "facts", facts),
    el("div", "sheet-hash", [el("p", "", "기록의 지문(SHA-256)"), hashCode(record.sha256)]),
  ]);
  sheet.querySelector("time").dateTime = record.created_at;

  const verifyPath = `/verify/${encodeURIComponent(record.id)}`;
  const share = el("section", "share");
  if (onChain) {
    const qr = el("img", "share-qr");
    qr.src = `${verifyPath}/qr.svg`;
    qr.alt = "공개 확인 페이지 QR 코드";
    qr.width = 160;
    qr.height = 160;
    const open = el("a", "btn btn-primary", "공개 확인 페이지 열기");
    open.href = verifyPath;
    open.target = "_blank";
    open.rel = "noopener";
    const explorer = el("a", "btn btn-ghost", "Solana 탐색기");
    explorer.href = explorerTxUrl(record.tx_signature);
    explorer.target = "_blank";
    explorer.rel = "noopener";
    share.append(
      qr,
      el("div", "share-text", [
        el("h2", "", "손님·해경·보험사에게 보여 주기"),
        el("p", "", "QR을 찍거나 링크를 열면 로그인 없이 이 기록이 바뀌지 않았는지 직접 확인해요."),
        el("code", "share-url", `${location.origin}${verifyPath}`),
        el("div", "record-actions", [open, copyButton(`${location.origin}${verifyPath}`), explorer]),
      ])
    );
  } else {
    share.append(el("p", "status-banner", "체인에 기록되지 않아 공개 확인을 할 수 없어요. 네트워크와 지갑 설정을 확인한 뒤 다시 점검해 주세요."));
  }

  const newBtn = el("button", "btn btn-ghost", "새 출항 점검");
  newBtn.type = "button";
  newBtn.addEventListener("click", onNewChecklist);
  const historyBtn = el("button", "btn btn-ghost", `${yacht.name} 출항 기록 전체`);
  historyBtn.type = "button";
  historyBtn.addEventListener("click", onShowHistory);

  container.append(sheet, share, el("div", "record-next", [newBtn, historyBtn]));
}

/**
 * 요트 한 척의 출항 기록 목록. 하나를 고르면 ③ 기록 확인 화면으로 갑니다.
 *
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {Array<object>} departures 최신순
 * @param {{ onSelectRecord: (rec: object) => void }} handlers
 */
export function renderHistoryView(container, yacht, departures, { onSelectRecord }) {
  const title = el("div", "screen-title", [el("h1", "", `${yacht.name} 출항 기록`), el("p", "", `${departures.length}건, 최신순이에요. 누르면 기록과 QR을 봐요.`)]);
  if (!departures.length) {
    container.replaceChildren(title, el("p", "muted", "아직 출항 기록이 없어요."));
    return;
  }
  const list = el("ul", "history-list", departures.map((dep) => {
    const pick = el("button", "", [
      el("span", "", formatDateTime(dep.created_at, { seconds: true })),
      el("span", "", `${dep.passenger_count}명`),
    ]);
    pick.type = "button";
    pick.addEventListener("click", () => onSelectRecord(dep));
    return el("li", "", [
      pick,
      el("span", `badge ${dep.tx_signature ? "badge-ok" : "badge-warn"}`, dep.tx_signature ? "체인 기록" : "DB에만 저장"),
    ]);
  }));
  container.replaceChildren(title, list);
}

function copyButton(url) {
  const button = el("button", "btn", "링크 복사");
  button.type = "button";
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(url);
      button.textContent = "복사했어요";
    } catch {
      button.textContent = "복사하지 못했어요";
    }
  });
  return button;
}

function fact(label, value) {
  return el("div", "", [el("dt", "", label), el("dd", "", [value])]);
}
