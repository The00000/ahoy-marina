/**
 * 요트 대여업체 사이트(``/``). 메뉴는 두 개입니다.
 *   출항 점검  ① 요트 선택 → ② 안전 점검 → ③ 기록 확인 (단계 표시는 이 흐름에서만)
 *   출항 기록  전체 기록 목록 → 기록 1건
 *
 * 화면 상태를 ``history.state`` 에 담아 뒤로 가기·새로고침이 보던 화면을 그대로 되살립니다.
 */

import { createDeparture, getMe, getYachtHistory, listYachts, recordArrival, resendToChain } from "./api/client.js";
import { renderChecklist } from "./views/checklist.js";
import { renderHistoryView, renderRecordView } from "./views/recordView.js";
import { renderYachtList } from "./views/yachtList.js";
import { el } from "./views/dom.js";

const RECORDS_HASH = "#/records";
const STEPS = ["yachts", "checklist", "record"];

// screen: yachts | checklist | record | records, browsing: 출항 기록 메뉴에서 연 기록인지
let view = { screen: "yachts" };

const statusEl = document.getElementById("status");
const contentEl = document.getElementById("step-content");
const stepperEl = document.getElementById("stepper");
const menuLinks = document.querySelectorAll(".gnb a");

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

async function go(next) {
  history.pushState(next, "", next.screen === "records" ? `/${RECORDS_HASH}` : "/");
  await show(next);
}

async function show(next) {
  view = next;
  setStatus("");
  const inRecords = next.screen === "records" || Boolean(next.browsing);
  menuLinks.forEach((link) => {
    if ((link.hash === RECORDS_HASH) === inRecords) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  stepperEl.hidden = inRecords;
  [...stepperEl.querySelectorAll("li")].forEach((li, index) => {
    const current = STEPS.indexOf(next.screen);
    li.className = index === current ? "active" : index < current ? "done" : "";
    if (index === current) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });

  try {
    await render(next);
  } catch (error) {
    if (view === next) setStatus(error.message || String(error), "error");
    return;
  }
  if (view !== next) return;
  const heading = contentEl.querySelector("h1");
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
  window.scrollTo({ top: 0 });
}

/** 버튼을 잠그고 요청을 보낸 뒤 지금 화면을 다시 그립니다. 실패하면 이유를 보여 주고 버튼을 풀어요. */
async function act(button, request, done) {
  const current = view;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    const result = await request();
    if (view !== current) return;
    await show(current);
    if (view === current) setStatus(...done(result));
  } catch (error) {
    if (view === current) setStatus(error.message || String(error), "error");
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}

function arrive(yacht, departureId, button) {
  if (!window.confirm(`${yacht.name} 입항을 기록할까요? 지금 시각으로 남고 고칠 수 없어요.`)) return;
  act(button, () => recordArrival(departureId), () => [`${yacht.name} 입항을 기록했어요.`, "success"]);
}

async function render(next) {
  // 뒤로 가기나 오래 열어 둔 탭에서도 정원과 운항 상태는 항상 서버의 지금 값을 써요.
  contentEl.replaceChildren(el("p", "muted", "불러오는 중이에요"));
  if (next.screen === "record") {
    const { departures, ...yacht } = await getYachtHistory(next.yacht.id);
    if (view !== next) return;
    const record = departures.find((departure) => departure.id === next.record.id);
    if (!record) throw new Error("출항 기록을 찾지 못했어요.");
    renderRecordView(contentEl, yacht, record, {
      onArrive: (button) => arrive(yacht, record.id, button),
      onResend: (button) => act(button, () => resendToChain(record.id), (sent) => (
        sent.tx_signature && (!sent.arrival_sha256 || sent.arrival_tx_signature)
          ? ["공개 기록에 남겼어요.", "success"]
          : ["아직 보내지 못했어요. 잠시 뒤 다시 눌러 주세요.", "error"])),
      onBackToYachts: () => go({ screen: "yachts" }),
    });
    return;
  }

  const yachts = await listYachts();
  if (next.screen === "checklist") {
    if (view !== next) return;
    const yacht = yachts.find((item) => item.id === next.yacht.id);
    if (!yacht?.capacity || yacht.at_sea) {
      // 이미 출항했거나 정원이 없으면 점검 대신 목록에서 할 일을 보여 줘요.
      history.replaceState({ screen: "yachts" }, "", "/");
      await show({ screen: "yachts" });
      return;
    }
    renderChecklist(contentEl, yacht, {
      async onSubmitChecklist(payload) {
        try {
          const record = await createDeparture(yacht.id, payload);
          if (view === next) await go({ screen: "record", yacht, record });
        } catch (error) {
          if (view === next) setStatus(error.message || String(error), "error");
        }
      },
    });
    return;
  }
  if (next.screen === "records") {
    // shortcut: 요트마다 이력을 따로 요청, 요트가 수십 척이 되면 전체 기록 API 하나로 바꾸기.
    const histories = await Promise.all(yachts.filter((y) => y.latest_departure).map((y) => getYachtHistory(y.id)));
    const entries = histories
      .flatMap(({ departures, ...yacht }) => departures.map((record) => ({ yacht, record })))
      .sort((a, b) => b.record.created_at.localeCompare(a.record.created_at));
    if (view !== next) return;
    renderHistoryView(contentEl, entries, {
      onSelectRecord: ({ yacht, record }) => go({ screen: "record", yacht, record, browsing: true }),
    });
    return;
  }
  if (view !== next) return;
  renderYachtList(contentEl, yachts, {
    onStartChecklist: (yacht) => go({ screen: "checklist", yacht }),
    onArrive: (yacht, button) => arrive(yacht, yacht.at_sea.id, button),
  });
}

const fromUrl = () => ({ screen: location.hash === RECORDS_HASH ? "records" : "yachts" });

// 푸터의 요트 대여업체도 주소가 같아서, 그냥 두면 새로고침으로 처리돼 보던 화면에 남아요.
document.querySelectorAll('.gnb a, .site-switch a[href="/"]').forEach((link) => link.addEventListener("click", (event) => {
  if (event.metaKey || event.ctrlKey || event.shiftKey) return;
  event.preventDefault();
  go({ screen: link.hash === RECORDS_HASH ? "records" : "yachts" });
}));
window.addEventListener("popstate", (event) => show(event.state?.screen ? event.state : fromUrl()));

show(history.state?.screen ? history.state : fromUrl());
getMe()
  .then((me) => {
    document.getElementById("user-name").textContent = me.username;
    document.getElementById("user-role").textContent = me.role === "admin" ? "관리자 계정" : "업체 계정";
  })
  .catch((error) => setStatus(error.message || String(error), "error"));
