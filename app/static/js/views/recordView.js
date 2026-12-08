/**
 * ③ 기록 확인 화면(업체용): 기록 1건과 공개 확인 링크·QR, 입항. 전체 목록은 ``renderHistoryView`` 입니다.
 *
 * 검증은 공개 확인 페이지(``/verify/{id}``, ``verify.js``)에서 보는 사람의 브라우저가 합니다.
 */

import { el, formatDateTime, recordBadge } from "./dom.js";

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {object} record
 * @param {{ loadBoarding: () => Promise<object[]>, onArrive: (button) => void, onResend: (button) => void, onBackToYachts: () => void }} handlers
 */
export function renderRecordView(container, yacht, record, { loadBoarding, onArrive, onResend, onBackToYachts }) {
  const ready = Boolean(record.tx_signature);
  const atSea = record.capacity && !record.arrived_at;
  const facts = [fact("승선 인원", record.capacity ? `${record.passenger_count}명 / 정원 ${record.capacity}명` : `${record.passenger_count}명`)];
  const boarded = record.crew_count === null ? 0 : record.passenger_count - record.crew_count;
  if (record.crew_count !== null) facts.push(fact("구성", `승객 신고 ${boarded}명, 선원 ${record.crew_count}명`));
  if (record.capacity) facts.push(fact("입항", record.arrived_at ? formatDateTime(record.arrived_at) : "운항 중"));
  // 예전 기록에만 점검자 이름이 남아 있어요. 새 기록의 원본에는 개인정보가 없어요.
  if (record.inspector_name) facts.push(fact("점검자", record.inspector_name));

  const sheet = el("section", `sheet crop ${ready ? "ok" : "warn"}`, [
    el("div", "sheet-head", [
      el("p", "", `${yacht.vessel_number} 출항 전 안전조치 기록`),
      el("p", "sheet-state", ready ? "위변조 확인 가능" : "확인 준비 안 됨"),
    ]),
    el("h1", "", yacht.name),
    el("time", "figure sheet-time", formatDateTime(record.created_at)),
    el("dl", "facts", facts),
  ]);
  sheet.querySelector("time").dateTime = record.created_at;
  container.replaceChildren(sheet);

  if (!ready || (record.arrival_sha256 && !record.arrival_tx_signature)) {
    container.append(el("section", "resend", [
      el("p", "", ready
        ? "입항 기록을 아직 공개 기록에 남기지 못했어요."
        : "저장은 됐지만 아직 공개 기록에 남기지 못했어요. 다시 보내면 QR이 나와요."),
      actionButton("btn btn-wide", "다시 보내기", onResend),
      el("p", "muted", "늦게 보낸 기록에는 얼마나 늦었는지도 함께 남아요."),
    ]));
  }

  if (ready) {
    const verifyPath = `/verify/${encodeURIComponent(record.id)}`;
    const qr = el("img", "share-qr");
    qr.src = `${verifyPath}/qr.svg`;
    qr.alt = "공개 확인 페이지 QR 코드";
    qr.width = 240;
    qr.height = 240;
    const open = el("a", "btn btn-primary", "공개 확인 페이지 열기");
    open.href = verifyPath;
    open.target = "_blank";
    open.rel = "noopener";
    container.append(el("section", "share", [
      qr,
      el("div", "share-text", [
        el("h2", "", "손님에게 보여 주세요"),
        el("p", "", "QR을 찍으면 로그인 없이 인원과 안전 점검을 보고, 나중에 바뀌지 않았는지 확인할 수 있어요. 해경이나 보험사에는 링크를 보내면 돼요."),
        el("div", "record-actions", [open, copyButton(`${location.origin}${verifyPath}`)]),
      ]),
    ]));
  }

  if (boarded) container.append(passengerList(boarded, loadBoarding));

  container.append(atSea
    ? actionButton("btn record-next", `${yacht.name} 입항`, onArrive)
    : actionButton("btn record-next", "요트 목록으로", onBackToYachts));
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
      el("span", "", `${formatDateTime(record.created_at)}, ${record.passenger_count}명${record.capacity && !record.arrived_at ? ", 운항 중" : ""}`),
      recordBadge(record.tx_signature),
    ]);
    pick.type = "button";
    pick.addEventListener("click", () => onSelectRecord(entry));
    return el("li", "", [pick]);
  })));
}

/** 승객 명단은 사고 때처럼 필요할 때만 펼쳐서 불러와요. */
function passengerList(count, loadBoarding) {
  const body = el("ul", "boarding-names");
  const details = el("details", "raw", [el("summary", "", `승객 명단 ${count}명 보기`), body]);
  details.addEventListener("toggle", async () => {
    if (!details.open) return;
    try {
      const people = await loadBoarding();
      body.replaceChildren(...(people.length
        ? people.map((person) => el("li", "", [el("strong", "", person.name), el("span", "", `${person.birth_date}, ${person.phone}`)]))
        : [el("li", "", "석 달이 지나 승객 정보를 지웠어요")]));
    } catch (error) {
      body.replaceChildren(el("li", "", error.message || String(error)));
    }
  });
  return details;
}

function actionButton(className, text, onClick) {
  const button = el("button", className, text);
  button.type = "button";
  button.addEventListener("click", () => onClick(button));
  return button;
}

function copyButton(url) {
  return actionButton("btn", "링크 복사", async (button) => {
    try {
      await navigator.clipboard.writeText(url);
      button.textContent = "복사했어요";
    } catch {
      button.textContent = "복사하지 못했어요";
    }
  });
}

function fact(label, value) {
  return el("div", "", [el("dt", "", label), el("dd", "", [value])]);
}
