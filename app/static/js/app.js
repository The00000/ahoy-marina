/**
 * 현장 출항 앱(``/``) 컨트롤러: ① 요트 목록 → ② 출항 전 체크리스트 → ③ 기록 확인.
 *
 * 요트 등록·서류 관리는 관리자 사이트(``/admin``, ``admin.js``)에 있습니다.
 */

import { createDeparture, getMe, getYachtHistory, listYachts } from "./api/client.js";
import { renderChecklist } from "./views/checklist.js";
import { renderRecordView } from "./views/recordView.js";
import { renderYachtList } from "./views/yachtList.js";

const state = {
  user: "",
  step: 1, // 1 | 2 | 3
  yachts: [],
  selectedYacht: null,
  departures: [],
  activeRecord: null,
};

const statusEl = document.getElementById("status");
const contentEl = document.getElementById("step-content");
const stepEls = [1, 2, 3].map((n) => document.getElementById(`step-${n}`));

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

function go(step) {
  state.step = step;
  setStatus("");
  render();
  const heading = contentEl.querySelector("h1");
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
  window.scrollTo({ top: 0 });
}

async function loadDepartures(yacht) {
  const history = await getYachtHistory(yacht.id);
  state.departures = history.departures || [];
}

function render() {
  stepEls.forEach((li, index) => {
    li.classList.toggle("active", state.step === index + 1);
    li.classList.toggle("done", state.step > index + 1);
    if (state.step === index + 1) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });

  if (state.step === 1) {
    renderYachtList(contentEl, state.yachts, {
      onStartChecklist(yacht) {
        state.selectedYacht = yacht;
        go(2);
      },
      async onViewLatestRecord(yacht) {
        state.selectedYacht = yacht;
        try {
          await loadDepartures(yacht);
          state.activeRecord = state.departures[0] || null;
          go(3);
        } catch (error) {
          setStatus(error.message || String(error), "error");
        }
      },
    });
  } else if (state.step === 2) {
    renderChecklist(contentEl, state.selectedYacht, state.user, {
      onBack: () => go(1),
      async onSubmitChecklist(payload) {
        try {
          const record = await createDeparture(state.selectedYacht.id, payload);
          state.yachts = await listYachts();
          state.selectedYacht = state.yachts.find((y) => y.id === record.yacht_id) || state.selectedYacht;
          await loadDepartures(state.selectedYacht);
          state.activeRecord = record;
          go(3);
          if (!record.tx_signature) setStatus("체인 전송에 실패해 마리나 DB에만 저장됐어요.");
        } catch (error) {
          setStatus(error.message || String(error), "error");
        }
      },
    });
  } else {
    renderRecordView(contentEl, state.selectedYacht, state.activeRecord, state.departures, {
      onBackToList: () => go(1),
      onNewChecklist: () => go(2),
      onSelectRecord(record) {
        state.activeRecord = record;
        go(3);
      },
    });
  }
}

async function bootstrap() {
  const [me, yachts] = await Promise.all([getMe(), listYachts()]);
  state.user = me.username;
  state.yachts = yachts;
  document.getElementById("user-name").textContent = me.username;
  render();
}

const loading = document.createElement("p");
loading.className = "muted";
loading.textContent = "요트 목록을 불러오는 중이에요.";
contentEl.append(loading);
bootstrap().catch((error) => {
  loading.remove();
  setStatus(error.message || String(error), "error");
});
