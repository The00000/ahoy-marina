/**
 * ② 출항 전 체크리스트 화면.
 *
 * 승선신고서(인원 + 선택 파일 해시), 신분증 확인, 구명조끼 전원 착용,
 * 안전·기상 안내를 체크하고 [체크 완료 → 박제]를 누르면 온체인 기록 단계로 넘깁니다.
 */

import { USE_MOCK } from "../api/client.js";
import { hashFile } from "../domain/canonical.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * 출항 전 체크리스트 폼을 렌더링합니다.
 *
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {{ onBack: () => void, onSubmitChecklist: (payload: object, options: object) => Promise<void> }} handlers
 */
export function renderChecklist(container, yacht, { onBack, onSubmitChecklist }) {
  container.replaceChildren();

  const panel = el("section", "panel");

  const header = el("div", "panel-header");
  const titleWrap = el("div");
  titleWrap.append(
    el("h2", "", `${yacht.name} ⛵ 출항 전 체크리스트`),
    el("p", "yacht-meta", `${yacht.vessel_number} · ${yacht.mint_address ? "토큰 ✔" : "토큰 미발행"}`)
  );
  const backBtn = el("button", "btn-sm", "← 요트 목록");
  backBtn.type = "button";
  backBtn.addEventListener("click", onBack);
  header.append(titleWrap, backBtn);

  const form = el("form");

  const fieldGrid = el("div", "field-grid");
  const inspectorLabel = el("label", "field-label", "점검자 (선장 / 담당자)");
  const inspectorInput = el("input");
  inspectorInput.type = "text";
  inspectorInput.name = "inspector_name";
  inspectorInput.required = true;
  inspectorInput.maxLength = 100;
  inspectorInput.value = yacht.owner_name || "";
  inspectorLabel.append(inspectorInput);

  const fileLabel = el("label", "field-label", "승선신고서 파일 첨부 (선택 · 해시만 박제)");
  const fileInput = el("input");
  fileInput.type = "file";
  fileInput.name = "manifest_file";
  const fileHashNote = el("span", "yacht-meta mono", "미첨부 (인원 및 체크 항목만 박제)");
  fileLabel.append(fileInput, fileHashNote);

  let manifestFileName = null;
  let manifestFileSha256 = null;
  fileInput.addEventListener("change", async () => {
    const file = fileInput.files?.[0];
    if (!file) {
      manifestFileName = null;
      manifestFileSha256 = null;
      fileHashNote.textContent = "미첨부 (인원 및 체크 항목만 박제)";
      return;
    }
    fileHashNote.textContent = "파일 해시 계산 중...";
    manifestFileName = file.name;
    manifestFileSha256 = await hashFile(file);
    fileHashNote.textContent = `${file.name} (${manifestFileSha256.slice(0, 12)}…)`;
  });

  fieldGrid.append(inspectorLabel, fileLabel);

  const list = el("div", "checklist-list");

  // 1. 승선신고서 (N명)
  const item1 = el("div", "check-item");
  const label1 = el("label");
  const cb1 = el("input");
  cb1.type = "checkbox";
  cb1.name = "manifest_checked";
  cb1.checked = true;
  cb1.required = true;
  label1.append(cb1, document.createTextNode("승선신고서 확인"));

  const countWrap = el("span", "inline-input");
  const countInput = el("input");
  countInput.type = "number";
  countInput.name = "passenger_count";
  countInput.min = "1";
  countInput.max = "200";
  countInput.value = "5";
  countInput.required = true;
  countInput.style.width = "4.5rem";
  countWrap.append(countInput, document.createTextNode("명"));
  item1.append(label1, countWrap);

  // 2~4. 일반 체크 항목
  const simpleItems = [
    { name: "id_verified", text: "신분증 확인" },
    { name: "lifejacket_worn", text: "구명조끼 전원 착용" },
    { name: "safety_weather_briefed", text: "안전·기상 안내" },
  ];

  const checkboxes = { manifest_checked: cb1 };
  list.append(item1);

  for (const spec of simpleItems) {
    const row = el("div", "check-item");
    const lbl = el("label");
    const cb = el("input");
    cb.type = "checkbox";
    cb.name = spec.name;
    cb.checked = true;
    cb.required = true;
    checkboxes[spec.name] = cb;
    lbl.append(cb, document.createTextNode(spec.text));
    row.append(lbl);
    list.append(row);
  }

  // Mock 테스트용 체인 실패 시뮬레이션 옵션 (실제 백엔드 연결 시 숨김)
  const simWrap = el("label", "inline-input yacht-meta");
  const simCheck = el("input");
  simCheck.type = "checkbox";
  simCheck.name = "simulate_chain_failure";
  simWrap.append(simCheck, document.createTextNode("테스트: 체인 전송 실패 시뮬레이션 (로컬만 저장)"));
  simWrap.style.marginBottom = "1rem";
  if (!USE_MOCK) simWrap.classList.add("hidden");

  const actions = el("div", "action-row");
  const submitBtn = el("button", "btn-primary", "체크 완료 → 박제");
  submitBtn.type = "submit";
  actions.append(submitBtn);

  form.append(fieldGrid, list, simWrap, actions);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submitBtn.disabled = true;
    submitBtn.textContent = "해시 계산 및 박제 중...";
    try {
      await onSubmitChecklist(
        {
          inspector_name: inspectorInput.value.trim(),
          passenger_count: Number(countInput.value),
          checks: {
            manifest_checked: checkboxes.manifest_checked.checked,
            id_verified: checkboxes.id_verified.checked,
            lifejacket_worn: checkboxes.lifejacket_worn.checked,
            safety_weather_briefed: checkboxes.safety_weather_briefed.checked,
          },
          manifest_file_name: manifestFileName,
          manifest_file_sha256: manifestFileSha256,
          checked_at: new Date().toISOString(),
        },
        { simulateChainFailure: simCheck.checked }
      );
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "체크 완료 → 박제";
    }
  });

  panel.append(header, form);
  container.append(panel);
}
