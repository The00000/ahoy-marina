/**
 * 관리자 "위변조 확인" 화면: 이 요트에서 체인에 올린 것을 최신순으로 모아, DB 원본과 체인 값을 나란히 보여 줍니다.
 *
 * 탐색기에는 해시만 보여서, 무엇의 해시인지 여기서 원본과 맞대어 봅니다.
 * 체인 값은 우리 서버가 아니라 이 브라우저가 Solana devnet 에서 직접 읽어요.
 * [검증하기]를 누르면 DB 를 새로 읽어 줄마다 비교하고, 체인에는 있는데 DB 에 없는 기록(지운 기록)도 찾습니다.
 */

import { getYachtHistory } from "../api/client.js";
import { readChain, readWalletMemos } from "../api/solana.js";
import { explorerTxUrl, sha256Hex } from "../domain/canonical.js";
import { missingFromDb } from "../domain/verdict.js";
import { el, formatDateTime } from "./dom.js";

function capacityTitle(before, now) {
  if (before === undefined) return `정원 ${now}명 등록`;
  return before === now ? `정원 ${now}명 다시 저장` : `정원 ${before}명 → ${now}명`;
}

/** 승객이 남긴 인원 한 줄. 취소하면 음수 기록이 하나 더 쌓여요. */
export function passengerEntry(count) {
  const { people } = JSON.parse(count.canonical_json);
  return {
    title: people > 0 ? `승객이 남긴 인원 ${people}명` : `승객이 ${-people}명 취소`,
    at: count.created_at,
    signature: count.tx_signature,
    original: count.canonical_json,
  };
}

/** 토큰을 발행한 거래에 정원과 등록 원본의 지문이 함께 있어요. */
function registrationEntry(yacht) {
  const registered = JSON.parse(yacht.registration_json);
  return {
    title: `요트 등록과 토큰 발행, 정원 ${registered.capacity}명`,
    at: registered.created_at,
    signature: yacht.registration_tx_signature,
    original: yacht.registration_json,
    memo: (hash) => `ahoy:v1:yacht:${yacht.id}:capacity:${registered.capacity}:${hash}`,
    // 원본은 그대로 두고 화면에 쓰는 이름만 바꿔도 드러나게 해요. 정원은 바꿀 수 있는 값이라 빼요.
    changed: ["name", "vessel_number", "owner_name"].some((key) => registered[key] !== yacht[key]),
  };
}

/** 체인에 올린 일들. ``original`` 은 해시한 원본 문자열, ``data`` 는 해시하지 않고 숫자 그대로 올린 정원 */
function entriesOf(yacht) {
  const capacities = yacht.capacity_changes.map((change, index) => ({
    title: capacityTitle(yacht.capacity_changes[index - 1]?.capacity, change.capacity),
    at: change.changed_at,
    signature: change.tx_signature,
    memo: () => `ahoy:v1:capacity:${yacht.id}:${change.capacity}`,
    data: { yacht_id: yacht.id, name: yacht.name, vessel_number: yacht.vessel_number, capacity: change.capacity, saved_at: change.changed_at },
  }));
  // 첫 정원은 토큰 발행 거래에 들어 있어 등록 줄 하나로 보여요.
  if (yacht.registration_json) capacities[0] = registrationEntry(yacht);
  const documents = yacht.documents.filter((doc) => doc.canonical_json).map((doc) => ({
    title: `서류 ${doc.kind} ${doc.file_name || ""}`.trim(), at: doc.created_at, signature: doc.tx_signature, original: doc.canonical_json,
  }));
  const departures = yacht.departures.flatMap((dep) => [
    { title: `출항 ${dep.passenger_count}명`, at: dep.created_at, signature: dep.tx_signature, original: dep.canonical_json },
    ...(dep.arrival_json ? [{ title: "입항", at: dep.arrived_at, signature: dep.arrival_tx_signature, original: dep.arrival_json }] : []),
  ]);
  // 시각을 모르는 예전 정원은 맨 아래로. 같은 시각이면 나중에 저장한 것이 위로 와요.
  return [...capacities, ...documents, ...departures, ...yacht.passenger_counts.map(passengerEntry)]
    .reverse().sort((a, b) => (b.at || "").localeCompare(a.at || ""));
}

