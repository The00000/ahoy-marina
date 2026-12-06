/**
 * ② 출항 전 체크리스트 화면.
 *
 * 4개 항목(승선신고서 인원, 신분증, 구명조끼, 안전·기상 안내)이 모두 체크돼야
 * [출항 기록 저장] 버튼이 켜집니다. 개인정보는 받지 않습니다.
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
 * @param {{ onBack: () => void, onSubmitChecklist: (payload: object) => Promise<void> }} handlers
 */
export function renderChecklist(container, yacht, { onBack, onSubmitChecklist }) {
  let passengers = 5;
  const checkboxes = {};

  const backBtn = el("button", "btn btn-ghost back-btn", "요트 목록");
  backBtn.type = "button";
  backBtn.addEventListener("click", onBack);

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

  const counterOut = el("output", "", `${passengers}명`);
  function counterButton(label, delta) {
    const button = el("button", "", label);
    button.type = "button";
    button.setAttribute("aria-label", delta > 0 ? "인원 늘리기" : "인원 줄이기");
    button.addEventListener("click", () => {
      passengers = Math.min(200, Math.max(1, passengers + delta));
      counterOut.textContent = `${passengers}명`;
    });
    return button;
  }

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
      const counter = el("div", "counter", [el("span", "counter-label", "승선 인원"), counterButton("−", -1), counterOut, counterButton("+", 1)]);
      counter.setAttribute("role", "group");
      counter.setAttribute("aria-label", "승선 인원");
      row.append(counter);
    }
    checks.append(row);
  }

  form.append(
    checks,
    el("div", "checklist-action", [
      el("p", "privacy-note", "이름 같은 개인정보는 받지 않아요. 인원과 점검 결과만 저장하고, 체인에는 지문(해시)만 올라가요."),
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
        passenger_count: passengers,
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
    backBtn,
    el("div", "screen-title checklist-title", [
      el("div", "", [
        el("h1", "", `${yacht.name} 출항 전 점검`),
        el("p", "yacht-meta", [
          el("span", "", yacht.vessel_number),
          el("span", "", yacht.mint_address ? "토큰 발행됨" : "토큰 미발행"),
        ]),
      ]),
      progress,
    ]),
    form
  );
}
