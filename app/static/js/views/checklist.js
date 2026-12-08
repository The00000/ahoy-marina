/**
 * ② 출항 전 체크리스트 화면.
 *
 * 4개 항목(승선신고서 인원, 신분증, 구명조끼, 안전·기상 안내)이 모두 체크돼야
 * [출항 기록 저장] 버튼이 켜집니다. 개인정보는 받지 않습니다.
 * 승객도 요트의 QR 로 인원을 따로 남기므로, 비교할 수 있게 승객과 선원을 나눠 적습니다.
 */

import { el } from "./dom.js";

const ITEMS = [
  { name: "manifest_checked", text: "승선신고서 확인", hint: "선원까지 실제로 탄 인원과 일치" },
  { name: "id_verified", text: "신분증 확인", hint: "승선자 전원 신분증 대조" },
  { name: "lifejacket_worn", text: "구명조끼 전원 착용", hint: "어린이용 사이즈 포함" },
  { name: "safety_weather_briefed", text: "안전·기상 안내", hint: "기상, 점검 결과, 구명조끼·소화기 위치와 사용법, 비상 대처, 선내 질서" },
];

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {{ onSubmitChecklist: (payload: object) => Promise<void> }} handlers
 */
export function renderChecklist(container, yacht, { onSubmitChecklist }) {
  const people = { passengers: Math.min(4, yacht.capacity - 1), crew: 1 };
  const total = () => people.passengers + people.crew;
  const checkboxes = {};

  const progressBar = el("progress", "progress-bar");
  progressBar.max = ITEMS.length;
  progressBar.value = 0;
  progressBar.setAttribute("aria-label", "안전 점검 진행률");
  const progressCount = el("span", "figure", "0 / 4");
  const progress = el("div", "progress", [el("div", "progress-label", ["점검 완료", progressCount]), progressBar]);

  const submitLabel = "출항 기록 저장";
  const submitBtn = el("button", "btn btn-primary", submitLabel);
  submitBtn.type = "submit";
  submitBtn.disabled = true;

  function update() {
    const done = ITEMS.filter((item) => checkboxes[item.name].checked).length;
    progressBar.value = done;
    progressBar.classList.toggle("complete", done === ITEMS.length);
    progressCount.textContent = `${done} / ${ITEMS.length}`;
    submitBtn.disabled = done !== ITEMS.length;
    submitBtn.textContent = submitBtn.disabled ? `${ITEMS.length - done}개 더 체크하면 저장할 수 있어요` : submitLabel;
  }

  const limit = el("small", "");
  const counters = [["passengers", "승객"], ["crew", "선원"]].map(([key, label]) => {
    const out = el("output", "");
    const [minus, plus] = [["−", -1, "줄이기"], ["+", 1, "늘리기"]].map(([sign, delta, action]) => {
      const button = el("button", "", sign);
      button.type = "button";
      button.setAttribute("aria-label", `${label} ${action}`);
      button.addEventListener("click", () => {
        people[key] += delta;
        updateCounters();
      });
      return button;
    });
    const row = el("div", "counter", [el("span", "counter-label", label), minus, out, plus]);
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", `${label} 수`);
    return { key, row, out, minus, plus };
  });
  function updateCounters() {
    const full = total() >= yacht.capacity;
    for (const { key, out, minus, plus } of counters) {
      out.textContent = `${people[key]}명`;
      minus.disabled = people[key] === 0 || total() === 1;
      plus.disabled = full;
    }
    limit.textContent = full ? `모두 ${total()}명, 정원이 찼어요` : `모두 ${total()}명, 정원 ${yacht.capacity}명`;
    limit.className = full ? "is-missing" : "";
  }
  updateCounters();

  const form = el("form");
  const checks = el("div", "checklist");
  for (const item of ITEMS) {
    const input = el("input", "checkbox");
    input.type = "checkbox";
    input.name = item.name;
    input.addEventListener("change", update);
    checkboxes[item.name] = input;

    const label = el("label", "check-label", [
      input,
      el("span", "label", [item.text, el("small", "", item.hint)]),
    ]);
    const row = el("div", "check-row", [label]);
    if (item.name === "manifest_checked") {
      row.append(el("div", "headcount", [...counters.map((counter) => counter.row), limit]));
    }
    checks.append(row);
  }

  form.append(
    checks,
    el("div", "checklist-action", [
      el("p", "privacy-note", "이름 같은 개인정보는 받지 않아요. 저장하면 나중에 고칠 수 없어요."),
      submitBtn,
    ])
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitBtn.disabled) return;
    submitBtn.disabled = true;
    submitBtn.textContent = "출항 기록 저장 중…";
    submitBtn.setAttribute("aria-busy", "true");
    try {
      await onSubmitChecklist({
        passenger_count: total(),
        crew_count: people.crew,
        checks: Object.fromEntries(ITEMS.map((item) => [item.name, checkboxes[item.name].checked])),
      });
    } finally {
      // 성공하면 화면이 바뀌므로, 남아 있다면 실패한 경우입니다.
      submitBtn.textContent = submitLabel;
      submitBtn.removeAttribute("aria-busy");
      update();
    }
  });

  container.replaceChildren(
    el("div", "screen-title checklist-title", [
      el("div", "", [
        el("h1", "", `${yacht.name} 출항 전 점검`),
        el("p", "yacht-meta", [
          el("span", "", yacht.vessel_number),
          el("span", "", `정원 ${yacht.capacity}명`),
        ]),
      ]),
      progress,
    ]),
    form
  );
}
