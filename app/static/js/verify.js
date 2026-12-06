/**
 * 공개 확인 페이지(``/verify/{기록ID}``): 로그인 없이 누구나 엽니다.
 *
 * 마리나 서버에서는 원본 JSON 과 트랜잭션 서명만 받습니다. 판정은 서버를 믿지 않도록
 *   ① 이 브라우저가 원본의 SHA-256 을 계산하고
 *   ② Solana devnet 공개 RPC 에서 그 트랜잭션의 Memo 를 직접 읽어
 * 둘을 비교합니다. 화면의 체크 내용도 해시를 계산한 바로 그 원본에서 꺼냅니다.
 */

import { explorerTxUrl, sha256Hex } from "./domain/canonical.js";
import { el, formatDateTime, hashCode } from "./views/dom.js";

const formatKst = (date) => formatDateTime(date, { seconds: true });

// shortcut: devnet 공개 RPC 고정, 메인넷으로 옮기면 서버가 아닌 공개 RPC 주소를 설정으로 받기.
const RPC_URL = "https://api.devnet.solana.com";
const MEMO_PROGRAM_ID = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr";
const MEMO_PATTERN = /^ahoy:v1:([^:]+):([0-9a-f]{64})$/;
const CHECK_LABELS = {
  manifest_checked: "승선신고서 확인",
  id_verified: "신분증 확인",
  lifejacket_worn: "구명조끼 전원 착용",
  safety_weather_briefed: "안전·기상 안내",
};

const statusEl = document.getElementById("status");
const recordEl = document.getElementById("record");
const departureId = location.pathname.split("/")[2] || "";

async function fetchOriginal() {
  const response = await fetch(`/public/departures/${encodeURIComponent(departureId)}`);
  if (response.status === 404) throw new Error("이 주소의 출항 기록이 없어요. 링크를 다시 확인해 주세요.");
  if (!response.ok) throw new Error(`기록을 불러오지 못했어요 (${response.status}).`);
  return response.json();
}

/** devnet 에서 트랜잭션을 직접 읽어 Memo 와 블록 시각을 돌려줍니다. 없으면 null. */
async function readChainMemo(signature) {
  const response = await fetch(RPC_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      jsonrpc: "2.0", id: 1, method: "getTransaction",
      params: [signature, { encoding: "jsonParsed", commitment: "confirmed", maxSupportedTransactionVersion: 0 }],
    }),
  });
  const body = await response.json();
  if (body.error) throw new Error(body.error.message || "RPC 오류");
  const tx = body.result;
  if (!tx) return null;
  const memo = tx.transaction.message.instructions.find((ix) => ix.programId === MEMO_PROGRAM_ID);
  return memo ? { memo: memo.parsed, blockTime: tx.blockTime ? new Date(tx.blockTime * 1000) : null } : null;
}

function step(label, source) {
  const value = el("div", "step-value", "기다리는 중");
  const node = el("li", "", [el("p", "", [el("strong", "", label), el("span", "", source)]), value]);
  return {
    node,
    set(content, state = "") {
      node.className = state;
      value.replaceChildren(...(Array.isArray(content) ? content : [content]));
    },
  };
}

function fact(label, value) {
  return el("div", "", [el("dt", "", label), el("dd", "", [value])]);
}

async function main() {
  const original = await fetchOriginal();
  const record = JSON.parse(original.canonical_json);
  const recordedAt = new Date(record.created_at);

  // 점검 화면과 같은 순서로, 모르는 항목은 뒤에 붙여요.
  const keys = [...Object.keys(CHECK_LABELS).filter((k) => k in record.checks), ...Object.keys(record.checks).filter((k) => !(k in CHECK_LABELS))];
  const checks = el("ul", "check-summary", keys.map((key) => [key, record.checks[key]]).map(([key, done]) =>
    el("li", done ? "" : "is-missing", [CHECK_LABELS[key] || key, el("span", "", done ? "완료" : "미완료")])
  ));

  const stateEl = el("p", "sheet-state", "체인과 대조하는 중");
  const sheet = el("section", "sheet crop", [
    el("div", "sheet-head", [el("p", "", `${original.vessel_number} 출항 전 안전조치 기록`), stateEl]),
    el("h1", "", original.yacht_name),
    el("time", "figure sheet-time", `${formatKst(recordedAt)} KST`),
    el("dl", "facts", [fact("승선 인원", `${record.passenger_count}명`)]),
    checks,
  ]);
  sheet.querySelector("time").dateTime = record.created_at;

  const s1 = step("출항 기록 불러오기", "마리나 서버");
  const s2 = step("지문(SHA-256) 계산", "내 기기");
  const s3 = step("체인에 남긴 지문과 대조", "Solana 공개 기록");
  const verdictEl = el("div", "verdict pending", "확인하는 중이에요");
  const steps = el("ol", "verify-steps", [s1.node, s2.node, s3.node]);
  const section = el("section", "verify-box", [el("h2", "", "바뀌지 않았는지 확인"), verdictEl, steps]);

  recordEl.replaceChildren(sheet, section);

  s1.set("불러옴. 맨 아래 '원본 데이터 보기'에서 그대로 볼 수 있어요", "done");
  const hash = await sha256Hex(original.canonical_json);
  s2.set(hashCode(hash), "done");

  if (!original.tx_signature) {
    s3.set("이 기록은 체인에 올라가지 않았어요", "fail");
    verdictEl.className = "verdict mismatch";
    verdictEl.textContent = "체인 기록이 없어 확인할 수 없어요";
  } else {
    let chain = null;
    try {
      chain = await readChainMemo(original.tx_signature);
    } catch (error) {
      s3.set(`읽지 못했어요: ${error.message}`, "fail");
    }
    const parsed = chain?.memo?.match(MEMO_PATTERN);
    if (chain && !parsed) s3.set("이 트랜잭션에는 Ahoy Marina 기록이 없어요", "fail");
    if (parsed) {
      const chainHash = parsed[2];
      s3.set([
        hashCode(chainHash),
        el("small", "", chain.blockTime ? `체인 기록 시각 ${formatKst(chain.blockTime)} KST` : "체인 기록 시각 없음"),
      ], "done");
      const match = chainHash === hash && parsed[1] === record.yacht_id;
      verdictEl.className = `verdict ${match ? "match" : "mismatch"}`;
      verdictEl.textContent = match
        ? "일치해요. 기록된 뒤로 한 글자도 바뀌지 않았어요"
        : "일치하지 않아요. 체인에 남긴 뒤 원본이 바뀌었어요";
      if (match) section.append(tamperDemo(record, chainHash));
    } else if (!chain) {
      if (!s3.node.className) s3.set("아직 체인에서 찾을 수 없어요. 잠시 뒤 새로고침해 주세요", "fail");
      verdictEl.className = "verdict mismatch";
      verdictEl.textContent = "체인 기록을 읽지 못해 판정하지 않았어요";
    }

    const explorer = el("a", "btn", "Solana 탐색기에서 보기");
    explorer.href = explorerTxUrl(original.tx_signature);
    explorer.target = "_blank";
    explorer.rel = "noopener";
    section.append(el("div", "record-actions", [explorer]));
  }

  const ok = verdictEl.classList.contains("match");
  stateEl.textContent = ok ? "체인 기록과 일치" : "확인 실패";
  sheet.classList.add(ok ? "ok" : "bad");

  section.append(el("details", "raw", [el("summary", "", "원본 데이터 보기"), el("pre", "", original.canonical_json)]));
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
        el("div", "", [el("small", "", "체인에 남긴 지문"), hashCode(chainHash)]),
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
