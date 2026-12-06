/**
 * ③ 기록 확인 화면: 저장 결과(시각·해시·탐색기 링크)와 [기록 검증].
 *
 * 대조는 서버가 DB 원본으로 해시를 다시 계산해 체인 Memo 해시와 비교합니다.
 * 승선 인원 변경 시연은 인원을 1명 늘렸을 때 계산한 해시를 체인 해시와 비교합니다.
 */

import { verifyDeparture } from "../api/client.js";
import { explorerTxUrl, sha256Hex } from "../domain/canonical.js";
import { el, formatDateTime } from "./dom.js";

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {object|null} record
 * @param {Array<object>} departures
 * @param {{ onBackToList: () => void, onNewChecklist: () => void, onSelectRecord: (rec: object) => void }} handlers
 */
export function renderRecordView(container, yacht, record, departures, { onBackToList, onNewChecklist, onSelectRecord }) {
  const listBtn = el("button", "btn btn-ghost back-btn", "요트 목록");
  listBtn.type = "button";
  listBtn.addEventListener("click", onBackToList);
  container.replaceChildren(listBtn);

  if (!record) {
    container.append(el("div", "panel", [el("h1", "", "기록 확인"), el("p", "", "아직 출항 기록이 없어요.")]));
    return;
  }

  const onChain = Boolean(record.tx_signature);
  const receipt = el("section", `sheet crop ${onChain ? "ok" : "warn"}`, [
    el("div", "sheet-head", [
      el("h1", "", "출항 기록"),
      el("p", "sheet-state", onChain ? "체인 기록 완료" : "마리나 DB에만 저장됨"),
    ]),
    el("time", "figure sheet-time", formatDateTime(record.created_at)),
    el("dl", "facts", [
      fact("요트", yacht.name),
      fact("승선 인원", `${record.passenger_count}명`),
      fact("점검자", record.inspector_name || "-"),
    ]),
    el("div", "sheet-hash", [el("p", "", "출항 기록의 SHA-256"), hashCode(record.sha256)]),
  ]);
  receipt.querySelector("time").dateTime = record.created_at;

  const verifyBtn = el("button", "btn btn-primary", "기록 검증");
  verifyBtn.type = "button";
  const actions = el("div", "record-actions", [verifyBtn]);
  if (onChain) {
    const explorer = el("a", "btn", "탐색기에서 보기");
    explorer.href = explorerTxUrl(record.tx_signature);
    explorer.target = "_blank";
    explorer.rel = "noopener";
    actions.append(explorer);
  }

  const verifyBox = el("section", "panel verify-box hidden");
  verifyBtn.addEventListener("click", async () => {
    verifyBtn.disabled = true;
    verifyBox.classList.remove("hidden");
    verifyBox.replaceChildren(el("div", "verdict pending", "체인에서 기록을 읽는 중…"));
    try {
      showVerification(verifyBox, record, await verifyDeparture(record.id));
    } catch (error) {
      verifyBox.replaceChildren(el("div", "verdict mismatch", error.message || String(error)));
    } finally {
      verifyBtn.disabled = false;
    }
  });

  const newBtn = el("button", "btn btn-ghost record-next", "새 출항 점검");
  newBtn.type = "button";
  newBtn.addEventListener("click", onNewChecklist);

  container.append(receipt, actions, verifyBox, newBtn);

  if (departures.length > 1) {
    const list = el("ul", "history-list");
    for (const dep of departures) {
      const pick = el("button", dep.id === record.id ? "current" : "", [
        el("span", "", formatDateTime(dep.created_at)),
        el("span", "", `${dep.passenger_count}명`),
      ]);
      pick.type = "button";
      pick.addEventListener("click", () => onSelectRecord(dep));
      list.append(el("li", "", [
        pick,
        el("span", `badge ${dep.tx_signature ? "badge-ok" : "badge-warn"}`, dep.tx_signature ? "체인 기록" : "DB에만 저장"),
      ]));
    }
    container.append(el("section", "record-history", [el("h2", "", `${yacht.name} 출항 기록 ${departures.length}건`), list]));
  }
}

function fact(label, value) {
  return el("div", "", [el("dt", "", label), el("dd", "", [value])]);
}

function compareRow(label, hash) {
  return el("div", "", [el("small", "", label), hash ? hashCode(hash) : el("p", "", "읽을 수 없음")]);
}

/** 64자리 해시를 8자씩 끊어 보여 줍니다. 공백 문자를 넣지 않아 복사하면 원래 값 그대로예요. */
function hashCode(hex) {
  return el("code", "hash", hex.match(/.{1,8}/g).map((part) => el("span", "", part)));
}

function verdict(match, okText, badText) {
  return el("div", `verdict ${match ? "match" : "mismatch"}`, match ? okText : badText);
}

function showVerification(box, record, result) {
  box.replaceChildren(
    el("h2", "", "검증 결과"),
    verdict(
      result.match,
      "일치. 저장된 기록의 해시가 체인 해시와 같아요.",
      result.chain_sha256
        ? "불일치. 저장된 기록의 해시가 체인 해시와 달라요."
        : record.tx_signature ? "체인 기록을 읽을 수 없어요." : "비교할 체인 기록이 없어요."
    ),
    el("div", "compare", [
      compareRow("마리나 DB 기록에서 계산한 해시", result.recomputed_sha256),
      compareRow("체인에 기록된 해시", result.chain_sha256),
    ])
  );
  if (!result.chain_sha256) return;

  // 데모용 위변조 시연: 승선 인원만 +1 한 원본의 해시를 같은 체인 값과 비교합니다.
  const tamperBtn = el("button", "btn tamper-btn", "승선 인원 변경 시연");
  tamperBtn.type = "button";
  const tamperHint = el("p", "muted", "인원을 1명 늘렸을 때의 해시를 계산해요. 저장된 기록은 그대로예요.");
  tamperBtn.addEventListener("click", async () => {
    const tampered = JSON.parse(record.canonical_json);
    tampered.passenger_count += 1;
    const tamperedHash = await sha256Hex(JSON.stringify(tampered));
    tamperHint.remove();
    tamperBtn.replaceWith(
      el("div", "verification-demo", [
        el("h3", "", `승선 인원 ${record.passenger_count}명에서 ${tampered.passenger_count}명으로 변경`),
        verdict(tamperedHash === result.chain_sha256, "일치", "불일치. 인원을 바꾸니 체인 해시와 달라졌어요."),
        el("div", "compare", [compareRow("변경한 인원으로 계산한 해시", tamperedHash)]),
      ])
    );
  });
  box.append(tamperBtn, tamperHint);
}
