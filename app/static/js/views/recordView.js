/**
 * ③ 기록 확인 화면: 박제 결과(시각·해시·탐색기 링크)와 [원본과 대조].
 *
 * 대조는 서버가 DB 원본으로 해시를 다시 계산해 체인 Memo 해시와 비교합니다.
 * "원본 1글자 바꿔 보기"는 승선 인원을 +1 한 원본의 해시를 브라우저에서 계산해
 * 같은 체인 해시와 비교하므로, 조작하면 빨간색이 되는 것을 보여 줍니다.
 */

import { verifyDeparture } from "../api/client.js";
import { explorerTxUrl, sha256Hex, shortHash } from "../domain/canonical.js";
import { el, formatDateTime } from "./dom.js";

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {object|null} record
 * @param {Array<object>} departures
 * @param {{ onBackToList: () => void, onNewChecklist: () => void, onSelectRecord: (rec: object) => void }} handlers
 */
export function renderRecordView(container, yacht, record, departures, { onBackToList, onNewChecklist, onSelectRecord }) {
  const listBtn = el("button", "btn btn-ghost", "← 요트 목록");
  listBtn.type = "button";
  listBtn.addEventListener("click", onBackToList);
  container.replaceChildren(listBtn);

  if (!record) {
    container.append(el("div", "panel", [el("p", "", "아직 출항 기록이 없어요.")]));
    return;
  }

  const onChain = Boolean(record.tx_signature);
  const hero = el("section", `panel result-hero ${onChain ? "ok" : "warn"}`, [
    el("div", "icon", onChain ? "✅" : "⚠️"),
    el("h2", "", onChain ? "박제 완료" : "로컬에만 저장됨"),
    el("time", "", formatDateTime(record.created_at)),
    el("dl", "facts", [
      fact("요트", `${yacht.name} ⛵`),
      fact("승선 인원", `${record.passenger_count}명`),
      fact("점검자", record.inspector_name || "-"),
      fact("해시", el("span", "mono", shortHash(record.sha256))),
    ]),
  ]);
  hero.querySelector("time").dateTime = record.created_at;

  const explorer = el("a", "btn btn-block", "🔎 탐색기에서 보기");
  if (onChain) {
    explorer.href = explorerTxUrl(record.tx_signature);
    explorer.target = "_blank";
    explorer.rel = "noopener";
  } else {
    explorer.setAttribute("aria-disabled", "true");
    explorer.style.opacity = "0.45";
  }

  const verifyBtn = el("button", "btn btn-primary btn-xl btn-block", "원본과 대조");
  verifyBtn.type = "button";
  const verifyBox = el("section", "panel verify-box hidden");
  verifyBtn.addEventListener("click", async () => {
    verifyBtn.disabled = true;
    verifyBox.classList.remove("hidden");
    verifyBox.replaceChildren(el("div", "verdict pending", "⛓ 체인에서 기록을 읽는 중…"));
    try {
      showVerification(verifyBox, record, await verifyDeparture(record.id));
    } catch (error) {
      verifyBox.replaceChildren(el("div", "verdict mismatch", error.message || String(error)));
    } finally {
      verifyBtn.disabled = false;
    }
  });

  const newBtn = el("button", "btn btn-ghost btn-block", "+ 새 출항 체크");
  newBtn.type = "button";
  newBtn.addEventListener("click", onNewChecklist);

  container.append(hero, el("div", "btn-stack", [verifyBtn, explorer]), verifyBox, newBtn);

  if (departures.length > 1) {
    const list = el("ul", "history-list");
    for (const dep of departures) {
      const pick = el("button", dep.id === record.id ? "current" : "", `${formatDateTime(dep.created_at)} · ${dep.passenger_count}명`);
      pick.type = "button";
      pick.addEventListener("click", () => onSelectRecord(dep));
      list.append(el("li", "", [pick, el("span", `badge ${dep.tx_signature ? "badge-ok" : "badge-warn"}`, dep.tx_signature ? "박제" : "로컬")]));
    }
    container.append(el("section", "panel", [el("h3", "", `${yacht.name} 출항 기록 ${departures.length}건`), list]));
  }
}

function fact(label, value) {
  return el("div", "", [el("dt", "", label), el("dd", "", [value])]);
}

function compareRow(label, hash) {
  return el("div", "", [el("small", "", label), el("span", "mono", hash ? shortHash(hash) : "읽을 수 없음")]);
}

function verdict(match, okText, badText) {
  return el("div", `verdict ${match ? "match" : "mismatch"}`, match ? okText : badText);
}

function showVerification(box, record, result) {
  box.replaceChildren(
    el("h3", "", "원본 대조"),
    el("div", "compare", [
      compareRow("마리나 DB 원본으로 다시 계산", result.recomputed_sha256),
      compareRow("체인(devnet)에 기록된 값", result.chain_sha256),
    ]),
    verdict(
      result.match,
      "✅ 일치 — 기록 후 바뀌지 않았어요",
      result.chain_sha256 ? "❌ 불일치 — 원본이 조작됐어요" : "⚠️ 체인 기록을 읽을 수 없어요"
    )
  );
  if (!result.chain_sha256) return;

  // 데모용 위변조 시연: 승선 인원만 +1 한 원본의 해시를 같은 체인 값과 비교합니다.
  const tamperBtn = el("button", "btn btn-block", "🧪 원본 1글자 바꿔 보기 (승선 인원 +1)");
  tamperBtn.type = "button";
  tamperBtn.style.marginTop = "0.75rem";
  tamperBtn.addEventListener("click", async () => {
    const tampered = JSON.parse(record.canonical_json);
    tampered.passenger_count += 1;
    const tamperedHash = await sha256Hex(JSON.stringify(tampered));
    tamperBtn.replaceWith(
      el("div", "compare", [
        compareRow(`조작한 원본 (${record.passenger_count}명 → ${tampered.passenger_count}명)`, tamperedHash),
        compareRow("체인(devnet)에 기록된 값", result.chain_sha256),
      ]),
      verdict(tamperedHash === result.chain_sha256, "✅ 일치", "❌ 불일치 — 1글자만 바꿔도 체인 값과 달라져요")
    );
  });
  box.append(tamperBtn);
}
