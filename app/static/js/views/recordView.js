/**
 * ③ 기록 확인 및 원본 대조 화면.
 *
 * 박제 완료 상태(또는 로컬 저장 상태), 시각, 해시(9f3a…c21),
 * [탐색기에서 보기], [원본과 대조] 기능을 제공합니다.
 */

import {
  buildMemoString,
  explorerTxUrl,
  hashFile,
  sha256Hex,
  shortHash,
} from "../domain/canonical.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatDateTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd} ${hh}:${min}`;
}

/**
 * 기록 확인 및 원본 대조 패널을 렌더링합니다.
 *
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {object|null} activeRecord
 * @param {Array<object>} departures
 * @param {{ onBackToList: () => void, onNewChecklist: () => void, onSelectRecord: (rec: object) => void }} handlers
 */
export function renderRecordView(
  container,
  yacht,
  activeRecord,
  departures,
  { onBackToList, onNewChecklist, onSelectRecord }
) {
  container.replaceChildren();

  const panel = el("section", "panel");
  const header = el("div", "panel-header");
  const titleWrap = el("div");
  titleWrap.append(
    el("h2", "", `${yacht.name} ⛵ 기록 확인`),
    el("p", "yacht-meta", `${yacht.vessel_number} · 선주 ${yacht.owner_name}`)
  );

  const navBtns = el("div", "action-row");
  const listBtn = el("button", "btn-sm", "← 요트 목록");
  listBtn.type = "button";
  listBtn.addEventListener("click", onBackToList);
  const newBtn = el("button", "btn-sm", "+ 새 출항 체크");
  newBtn.type = "button";
  newBtn.addEventListener("click", onNewChecklist);
  navBtns.append(listBtn, newBtn);

  header.append(titleWrap, navBtns);
  panel.append(header);

  if (!activeRecord) {
    panel.append(el("p", "", "아직 출항 체크리스트 기록이 없습니다. '+ 새 출항 체크'를 눌러 기록을 남겨보세요."));
    container.append(panel);
    return;
  }

  // 요약 카드
  const summary = el("div", "record-summary");
  const statusRow = el("div", "record-row");
  const statusBadge = activeRecord.tx_signature
    ? el("span", "badge badge-success", "✅ 박제 완료")
    : el("span", "badge badge-warning", "⚠ 로컬만 저장됨 (체인 미기록)");
  statusRow.append(statusBadge, el("strong", "", formatDateTime(activeRecord.created_at)));

  const infoRow = el("div", "record-row");
  infoRow.append(
    el("span", "", `점검자 ${activeRecord.inspector_name} · 승선 ${activeRecord.passenger_count}명`),
    el("span", "yacht-meta", activeRecord.manifest_file_name ? `첨부: ${activeRecord.manifest_file_name}` : "첨부 파일 없음")
  );

  const hashRow = el("div", "record-row");
  hashRow.append(
    el("span", "", `해시 ${shortHash(activeRecord.sha256)}`),
    el("span", "mono yacht-meta", activeRecord.sha256)
  );

  const memoRow = el("div", "mono yacht-meta", `Memo: ${buildMemoString(yacht.id, activeRecord.sha256)}`);

  summary.append(statusRow, infoRow, hashRow, memoRow);

  // 버튼 행: [탐색기에서 보기], [원본과 대조]
  const actions = el("div", "action-row");
  const explorerArea = el("div", "verify-box hidden");
  const verifyBox = el("div", "verify-box hidden");

  const txUrl = explorerTxUrl(activeRecord.tx_signature);
  if (activeRecord.tx_signature && !activeRecord.is_mock && txUrl) {
    const link = el("a", "btn", "탐색기에서 보기");
    link.href = txUrl;
    link.target = "_blank";
    link.rel = "noopener";
    actions.append(link);
  } else {
    const explorerBtn = el("button", "", "탐색기에서 보기");
    explorerBtn.type = "button";
    explorerBtn.disabled = !activeRecord.tx_signature;
    explorerBtn.addEventListener("click", () => {
      explorerArea.classList.toggle("hidden");
      if (!explorerArea.classList.contains("hidden")) {
        explorerArea.replaceChildren(
          el("strong", "", "Solana Explorer (Mock 안내)"),
          el("p", "yacht-meta", "백엔드가 연결되면 실제 devnet 트랜잭션이 전송되어 아래 주소로 열립니다:"),
          el("p", "mono", txUrl || "-"),
          el("p", "mono yacht-meta", `온체인 Memo 예상값: ${buildMemoString(yacht.id, activeRecord.sha256)}`)
        );
      }
    });
    actions.append(explorerBtn);
  }

  const verifyBtn = el("button", "btn-primary", "원본과 대조");
  verifyBtn.type = "button";
  verifyBtn.addEventListener("click", async () => {
    verifyBox.classList.toggle("hidden");
    if (!verifyBox.classList.contains("hidden")) {
      await populateVerifyBox(verifyBox, activeRecord);
    }
  });
  actions.append(verifyBtn);

  panel.append(summary, actions, explorerArea, verifyBox);

  // 과거 출항 이력 목록
  if (departures.length > 1) {
    const historyHeading = el("h3", "", `이 요트의 출항 기록 (${departures.length}건)`);
    historyHeading.style.marginTop = "1.5rem";
    const list = el("ul", "history-list");

    for (const dep of departures) {
      const li = el("li", "history-item");
      const left = el("div");
      left.append(
        el("strong", "", `${formatDateTime(dep.created_at)} · ${dep.passenger_count}명`),
        el("div", "mono yacht-meta", `${shortHash(dep.sha256)} · 점검자 ${dep.inspector_name}`)
      );
      const right = el("div", "action-row");
      const badge = dep.tx_signature
        ? el("span", "badge badge-success", "박제됨")
        : el("span", "badge badge-warning", "로컬");
      const pickBtn = el("button", "btn-sm", dep.id === activeRecord.id ? "현재 선택" : "보기");
      pickBtn.type = "button";
      pickBtn.disabled = dep.id === activeRecord.id;
      pickBtn.addEventListener("click", () => onSelectRecord(dep));
      right.append(badge, pickBtn);
      li.append(left, right);
      list.append(li);
    }

    panel.append(historyHeading, list);
  }

  container.append(panel);
}

