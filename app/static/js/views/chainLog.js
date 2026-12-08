/**
 * 관리자 "위변조 확인" 화면: 이 요트에서 체인에 올린 것을 최신순으로 모아, DB 원본과 체인 값을 나란히 보여 줍니다.
 *
 * 탐색기에는 해시만 보여서, 무엇의 해시인지 여기서 원본과 맞대어 봅니다.
 * 체인 값은 우리 서버가 아니라 이 브라우저가 Solana devnet 에서 직접 읽어요.
 * 체인에는 있는데 DB 에 없는 기록(지운 기록)도 찾아 맨 위에 보여 줍니다.
 *
 * 서버가 시연을 켜 두면(``yacht.demo``) 줄 안에서 실제 DB 값을 바꾸거나 지웠다가 되돌릴 수 있어요.
 */

import { demoChange, demoDelete, demoRestore, getYachtHistory } from "../api/client.js";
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
    demo: { id: yacht.id, label: "정원", suggest: registered.capacity + 2 },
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
    { title: `출항 ${dep.passenger_count}명`, at: dep.created_at, signature: dep.tx_signature, original: dep.canonical_json,
      demo: { id: dep.id, label: "승선 인원", suggest: Math.max(1, dep.crew_count || 0, dep.passenger_count - 2), canDelete: true } },
    ...(dep.arrival_json ? [{ title: "입항", at: dep.arrived_at, signature: dep.arrival_tx_signature, original: dep.arrival_json }] : []),
  ]);
  // 시각을 모르는 예전 정원은 맨 아래로. 같은 시각이면 나중에 저장한 것이 위로 와요.
  return [...capacities, ...documents, ...departures, ...yacht.passenger_counts.map(passengerEntry)]
    .reverse().sort((a, b) => (b.at || "").localeCompare(a.at || ""));
}

function block(label, node) {
  return el("div", "", [el("small", "", label), node]);
}