function block(label, node) {
  return el("div", "", [el("small", "", label), node]);
}

/** DB 값으로 만든 메모와 체인의 메모를 비교합니다. 검증하며 읽어 둔 거래(``entry.chain``)가 있으면 다시 읽지 않아요. */
async function checkEntry(yachtId, entry) {
  const hash = entry.original ? await sha256Hex(entry.original) : null;
  const expected = entry.memo ? entry.memo(hash) : `ahoy:v1:${yachtId}:${hash}`;
  const chain = entry.chain || (entry.signature ? await readChain(entry.signature) : null);
  const memo = chain && !chain.failed ? chain.memo : null;

  let verdict = ["unknown", entry.signature ? "Solana에서 아직 읽지 못했어요. 잠시 뒤 다시 펼쳐 주세요" : "아직 체인에 올리지 못한 기록이에요"];
  if (memo) verdict = memo === expected ? ["match", "일치해요. DB의 값과 체인의 값이 같아요"] : ["mismatch", "일치하지 않아요. DB의 값이 바뀌었어요"];
  if (entry.changed) verdict = ["mismatch", "일치하지 않아요. 지금 요트 이름, 선박번호나 선주가 등록 원본과 달라요"];
  return { hash, expected, chain, memo, verdict };
}

async function renderEvidence(body, yachtId, entry) {
  body.replaceChildren(el("p", "muted", "Solana에서 읽는 중이에요"));
  const { hash, expected, chain, memo, verdict } = await checkEntry(yachtId, entry);

  const compare = el("div", "compare", [
    block(hash ? "DB에 저장된 원본" : "DB에 저장된 값 (체인에는 요트 ID와 정원만 올라가요)", el("pre", "", JSON.stringify(entry.data || JSON.parse(entry.original), null, 2))),
    block(hash ? "이 원본의 지문(SHA-256)을 넣어 만든 값" : "이 정원으로 만든 값", el("code", "", expected)),
    block("Solana 체인에 남은 값", el("code", "", memo || "-")),
  ]);
  body.replaceChildren(el("div", `verdict ${verdict[0]}`, verdict[1]), compare);
  if (chain?.blockTime) body.append(el("p", "muted", `체인에 남은 시각 ${formatDateTime(chain.blockTime, { seconds: true })}`));
  if (entry.signature) body.append(explorerLink(entry.signature));
}

function explorerLink(signature) {
  const link = el("a", "btn", "Solana 탐색기에서 보기");
  link.href = explorerTxUrl(signature);
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

/** 펼치면 원본과 체인 값을 비교하는 한 줄 */
export function chainEntry(yachtId, entry) {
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
    if (details.open) renderEvidence(body, yachtId, entry).catch((error) => { body.textContent = error.message || String(error); });
  });
  return details;
}

const BADGES = { match: ["badge-ok", "일치"], mismatch: ["badge-bad", "불일치"], unknown: ["badge-warn", "확인 못 함"] };
// 눈으로 따라갈 수 있게 한 건씩 넘겨요. 기록이 많아도 전체가 5초를 넘지 않게 합니다.
const pause = (count) => new Promise((resolve) => { setTimeout(resolve, Math.min(400, 5000 / count)); });

function showResult(resultEl, kind, title, lines) {
  resultEl.className = `check-result verdict ${kind}`;
  resultEl.replaceChildren(el("h2", "", title), ...lines.map((line) => (typeof line === "string" ? el("p", "", line) : line)));
}

/** 체인에는 있는데 DB 에 없는 기록. 무슨 내용이었는지는 몰라도, 있었다는 사실과 시각은 남아 있어요. */
function missingRow(tx) {
  return el("details", "chain-entry", [
    el("summary", "", [
      el("strong", "", "DB에서 사라진 기록"),
      el("span", "", tx.blockTime ? `${formatDateTime(tx.blockTime, { seconds: true })}에 Solana에 남김` : "시각을 모르는 기록"),
      el("span", "badge badge-bad", "DB에 없음"),
    ]),
    el("div", "chain-entry-body", [
      el("div", "compare", [block("DB에 저장된 원본", el("code", "", "없음")), block("Solana 체인에 남은 값", el("code", "", tx.memo))]),
      explorerLink(tx.signature),
    ]),
  ]);
}

