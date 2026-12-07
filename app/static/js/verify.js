/**
 * 공개 확인 페이지(``/verify/{기록ID}``): 로그인 없이, 보는 사람의 브라우저가 직접 대조합니다.
 *
 *   ① 원본 JSON 의 SHA-256 을 이 브라우저에서 계산하고
 *   ② Solana devnet 공개 RPC 에서 그 거래의 Memo·서명 지갑·시각을 직접 읽어
 *   ③ ``domain/verdict.js`` 의 규칙으로 판정합니다.
 * 서버에서는 원본과 거래 번호, 서비스 지갑 주소만 받습니다. 판정은 서버를 믿지 않아요.
 */

import { explorerTxUrl, sha256Hex } from "./domain/canonical.js";
import { judge, parseMemo } from "./domain/verdict.js";
import { el, formatDateTime, hashCode } from "./views/dom.js";

// shortcut: devnet 공개 RPC 고정, 메인넷으로 옮기면 서버가 아닌 공개 RPC 주소를 설정으로 받기.
const RPC_URL = "https://api.devnet.solana.com";
const MEMO_PROGRAM_ID = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr";
const CHECK_LABELS = {
  manifest_checked: "승선신고서 확인",
  id_verified: "신분증 확인",
  lifejacket_worn: "구명조끼 전원 착용",
  safety_weather_briefed: "안전·기상 안내",
};
const SHEET_STATES = {
  match: ["확인됨", "ok"],
  caution: ["주의", "warn"],
  mismatch: ["확인 실패", "bad"],
  unknown: ["확인 못 함", "warn"],
};

const statusEl = document.getElementById("status");
const recordEl = document.getElementById("record");
const departureId = location.pathname.split("/")[2] || "";

const time = (value) => `${formatDateTime(value, { seconds: true })} KST`;

async function fetchOriginal() {
  const response = await fetch(`/public/departures/${encodeURIComponent(departureId)}`);
  if (response.status === 404) throw new Error("이 주소의 출항 기록이 없어요. 링크를 다시 확인해 주세요.");
  if (!response.ok) throw new Error(`기록을 불러오지 못했어요 (${response.status}).`);
  return response.json();
}

/** devnet 에서 거래를 직접 읽습니다. 아직 없거나 읽지 못하면 null (불일치로 보이면 안 돼요). */
async function readChain(signature) {
  try {
    const response = await fetch(RPC_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        jsonrpc: "2.0", id: 1, method: "getTransaction",
        params: [signature, { encoding: "jsonParsed", commitment: "confirmed", maxSupportedTransactionVersion: 0 }],
      }),
    });
    const { result: tx } = await response.json();
    if (!tx) return null;
    const { instructions, accountKeys } = tx.transaction.message;
    return {
      failed: Boolean(tx.meta?.err),
      memo: instructions.find((ix) => ix.programId === MEMO_PROGRAM_ID)?.parsed,
      signers: accountKeys.filter((key) => key.signer).map((key) => key.pubkey),
      blockTime: tx.blockTime ? new Date(tx.blockTime * 1000) : null,
    };
  } catch {
    return null;
  }
}

/** 원본 하나(출항 또는 입항)를 체인과 대조합니다. */
async function verifyRecord(canonicalJson, signature, recordedAt, serviceWallet) {
  const [hash, chain] = await Promise.all([sha256Hex(canonicalJson), signature ? readChain(signature) : null]);
  const verdict = signature
    ? judge({ chain, hash, yachtId: JSON.parse(canonicalJson).yacht_id, recordedAt, serviceWallet })
    : { kind: "unknown", text: "아직 공개 기록에 남기지 않아 확인할 수 없어요" };
  return { hash, chain, verdict, signature };
}

function fact(label, value) {
  return el("div", "", [el("dt", "", label), el("dd", "", [value])]);
}

/** 검증 상세: 지문 두 개, 올린 시각과 지갑, 탐색기 링크 */
function evidence(title, { hash, chain, signature }) {
  const onChain = parseMemo(chain?.memo);
  const wallet = el("code", "", chain?.signers.join(", ") || "-");
  const rows = [
    el("h3", "", title),
    el("div", "compare", [
      el("div", "", [el("small", "", "내 기기가 원본으로 계산한 지문(SHA-256)"), hashCode(hash)]),
      el("div", "", [el("small", "", "Solana 공개 기록에 남은 지문"), onChain ? hashCode(onChain.hash) : el("span", "", "읽지 못했어요")]),
    ]),
    el("dl", "facts", [fact("공개 기록에 남은 시각", chain?.blockTime ? time(chain.blockTime) : "-"), fact("올린 지갑", wallet)]),
  ];
  if (signature) {
    const link = el("a", "btn", "Solana 탐색기에서 보기");
    link.href = explorerTxUrl(signature);
    link.target = "_blank";
    link.rel = "noopener";
    rows.push(el("div", "record-actions", [link]));
  }
  return el("section", "evidence", rows);
}

