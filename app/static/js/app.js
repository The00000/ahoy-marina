/**
 * 현장 출항 앱(``/``) 컨트롤러: ① 요트 목록 → ② 출항 전 체크리스트 → ③ 기록 확인.
 *
 * 요트 등록·서류 관리는 관리자 사이트(``/admin``, ``admin.js``)에 있습니다.
 */

import { createDeparture, getMe, getYachtHistory, listYachts } from "./api/client.js";
import { renderChecklist } from "./views/checklist.js";
import { renderHistoryView, renderRecordView } from "./views/recordView.js";
import { renderYachtList } from "./views/yachtList.js";

const state = {
  user: "",
  step: 1, // 1 목록 | 2 점검 | 3 기록 1건 | 4 요트의 기록 목록 (단계 표시는 3)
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

function go(step, { push = true } = {}) {
  state.step = step;
  setStatus("");
  // 단계마다 기록을 남겨 브라우저 뒤로 가기로 이전 단계에 돌아가요.
  if (push) history.pushState({ step }, "");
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
    const shown = Math.min(state.step, 3);
    li.classList.toggle("active", shown === index + 1);
    li.classList.toggle("done", shown > index + 1);
    if (shown === index + 1) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });

  if (state.step === 1) {
    renderYachtList(contentEl, state.yachts, {
      onStartChecklist(yacht) {
        state.selectedYacht = yacht;
        go(2);
      },
      async onViewRecords(yacht) {
        state.selectedYacht = yacht;
        try {
          await loadDepartures(yacht);
          go(4);
        } catch (error) {
          setStatus(error.message || String(error), "error");
        }
      },
    });
  } else if (state.step === 2) {
    renderChecklist(contentEl, state.selectedYacht, {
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
  } else if (state.step === 3) {
    renderRecordView(contentEl, state.selectedYacht, state.activeRecord, {
      onNewChecklist: () => go(2),
      onShowHistory: () => go(4),
    });
  } else {
    renderHistoryView(contentEl, state.selectedYacht, state.departures, {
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
  document.getElementById("user-role").textContent = me.role === "admin" ? "관리자" : "대여업체";
  document.getElementById("admin-link").hidden = me.role !== "admin";
  history.replaceState({ step: 1 }, "");
  render();
}

// 메뉴의 요트 목록: 새로고침 없이 ① 로 돌아가요.
document.querySelector('.gnb a[href="/"]').addEventListener("click", (event) => {
  event.preventDefault();
  if (state.step !== 1) go(1);
});

window.addEventListener("popstate", (event) => {
  const step = event.state?.step || 1;
  // 고른 요트나 기록이 없으면(새로고침 뒤 등) 목록으로 돌아가요.
  const ready = step === 1 || (state.selectedYacht && (step !== 3 || state.activeRecord));
  go(ready ? step : 1, { push: false });
});

const loading = document.createElement("p");
loading.className = "muted";
loading.textContent = "요트 목록을 불러오는 중이에요.";
contentEl.append(loading);
bootstrap().catch((error) => {
  loading.remove();
  setStatus(error.message || String(error), "error");
});
