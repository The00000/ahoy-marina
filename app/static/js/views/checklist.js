/**
 * ② 출항 전 체크리스트 화면.
 *
 * 4개 항목(승선신고서 인원, 신분증, 구명조끼, 안전·기상 안내)이 모두 체크돼야
 * [출항 기록 저장] 버튼이 켜집니다.
 *
 * 승선 인원은 직원이 적지 않습니다. 승객이 QR 로 낸 승선 신고 수에 선원 수를 더해 정해지고,
 * 서버도 저장할 때 신고 수를 다시 셉니다.
 */

import { el } from "./dom.js";

const REFRESH_MS = 4000;

const ITEMS = [
  { name: "manifest_checked", text: "승선신고서 확인", hint: "선원까지 실제로 탄 인원과 일치" },
  { name: "id_verified", text: "신분증 확인", hint: "승선자 전원 신분증 대조" },
  { name: "lifejacket_worn", text: "구명조끼 전원 착용", hint: "어린이용 사이즈 포함" },
  { name: "safety_weather_briefed", text: "안전·기상 안내", hint: "기상, 점검 결과, 구명조끼·소화기 위치와 사용법, 비상 대처, 선내 질서" },
];

/**
 * @param {HTMLElement} container
 * @param {object} yacht
 * @param {{ onSubmitChecklist: (payload: object) => Promise<void>, loadBoarding: () => Promise<object>, onRemoveBoarding: (formId: string) => Promise<void> }} handlers
 */
export function renderChecklist(container, yacht, { onSubmitChecklist, loadBoarding, onRemoveBoarding }) {
  let boarding = { token: null, forms: [] };
  let crew = 1;
  const total = () => boarding.forms.length + crew;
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

  let saving = false;
  function update() {
    const done = ITEMS.filter((item) => checkboxes[item.name].checked).length;
    progressBar.value = done;
    progressBar.classList.toggle("complete", done === ITEMS.length);
    progressCount.textContent = `${done} / ${ITEMS.length}`;
    const over = total() - yacht.capacity;
    submitBtn.disabled = saving || done !== ITEMS.length || over > 0 || total() < 1 || !boarding.token;
    if (saving) return;
    if (over > 0) submitBtn.textContent = `정원을 ${over}명 넘었어요`;
    else submitBtn.textContent = done === ITEMS.length ? submitLabel : `${ITEMS.length - done}개 더 체크하면 저장할 수 있어요`;
  }

  const counterOut = el("output", "", `${crew}명`);
  function counterButton(label, delta) {
    const button = el("button", "", label);
    button.type = "button";
    button.setAttribute("aria-label", delta > 0 ? "선원 늘리기" : "선원 줄이기");
    button.addEventListener("click", () => {
      crew += delta;
      updateCounter();
    });
    return button;
  }
  const minus = counterButton("−", -1);
  const plus = counterButton("+", 1);
  const sum = el("p", "boarding-total");
  function updateCounter() {
    counterOut.textContent = `${crew}명`;
    minus.disabled = crew <= 0;
    plus.disabled = total() >= yacht.capacity;
    sum.replaceChildren(
      el("span", "", `승객 ${boarding.forms.length}명 + 선원 ${crew}명`),
      el("strong", total() > yacht.capacity ? "figure is-missing" : "figure", `${total()} / ${yacht.capacity}명`)
    );
    update();
  }

  // 승객이 QR 로 신고하면 몇 초 안에 이 명단에 나타나요.
  const qr = el("img", "boarding-qr");
  qr.alt = "승선 신고 QR 코드";
  qr.width = 180;
  qr.height = 180;
  const openForm = el("a", "btn", "이 기기에서 대신 입력");
  openForm.target = "_blank";
  openForm.rel = "noopener";
  const names = el("ul", "boarding-names");
  names.setAttribute("aria-live", "polite");
  const boardingError = el("p", "is-missing");
  async function refreshBoarding() {
    try {
      const next = await loadBoarding();
      if (next.token !== boarding.token) {
        qr.src = `/board/${next.token}/qr.svg`;
        openForm.href = `/board/${next.token}`;
      }
      const changed = next.token !== boarding.token || next.forms.map((f) => f.id).join() !== boarding.forms.map((f) => f.id).join();
      boarding = next;
      boardingError.textContent = "";
      if (changed) renderNames();
    } catch (error) {
      boardingError.textContent = `승선 신고를 불러오지 못했어요. ${error.message || error}`;
    }
  }
  function renderNames() {
    names.replaceChildren(...(boarding.forms.length
      ? boarding.forms.map((item) => {
        const remove = el("button", "btn btn-ghost btn-small", "빼기");
        remove.type = "button";
        remove.setAttribute("aria-label", `${item.name} 빼기`);
        remove.addEventListener("click", async () => {
          if (!window.confirm(`${item.name} 님의 승선 신고를 지울까요? 타지 않는 사람만 빼 주세요.`)) return;
          remove.disabled = true;
          try {
            await onRemoveBoarding(item.id);
          } catch (error) {
            remove.disabled = false;
            boardingError.textContent = error.message || String(error);
            return;
          }
          await refreshBoarding();
        });
        return el("li", "", [item.name, remove]);
      })
      : [el("li", "muted", "아직 신고한 승객이 없어요")]));
    updateCounter();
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
    checks.append(row);
  }
  const counter = el("div", "counter", [el("span", "counter-label", "선원"), minus, counterOut, plus]);
  counter.setAttribute("role", "group");
  counter.setAttribute("aria-label", "선원 수");
  const boardingSection = el("section", "boarding", [
    el("div", "boarding-scan", [
      qr,
      el("div", "", [
        el("h2", "", "승객에게 QR을 보여 주세요"),
        el("p", "", "타는 사람이 각자 찍어 신고하면 아래 명단에 올라와요."),
        openForm,
      ]),
    ]),
    names,
    boardingError,
    counter,
    sum,
  ]);

  form.append(
    boardingSection,
    checks,
    el("div", "checklist-action", [
      el("p", "privacy-note", "공개 기록에는 인원만 남고 승객 이름은 안 올라가요. 저장하면 나중에 고칠 수 없어요."),
      submitBtn,
    ])
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitBtn.disabled) return;
    saving = true;
    submitBtn.disabled = true;
    submitBtn.textContent = "출항 기록 저장 중…";
    submitBtn.setAttribute("aria-busy", "true");
    try {
      await onSubmitChecklist({
        passenger_count: total(),
        crew_count: crew,
        checks: Object.fromEntries(ITEMS.map((item) => [item.name, checkboxes[item.name].checked])),
      });
    } finally {
      // 성공하면 화면이 바뀌므로, 남아 있다면 실패한 경우입니다.
      saving = false;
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
  renderNames();
  refreshBoarding();
  const timer = setInterval(() => {
    if (!form.isConnected) clearInterval(timer);
    else if (!document.hidden && !saving) refreshBoarding();
  }, REFRESH_MS);
}
