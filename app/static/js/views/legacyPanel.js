/**
 * 기존 요트 등록 · 서류 업로드(등록증/정비/보험) · 이력 조회 패널.
 *
 * ``tests/test_main.py`` 에서 확인하는 ID(``yacht-form``, ``document-form``)와
 * ``loadHistory`` 동작을 유지하면서 Mock/실제 API 어댑터(``client.js``)를 통해 동작합니다.
 */

import { getYachtHistory, registerYacht, uploadDocument } from "../api/client.js";
import { shortHash } from "../domain/canonical.js";
import { formatDateTime } from "./dom.js";

/**
 * 기존 폼(#yacht-form, #document-form, #load-history)에 이벤트를 연결합니다.
 *
 * @param {{ onStatus: (msg: string, kind?: string) => void, onDataChanged: () => Promise<void> }} handlers
 * @returns {() => Promise<void>} loadHistory 함수
 */
export function initLegacyPanel({ onStatus, onDataChanged }) {
  const yachtForm = document.getElementById("yacht-form");
  const documentForm = document.getElementById("document-form");
  const docYachtInput = document.getElementById("document-yacht-id");
  const historyYachtInput = document.getElementById("history-yacht-id");
  const loadHistoryBtn = document.getElementById("load-history");
  const historyContainer = document.getElementById("history");

  async function loadHistory() {
    const yachtId = historyYachtInput.value.trim();
    if (!yachtId) return;
    try {
      const yacht = await getYachtHistory(yachtId);
      historyContainer.replaceChildren();

      const heading = document.createElement("h3");
      heading.textContent = `${yacht.name} (${yacht.vessel_number}), 선주 ${yacht.owner_name}`;
      historyContainer.append(heading);

      const token = document.createElement("p");
      if (yacht.mint_address) {
        const link = document.createElement("a");
        link.href = `https://explorer.solana.com/address/${encodeURIComponent(yacht.mint_address)}?cluster=devnet`;
        link.target = "_blank";
        link.rel = "noopener";
        link.textContent = yacht.mint_address;
        token.append("요트 토큰: ", link);
      } else {
        token.textContent = "요트 토큰 미발행";
      }
      historyContainer.append(token);

      const list = document.createElement("ul");
      for (const item of yacht.documents || []) {
        const entry = document.createElement("li");
        const hash = document.createElement("code");
        hash.textContent = item.sha256;
        hash.title = shortHash(item.sha256);
        entry.append(`${item.kind}, ${formatDateTime(item.created_at)}`, hash);
        list.append(entry);
      }
      if (!yacht.documents?.length) {
        const empty = document.createElement("li");
        empty.textContent = "등록된 서류가 없어요.";
        list.append(empty);
      }
      historyContainer.append(list);
      onStatus("이력을 불러왔습니다.", "success");
    } catch (error) {
      onStatus(error.message || String(error), "error");
    }
  }

  yachtForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(form.entries());
    try {
      const yacht = await registerYacht(payload);
      docYachtInput.value = yacht.id;
      historyYachtInput.value = yacht.id;
      onStatus(`등록했어요. 요트 ID ${yacht.id}`, "success");
      yachtForm.reset();
      await onDataChanged();
      await loadHistory();
    } catch (error) {
      onStatus(error.message || String(error), "error");
    }
  });

  documentForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const yachtId = form.elements.yacht_id.value.trim();
    const kind = form.elements.kind.value;
    const file = form.elements.file.files?.[0];
    if (!file) return;
    try {
      const result = await uploadDocument(yachtId, kind, file);
      historyYachtInput.value = yachtId;
      onStatus(`업로드 완료 · SHA-256: ${result.sha256}`, "success");
      await onDataChanged();
      await loadHistory();
    } catch (error) {
      onStatus(error.message || String(error), "error");
    }
  });

  loadHistoryBtn.addEventListener("click", loadHistory);

  // 기존 테스트·외부 스크립트 호환을 위해 window.loadHistory 노출
  window.loadHistory = loadHistory;
  return loadHistory;
}
