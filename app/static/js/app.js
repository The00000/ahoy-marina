/**
 * Ahoy Marina 프런트엔드 메인 컨트롤러.
 *
 * 3단계 출항 워크플로우(① 요트 목록 → ② 출항 전 체크리스트 → ③ 기록 확인)와
 * 기존 요트 등록·서류 관리 탭을 조율합니다.
 */

import {
  USE_MOCK,
  createDeparture,
  getYachtHistory,
  listYachts,
  resetDemoData,
} from "./api/client.js";
import { renderChecklist } from "./views/checklist.js";
import { initLegacyPanel } from "./views/legacyPanel.js";
import { renderRecordView } from "./views/recordView.js";
import { renderYachtList } from "./views/yachtList.js";

const state = {
  activeTab: "departure", // "departure" | "legacy"
  step: 1,                // 1 | 2 | 3
  yachts: [],
  selectedYacht: null,
  departures: [],
  activeRecord: null,
};

const statusEl = document.getElementById("status");
const modeBadgeEl = document.getElementById("mode-badge");
const resetDemoBtn = document.getElementById("reset-demo-btn");

const tabDepartureBtn = document.getElementById("tab-departure");
const tabLegacyBtn = document.getElementById("tab-legacy");
const departurePane = document.getElementById("departure-pane");
const legacyPane = document.getElementById("legacy-pane");

const stepPills = [
  document.getElementById("step-pill-1"),
  document.getElementById("step-pill-2"),
  document.getElementById("step-pill-3"),
];
const stepContentEl = document.getElementById("step-content");

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

function updateModeBanner() {
  modeBadgeEl.textContent = USE_MOCK
    ? "MOCK 모드 (백엔드 미연결)"
    : "LIVE API 연결됨";
  if (!USE_MOCK) {
    resetDemoBtn.classList.add("hidden");
  }
}

function switchTab(tabName) {
  state.activeTab = tabName;
  const isDep = tabName === "departure";
  tabDepartureBtn.classList.toggle("active", isDep);
  tabLegacyBtn.classList.toggle("active", !isDep);
  departurePane.classList.toggle("hidden", !isDep);
  legacyPane.classList.toggle("hidden", isDep);
}

function updateStepper() {
  stepPills.forEach((pill, index) => {
    const stepNum = index + 1;
    pill.classList.toggle("active", state.step === stepNum);
    pill.classList.toggle("done", state.step > stepNum);
    pill.disabled = stepNum > 1 && !state.selectedYacht;
  });
}

async function refreshYachts() {
  state.yachts = await listYachts();
  if (state.selectedYacht) {
    const updated = state.yachts.find((y) => y.id === state.selectedYacht.id);
    if (updated) state.selectedYacht = updated;
  }
}

function renderCurrentStep() {
  updateStepper();

  if (state.step === 1) {
    renderYachtList(stepContentEl, state.yachts, {
      onStartChecklist(yacht) {
        state.selectedYacht = yacht;
        state.step = 2;
        setStatus("");
        renderCurrentStep();
      },
      async onViewLatestRecord(yacht) {
        state.selectedYacht = yacht;
        try {
          const history = await getYachtHistory(yacht.id);
          state.departures = history.departures || [];
          state.activeRecord = state.departures[0] || null;
          state.step = 3;
          setStatus("");
          renderCurrentStep();
        } catch (error) {
          setStatus(error.message || String(error), "error");
        }
      },
    });
    return;
  }

  if (state.step === 2 && state.selectedYacht) {
    renderChecklist(stepContentEl, state.selectedYacht, {
      onBack() {
        state.step = 1;
        setStatus("");
        renderCurrentStep();
      },
      async onSubmitChecklist(payload, options) {
        try {
          const record = await createDeparture(state.selectedYacht.id, payload, options);
          await refreshYachts();
          const history = await getYachtHistory(state.selectedYacht.id);
          state.departures = history.departures || [record];
          state.activeRecord = record;
          state.step = 3;
          setStatus(
            record.tx_signature
              ? `✅ ${state.selectedYacht.name} 출항 체크리스트가 박제되었습니다.`
              : `⚠ 네트워크/지갑 미설정으로 로컬에만 저장되었습니다.`,
            record.tx_signature ? "success" : ""
          );
          renderCurrentStep();
        } catch (error) {
          setStatus(error.message || String(error), "error");
        }
      },
    });
    return;
  }

  if (state.step === 3 && state.selectedYacht) {
    renderRecordView(
      stepContentEl,
      state.selectedYacht,
      state.activeRecord,
      state.departures,
      {
        onBackToList() {
          state.step = 1;
          setStatus("");
          renderCurrentStep();
        },
        onNewChecklist() {
          state.step = 2;
          setStatus("");
          renderCurrentStep();
        },
        onSelectRecord(record) {
          state.activeRecord = record;
          renderCurrentStep();
        },
      }
    );
  }
}

async function bootstrap() {
  updateModeBanner();

  tabDepartureBtn.addEventListener("click", () => switchTab("departure"));
  tabLegacyBtn.addEventListener("click", () => switchTab("legacy"));

  stepPills[0].addEventListener("click", () => {
    state.step = 1;
    renderCurrentStep();
  });
  stepPills[1].addEventListener("click", () => {
    if (!state.selectedYacht) return;
    state.step = 2;
    renderCurrentStep();
  });
  stepPills[2].addEventListener("click", async () => {
    if (!state.selectedYacht) return;
    const history = await getYachtHistory(state.selectedYacht.id);
    state.departures = history.departures || [];
    state.activeRecord = state.activeRecord || state.departures[0] || null;
    state.step = 3;
    renderCurrentStep();
  });

  resetDemoBtn.addEventListener("click", async () => {
    await resetDemoData();
    state.selectedYacht = null;
    state.activeRecord = null;
    state.departures = [];
    state.step = 1;
    await refreshYachts();
    renderCurrentStep();
    setStatus("데모 데이터를 초기 상태로 되돌렸습니다.", "success");
  });

  initLegacyPanel({
    onStatus: setStatus,
    onDataChanged: async () => {
      await refreshYachts();
      if (state.step === 1) renderCurrentStep();
    },
  });

  await refreshYachts();
  renderCurrentStep();
}

bootstrap().catch((error) => setStatus(error.message || String(error), "error"));