async function runCheck(yacht, listEl, resultEl, progressEl) {
  showResult(resultEl, "pending", "Solana에 남은 기록을 읽고 있어요", []);
  const transactions = yacht.service_wallet ? await readWalletMemos(yacht.service_wallet) : null;
  if (!transactions) {
    showResult(resultEl, "unknown", "검증하지 못했어요", ["Solana에서 기록을 읽지 못했어요. 잠시 뒤 다시 눌러 주세요."]);
    return;
  }
  // 체인을 읽는 사이 새로 저장한 기록을 지운 것으로 보지 않게, DB 를 나중에 읽어요.
  const latest = await getYachtHistory(yacht.id);
  const onChain = new Map(transactions.map((tx) => [tx.signature, tx]));
  const entries = entriesOf(latest);
  const rows = entries.map((entry) => {
    entry.chain = onChain.get(entry.signature);
    return chainEntry(latest.id, entry);
  });
  listEl.replaceChildren(...rows);
  Object.assign(progressEl, { max: entries.length, value: 0, hidden: false });

  const found = { match: [], mismatch: [], unknown: [] };
  for (const [index, entry] of entries.entries()) {
    showResult(resultEl, "pending", `${index + 1} / ${entries.length} 비교하는 중`, [entry.title]);
    const [{ verdict: [kind] }] = await Promise.all([checkEntry(latest.id, entry), pause(entries.length)]);
    found[kind].push(entry);
    const [className, text] = BADGES[kind];
    const badge = rows[index].querySelector(".badge");
    badge.className = `badge ${className}`;
    badge.textContent = text;
    rows[index].classList.add(`is-${kind}`);
    progressEl.value = index + 1;
  }
  const missing = missingFromDb(transactions, latest);
  listEl.prepend(...missing.map(missingRow));
  progressEl.hidden = true;

  const unchecked = found.unknown.length ? [`${found.unknown.length}건은 Solana에서 읽지 못했거나 올리지 못한 기록이라 확인하지 못했어요.`] : [];
  if (found.mismatch.length || missing.length) {
    showResult(resultEl, "mismatch", "위변조를 찾았어요", [
      el("ul", "", [
        ...found.mismatch.map((entry) => el("li", "", `${entry.title}: DB의 값이 바뀌었어요`)),
        ...(missing.length ? [el("li", "", `DB에서 사라진 기록 ${missing.length}건: Solana에는 남아 있어요`)] : []),
      ]),
      ...unchecked,
    ]);
    rows.forEach((row, index) => { row.open = found.mismatch.includes(entries[index]); });
  } else if (found.match.length) {
    showResult(resultEl, "match", "위변조가 없어요", [`기록 ${found.match.length}건이 Solana에 남은 값과 같아요.`, ...unchecked]);
  } else {
    showResult(resultEl, "unknown", "확인할 수 있는 기록이 없어요", unchecked);
  }
}

export function renderChainLog(container, yacht) {
  const entries = entriesOf(yacht);
  const listEl = el("div", "chain-log", entries.map((entry) => chainEntry(yacht.id, entry)));
  const resultEl = el("div", "check-result");
  resultEl.setAttribute("role", "status");
  const progressEl = el("progress", "progress-bar");
  progressEl.hidden = true;
  progressEl.setAttribute("aria-label", "검증 진행");
  const start = el("button", "btn btn-primary check-start", "위변조 검증하기");
  start.type = "button";
  start.addEventListener("click", async () => {
    start.disabled = true;
    start.textContent = "검증하는 중";
    try {
      await runCheck(yacht, listEl, resultEl, progressEl);
    } catch (error) {
      progressEl.hidden = true;
      showResult(resultEl, "unknown", "검증하지 못했어요", [error.message || String(error)]);
    }
    start.disabled = false;
    start.textContent = "다시 검증하기";
  });
  const note = yacht.registration_json
    ? []
    : [el("p", "empty", "이 요트는 등록 정보를 체인에 함께 남기기 전에 등록했어요. 새로 등록하는 요트부터 등록 원본이 보여요.")];
  container.replaceChildren(start, progressEl, resultEl, listEl, ...note);
}