async function main() {
  const original = await fetchOriginal();
  const record = JSON.parse(original.canonical_json);
  const arrival = original.arrival_json ? JSON.parse(original.arrival_json) : null;

  // 점검 화면과 같은 순서로, 모르는 항목은 뒤에 붙여요.
  const keys = [...Object.keys(CHECK_LABELS).filter((k) => k in record.checks), ...Object.keys(record.checks).filter((k) => !(k in CHECK_LABELS))];
  const checks = el("ul", "check-summary", keys.map((key) =>
    el("li", record.checks[key] ? "" : "is-missing", [CHECK_LABELS[key] || key, el("span", "", record.checks[key] ? "완료" : "미완료")])
  ));
  const facts = [fact("승선 인원", record.capacity ? `${record.passenger_count}명 / 정원 ${record.capacity}명` : `${record.passenger_count}명`)];
  if (arrival) facts.push(fact("입항", formatDateTime(arrival.arrived_at)));
  else if (record.capacity) facts.push(fact("입항", "아직 기록 없음"));

  const stateEl = el("p", "sheet-state", "확인하는 중");
  const sheet = el("section", "sheet crop", [
    el("div", "sheet-head", [el("p", "", `${original.vessel_number} 출항 전 안전조치 기록`), stateEl]),
    el("h1", "", original.yacht_name),
    el("time", "figure sheet-time", time(record.created_at)),
    el("dl", "facts", facts),
    checks,
  ]);
  sheet.querySelector("time").dateTime = record.created_at;
  const verdictEl = el("div", "verdict pending", "공개 기록과 맞대어 보는 중이에요");
  const section = el("section", "verify-box", [el("h2", "", "나중에 바꾸거나 만들지 않았나요?"), verdictEl]);
  recordEl.replaceChildren(sheet, section);

  const [departed, arrived] = await Promise.all([
    verifyRecord(original.canonical_json, original.tx_signature, record.created_at, original.service_wallet),
    arrival && verifyRecord(original.arrival_json, original.arrival_tx_signature, arrival.arrived_at, original.service_wallet),
  ]);

  const [label, tone] = SHEET_STATES[departed.verdict.kind];
  stateEl.textContent = label;
  sheet.classList.add(tone);
  verdictEl.className = `verdict ${departed.verdict.kind}`;
  verdictEl.textContent = departed.verdict.text;

  if (arrived) {
    // 다른 출항의 입항을 가져다 붙였는지도 봐요.
    const linked = arrival.departure_id === original.id && arrival.departure_sha256 === departed.hash;
    const verdict = linked ? arrived.verdict : { kind: "mismatch", text: "이 출항의 입항 기록이 아니에요" };
    section.append(el("div", `verdict ${verdict.kind}`, `입항 기록: ${verdict.text}`));
  }
  if (departed.verdict.kind === "unknown" && original.tx_signature) {
    section.append(el("p", "muted verdict-note", "방금 저장한 기록이라면 잠시 뒤 새로고침해 주세요."));
  }

  const details = el("details", "raw", [
    el("summary", "", "검증 상세"),
    el("p", "", "Ahoy Marina 서버의 판정을 쓰지 않고, 내 기기가 지문을 계산해 누구나 볼 수 있는 Solana 공개 기록과 비교해요. 지금은 시험용 네트워크(devnet)를 써요."),
    evidence("출항 기록", departed),
  ]);
  if (arrived) details.append(evidence("입항 기록", arrived));
  const onChain = parseMemo(departed.chain?.memo);
  if (onChain?.hash === departed.hash) details.append(tamperDemo(record, onChain.hash));
  details.append(el("h3", "", "원본 데이터"), el("pre", "", original.canonical_json));
  if (arrival) details.append(el("pre", "", original.arrival_json));
  section.append(details);
}

/** 시연: 승선 인원 1명만 바꾼 원본의 지문이 체인 값과 어떻게 달라지는지 보여 줍니다. */
function tamperDemo(record, chainHash) {
  const box = el("div", "verification-demo");
  const button = el("button", "btn", "시연: 인원을 1명 바꿔 계산해 보기");
  button.type = "button";
  button.addEventListener("click", async () => {
    const tampered = { ...record, passenger_count: record.passenger_count + 1 };
    const tamperedHash = await sha256Hex(JSON.stringify(tampered));
    box.replaceChildren(
      el("h3", "", `시연: 승선 인원 ${record.passenger_count}명을 ${tampered.passenger_count}명으로 고치면`),
      el("div", "compare", [
        el("div", "", [el("small", "", "공개 기록에 남은 지문"), hashCode(chainHash)]),
        el("div", "", [el("small", "", "고친 원본의 지문"), hashCode(tamperedHash)]),
      ]),
      el("div", `verdict ${tamperedHash === chainHash ? "match" : "mismatch"}`, "지문이 달라져요. 기록을 고치면 바로 드러나요"),
      el("p", "muted", "시연일 뿐, 저장된 기록은 바뀌지 않았어요.")
    );
  });
  box.append(button);
  return box;
}

main().catch((error) => {
  recordEl.replaceChildren(el("div", "screen-title", [el("h1", "", "출항 안전 기록 확인")]));
  statusEl.textContent = error.message || String(error);
  statusEl.className = "status-banner error";
});