async function populateVerifyBox(verifyBox, record) {
  verifyBox.replaceChildren();
  verifyBox.append(el("strong", "", "원본 무결성 대조 (SHA-256)"));

  const storedLine = el("p", "mono yacht-meta", `기록된 해시: ${record.sha256}`);
  const resultBanner = el("div", "verify-result", "대조 계산 중...");

  const jsonLabel = el("label", "field-label", "체크리스트 원본 JSON (1글자만 수정해 위변조 테스트 가능)");
  const textarea = el("textarea");
  textarea.rows = 4;
  textarea.className = "mono";
  textarea.value = record.canonical_json || "";
  jsonLabel.append(textarea);

  const recomputeFromText = async () => {
    const candidateHash = await sha256Hex(textarea.value);
    const matched = candidateHash === record.sha256;
    resultBanner.className = `verify-result ${matched ? "match" : "mismatch"}`;
    resultBanner.textContent = matched
      ? `✅ 원본과 일치 (${shortHash(candidateHash)})`
      : `❌ 불일치 — 위변조 감지! 계산 해시: ${shortHash(candidateHash)}`;
  };

  textarea.addEventListener("input", recomputeFromText);

  const resetTextBtn = el("button", "btn-sm", "원본 JSON 복원");
  resetTextBtn.type = "button";
  resetTextBtn.addEventListener("click", () => {
    textarea.value = record.canonical_json || "";
    recomputeFromText();
  });

  verifyBox.append(storedLine, resultBanner, jsonLabel, resetTextBtn);

  // 첨부 파일 해시가 함께 박제된 경우 파일 대조 input 도 제공
  if (record.manifest_file_sha256) {
    const fileLabel = el(
      "label",
      "field-label",
      `첨부된 승선신고서(${record.manifest_file_name}) 원본 파일 대조`
    );
    fileLabel.style.marginTop = "0.85rem";
    const fileInput = el("input");
    fileInput.type = "file";
    const fileResult = el("div", "yacht-meta", `저장된 파일 해시: ${shortHash(record.manifest_file_sha256)}`);
    fileInput.addEventListener("change", async () => {
      const file = fileInput.files?.[0];
      if (!file) return;
      const fileHex = await hashFile(file);
      const ok = fileHex === record.manifest_file_sha256;
      fileResult.className = `verify-result ${ok ? "match" : "mismatch"}`;
      fileResult.textContent = ok
        ? `✅ 첨부 파일 원본과 일치 (${shortHash(fileHex)})`
        : `❌ 첨부 파일 불일치! 계산 해시: ${shortHash(fileHex)}`;
    });
    fileLabel.append(fileInput, fileResult);
    verifyBox.append(fileLabel);
  }

  await recomputeFromText();
}
