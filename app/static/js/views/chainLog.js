/**
 * 관리자 "체인 기록" 화면: 이 요트에서 체인에 올린 것을 최신순으로 모아, DB 원본과 체인 값을 나란히 보여 줍니다.
 *
 * 탐색기에는 해시만 보여서, 무엇의 해시인지 여기서 원본과 맞대어 봅니다.
 * 체인 값은 우리 서버가 아니라 이 브라우저가 Solana devnet 에서 직접 읽어요.
 */

import { readChain } from "../api/solana.js";
import { explorerTxUrl, sha256Hex } from "../domain/canonical.js";
import { el, formatDateTime } from "./dom.js";

function capacityTitle(before, now) {
  if (before === undefined) return `정원 ${now}명 등록`;
  return before === now ? `정원 ${now}명 다시 저장` : `정원 ${before}명 → ${now}명`;
}

/** 체인에 올린 일들. ``original`` 은 해시한 원본 문자열, ``plain`` 은 숫자 그대로 올린 정원 */
function entriesOf(yacht) {
  const capacities = yacht.capacity_changes.map((change, index) => ({
    title: capacityTitle(yacht.capacity_changes[index - 1]?.capacity, change.capacity),
    at: change.changed_at,
    signature: change.tx_signature,
    plain: `ahoy:v1:capacity:${yacht.id}:${change.capacity}`,
    data: { yacht_id: yacht.id, name: yacht.name, vessel_number: yacht.vessel_number, capacity: change.capacity, saved_at: change.changed_at },
  }));
  const documents = yacht.documents.filter((doc) => doc.canonical_json).map((doc) => ({
    title: `서류 ${doc.kind} ${doc.file_name || ""}`.trim(), at: doc.created_at, signature: doc.tx_signature, original: doc.canonical_json,
  }));
  const departures = yacht.departures.flatMap((dep) => [
    { title: `출항 ${dep.passenger_count}명`, at: dep.created_at, signature: dep.tx_signature, original: dep.canonical_json },
    ...(dep.arrival_json ? [{ title: "입항", at: dep.arrived_at, signature: dep.arrival_tx_signature, original: dep.arrival_json }] : []),
  ]);
  // 시각을 모르는 예전 정원은 맨 아래로. 같은 시각이면 나중에 저장한 것이 위로 와요.
  return [...capacities, ...documents, ...departures].reverse().sort((a, b) => (b.at || "").localeCompare(a.at || ""));
}

function block(label, node) {
  return el("div", "", [el("small", "", label), node]);
}

async function renderEvidence(body, yacht, entry) {
  body.replaceChildren(el("p", "muted", "Solana에서 읽는 중이에요"));
  const hash = entry.original ? await sha256Hex(entry.original) : null;
  const expected = entry.plain || `ahoy:v1:${yacht.id}:${hash}`;
  const chain = entry.signature ? await readChain(entry.signature) : null;
  const memo = chain && !chain.failed ? chain.memo : null;

  let verdict = ["unknown", entry.signature ? "Solana에서 아직 읽지 못했어요. 잠시 뒤 다시 펼쳐 주세요" : "아직 체인에 올리지 못한 기록이에요"];
  if (memo) verdict = memo === expected ? ["match", "일치해요. DB의 값과 체인의 값이 같아요"] : ["mismatch", "일치하지 않아요. DB의 값이 바뀌었어요"];

  const compare = el("div", "compare", [
    block(hash ? "DB에 저장된 원본" : "DB에 저장된 값 (체인에는 요트 ID와 정원만 올라가요)", el("pre", "", JSON.stringify(entry.data || JSON.parse(entry.original), null, 2))),
    block(hash ? "이 원본의 지문(SHA-256)으로 만든 값" : "이 정원으로 만든 값", el("code", "", expected)),
    block("Solana 체인에 남은 값", el("code", "", memo || "-")),
  ]);
  body.replaceChildren(el("div", `verdict ${verdict[0]}`, verdict[1]), compare);
  if (chain?.blockTime) body.append(el("p", "muted", `체인에 남은 시각 ${formatDateTime(chain.blockTime, { seconds: true })}`));
  if (entry.signature) {
    const link = el("a", "btn", "Solana 탐색기에서 보기");
    link.href = explorerTxUrl(entry.signature);
    link.target = "_blank";
    link.rel = "noopener";
    body.append(link);
  }
}

export function renderChainLog(container, yacht) {
  const entries = entriesOf(yacht);
  if (!entries.length) {
    container.replaceChildren(el("p", "empty", "아직 체인에 올린 기록이 없어요"));
    return;
  }
  container.replaceChildren(...entries.map((entry) => {
    const body = el("div", "chain-entry-body");
    const details = el("details", "chain-entry", [
      el("summary", "", [
        el("strong", "", entry.title),
        el("span", "", entry.at ? formatDateTime(entry.at, { seconds: true }) : "이력을 남기기 전에 저장"),
        el("span", `badge ${entry.signature ? "badge-ok" : "badge-warn"}`, entry.signature ? "체인에 올림" : "체인에 없음"),
      ]),
      body,
    ]);
    details.addEventListener("toggle", () => {
      if (details.open) renderEvidence(body, yacht, entry).catch((error) => { body.textContent = error.message || String(error); });
    });
    return details;
  }));
}
