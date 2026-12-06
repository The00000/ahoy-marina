/**
 * ③ 기록 확인 화면(업체용): 기록 1건과 공개 확인 링크·QR. 전체 목록은 ``renderHistoryView`` 입니다.
 *
 * 검증은 공개 확인 페이지(``/verify/{id}``, ``verify.js``)에서 보는 사람의 브라우저가 합니다.
 */

import { explorerTxUrl } from "../domain/canonical.js";
import { el, formatDateTime, hashCode } from "./dom.js";

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {object} record
 * @param {{ onNewChecklist: () => void }} handlers
 */
export function renderRecordView(container, yacht, record, { onNewChecklist }) {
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

  const newBtn = el("button", "btn record-next", `${yacht.name} 새로 점검`);
  newBtn.type = "button";
  newBtn.addEventListener("click", onNewChecklist);

  container.replaceChildren(sheet, share, newBtn);
}

/**
 * 출항 기록 목록(모든 요트, 최신순). 하나를 고르면 그 기록과 QR 을 봅니다.
 *
 * @param {HTMLElement} container
 * @param {Array<{ yacht: object, record: object }>} entries
 * @param {{ onSelectRecord: (entry: { yacht: object, record: object }) => void }} handlers
 */
export function renderHistoryView(container, entries, { onSelectRecord }) {
  const title = el("div", "screen-title", [el("h1", "", "출항 기록"), el("p", "", "기록을 누르면 손님에게 보여 줄 QR이 나와요")]);
  if (!entries.length) {
    container.replaceChildren(title, el("p", "empty", "아직 출항 기록이 없어요"));
    return;
  }
  container.replaceChildren(title, el("ul", "history-list", entries.map((entry) => {
    const { yacht, record } = entry;
    const pick = el("button", "", [
      el("strong", "", yacht.name),
      el("span", "", `${formatDateTime(record.created_at)}, ${record.passenger_count}명`),
      el("span", `badge ${record.tx_signature ? "badge-ok" : "badge-warn"}`, record.tx_signature ? "체인 기록됨" : "체인 미기록"),
    ]);
    pick.type = "button";
    pick.addEventListener("click", () => onSelectRecord(entry));
    return el("li", "", [pick]);
  })));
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