async function renderEvidence(body, yachtId, entry) {
  body.replaceChildren(el("p", "muted", "Solana에서 읽는 중이에요"));
  const hash = entry.original ? await sha256Hex(entry.original) : null;
  const expected = entry.memo ? entry.memo(hash) : `ahoy:v1:${yachtId}:${hash}`;
  const chain = entry.signature ? await readChain(entry.signature) : null;
  const memo = chain && !chain.failed ? chain.memo : null;

  let verdict = ["unknown", entry.signature ? "Solana에서 아직 읽지 못했어요. 잠시 뒤 다시 펼쳐 주세요" : "아직 체인에 올리지 못한 기록이에요"];
  if (memo) verdict = memo === expected ? ["match", "일치해요. DB의 값과 체인의 값이 같아요"] : ["mismatch", "일치하지 않아요. DB의 값이 바뀌었어요"];
  if (entry.changed) verdict = ["mismatch", "일치하지 않아요. 지금 요트 이름, 선박번호나 선주가 등록 원본과 달라요"];

  const compare = el("div", "compare", [
    block(hash ? "DB에 저장된 원본" : "DB에 저장된 값 (체인에는 요트 ID와 정원만 올라가요)", el("pre", "", JSON.stringify(entry.data || JSON.parse(entry.original), null, 2))),
    block(hash ? "이 원본의 지문(SHA-256)을 넣어 만든 값" : "이 정원으로 만든 값", el("code", "", expected)),
    block("Solana 체인에 남은 값", el("code", "", memo || "-")),
  ]);
  body.replaceChildren(el("div", `verdict ${verdict[0]}`, verdict[1]), ...(entry.demoBox ? [entry.demoBox()] : []), compare);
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

function button(text, onClick) {
  const node = el("button", "btn", text);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

/** 시연 요청을 보내고 화면을 새로 그립니다. 실패하면 이유를 버튼 아래에 적어요. */
async function runDemo(box, request, reload) {
  const buttons = box.querySelectorAll("button");
  buttons.forEach((node) => { node.disabled = true; });
  box.querySelector(".demo-error")?.remove();
  try {
    await request();
    await reload();
  } catch (error) {
    const message = el("p", "demo-error is-missing", error.message || String(error));
    message.setAttribute("role", "alert");
    box.append(message);
    buttons.forEach((node) => { node.disabled = false; });
  }
}

/** 시연: 이 줄의 DB 값만 바꾸거나 지우기. 이미 바꿔 두었으면 되돌리기. */
function demoBox({ id, label, suggest, canDelete }, changed, reload) {
  const box = el("div", "verification-demo");
  const run = (request) => () => runDemo(box, request, reload);
  if (changed) {
    box.append(
      el("h3", "", "시연: DB 값을 몰래 바꿔 둔 상태예요"),
      button("원래 값으로 되돌리기", run(() => demoRestore(id)))
    );
    return box;
  }
  const input = el("input", "");
  Object.assign(input, { type: "number", inputMode: "numeric", min: 1, max: 200, value: suggest });
  box.append(
    el("h3", "", "시연: DB를 몰래 고쳐 보기"),
    el("p", "muted", "우리 서버의 DB가 실제로 바뀌어요. Solana에 남은 값은 그대로예요."),
    el("label", "field", [`${label}을 이 숫자로`, input]),
    el("div", "demo-actions", [
      button(`${label} 바꾸기`, run(() => demoChange(id, Number(input.value)))),
      ...(canDelete ? [button("이 기록 지우기", run(() => demoDelete(id)))] : []),
    ])
  );
  return box;
}

/** 체인에는 있는데 DB 에 없는 기록. 무슨 내용이었는지는 몰라도, 있었다는 사실과 시각은 남아 있어요. */
async function renderMissing(container, yacht, reload) {
  const deleted = (yacht.demo || []).filter((item) => item.deleted);
  if (deleted.length) {
    const box = el("div", "verification-demo", [el("h3", "", "시연: DB에서 기록을 지운 상태예요")]);
    box.append(...deleted.map((item) => button(
      `${formatDateTime(item.created_at)} 출항 되돌리기`, () => runDemo(box, () => demoRestore(item.record_id), reload(item.record_id))
    )));
    container.append(box);
  }
  if (!yacht.service_wallet) return;
  const transactions = await readWalletMemos(yacht.service_wallet);
  if (!transactions) {
    container.prepend(el("p", "muted", "Solana 목록을 읽지 못해, 지운 기록이 있는지는 확인하지 못했어요."));
    return;
  }
  // 체인을 읽는 사이 새로 저장한 기록을 지운 것으로 보지 않게, DB 를 나중에 다시 읽어요.
  const missing = missingFromDb(transactions, await getYachtHistory(yacht.id));
  if (!missing.length) return;
  container.prepend(
    el("div", "verdict mismatch", `DB에서 사라진 기록이 ${missing.length}건 있어요. Solana에는 남아 있어요`),
    el("ul", "missing-list", missing.map((tx) => el("li", "", [
      el("strong", "", tx.blockTime ? `${formatDateTime(tx.blockTime, { seconds: true })}에 남긴 기록` : "시각을 모르는 기록"),
      el("code", "", tx.memo),
      explorerLink(tx.signature),
    ])))
  );
}

/** @param {string} [openId] 시연으로 방금 바꾼 기록. 다시 그린 뒤 그 줄을 펼쳐 둬요. */
export function renderChainLog(container, yacht, openId) {
  const reload = (id) => async () => {
    const latest = await getYachtHistory(yacht.id);
    if (container.contains(missingEl)) renderChainLog(container, latest, id);
  };
  const missingEl = el("div", "missing");
  const rows = entriesOf(yacht).map((entry) => {
    const { demo } = entry;
    if (yacht.demo && demo && entry.signature) {
      entry.demoBox = () => demoBox(demo, yacht.demo.some((item) => item.record_id === demo.id), reload(demo.id));
    }
    const row = chainEntry(yacht.id, entry);
    row.open = Boolean(openId) && demo?.id === openId;
    return row;
  });
  if (!yacht.registration_json) {
    rows.push(el("p", "empty", "이 요트는 등록 정보를 체인에 함께 남기기 전에 등록했어요. 새로 등록하는 요트부터 등록 원본이 보여요."));
  }
  container.replaceChildren(missingEl, ...rows);
  // 새로 그려도 바뀐 판정이 보이게 그 줄로 데려가요. 지운 기록은 줄이 없으니 맨 위 안내로 가요.
  if (openId) (rows.find((row) => row.open) || missingEl).scrollIntoView();
  renderMissing(missingEl, yacht, reload).catch(() => {});
}
