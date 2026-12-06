/**
 * ② 출항 전 체크리스트 화면.
 *
 * 4개 항목(승선신고서 인원, 신분증, 구명조끼, 안전·기상 안내)이 모두 체크돼야
 * [체크 완료 → 박제] 버튼이 켜집니다. 점검자는 로그인한 사용자입니다.
 */

import { el } from "./dom.js";

const ITEMS = [
  { name: "manifest_checked", text: "승선신고서 확인", hint: "탑승 인원과 신고서 인원 일치" },
  { name: "id_verified", text: "신분증 확인", hint: "승선자 전원 신분증 대조" },
  { name: "lifejacket_worn", text: "구명조끼 전원 착용", hint: "어린이용 사이즈 포함" },
  { name: "safety_weather_briefed", text: "안전·기상 안내", hint: "비상 절차와 오늘 기상 안내" },
];

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {string} inspectorName - 로그인한 사용자 (점검자)
 * @param {{ onBack: () => void, onSubmitChecklist: (payload: object) => Promise<void> }} handlers
 */
export function renderChecklist(container, yacht, inspectorName, { onBack, onSubmitChecklist }) {
  let passengers = 5;
  const checkboxes = {};

  const backBtn = el("button", "btn btn-ghost", "← 요트 목록");
  backBtn.type = "button";
  backBtn.addEventListener("click", onBack);

  const progressFill = el("div");
  const progressBar = el("div", "progress-bar", [progressFill]);
  const progressCount = el("span", "", "0 / 4");
  const progress = el("div", "progress", [progressBar, el("div", "progress-label", ["안전 체크", progressCount])]);

  const submitBtn = el("button", "btn btn-primary btn-xl btn-block", "체크 완료 → 박제");
  submitBtn.type = "submit";
  submitBtn.disabled = true;

  function update() {
    const done = ITEMS.filter((item) => checkboxes[item.name].checked).length;
    progressFill.style.width = `${(done / ITEMS.length) * 100}%`;
    progressBar.classList.toggle("complete", done === ITEMS.length);
    progressCount.textContent = `${done} / ${ITEMS.length}`;
    submitBtn.disabled = done !== ITEMS.length;
  }

  const counterOut = el("output", "", `${passengers}명`);
  function counterButton(label, delta) {
    const button = el("button", "", label);
    button.type = "button";
    button.setAttribute("aria-label", delta > 0 ? "인원 늘리기" : "인원 줄이기");
    // 라벨 안의 버튼이 체크박스까지 토글하지 않게 막습니다.
    button.addEventListener("click", (event) => {
      event.preventDefault();
      passengers = Math.min(200, Math.max(1, passengers + delta));
      counterOut.textContent = `${passengers}명`;
    });
    return button;
  }

  const form = el("form");
  for (const item of ITEMS) {
    const input = el("input");
    input.type = "checkbox";
    input.name = item.name;
    input.addEventListener("change", update);
    checkboxes[item.name] = input;

    const card = el("label", "check-card", [
      input,
      el("span", "tick", "✓"),
      el("span", "label", [item.text, el("small", "", item.hint)]),
    ]);
    if (item.name === "manifest_checked") {
      card.append(el("span", "counter", [counterButton("−", -1), counterOut, counterButton("+", 1)]));
    }
    form.append(card);
  }

  form.append(
    el("p", "privacy-note", `🔒 점검자 ${inspectorName} · 승객 정보는 마리나 DB에만 저장되고, 체인에는 해시(지문)만 올라가요.`),
    el("div", "sticky-action", [submitBtn])
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitBtn.disabled) return;
    submitBtn.disabled = true;
    submitBtn.textContent = "⛓ devnet에 기록 중…";
    try {
      await onSubmitChecklist({
        inspector_name: inspectorName,
        passenger_count: passengers,
        checks: Object.fromEntries(ITEMS.map((item) => [item.name, checkboxes[item.name].checked])),
      });
    } finally {
      // 성공하면 화면이 바뀌므로, 남아 있다면 실패한 경우입니다.
      submitBtn.textContent = "체크 완료 → 박제";
      update();
    }
  });

  container.replaceChildren(
    backBtn,
    el("div", "screen-title", [
      el("h2", "", `${yacht.name} ⛵ 출항 전 체크`),
      el("p", "", `${yacht.vessel_number} · ${yacht.mint_address ? "토큰 ✔" : "토큰 미발행"}`),
    ]),
    progress,
    form
  );
}
