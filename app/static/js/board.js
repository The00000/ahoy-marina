/**
 * 승객 페이지(``/board/{token}``): 요트에 붙은 QR 로 로그인 없이 열어, 우리 일행이 몇 명 탔는지 남깁니다.
 *
 * 대여업체를 거치지 않고 바로 저장됩니다. 업체가 출항을 기록해 둔 동안에만 남길 수 있고,
 * 같은 브라우저는 출항 한 번에 한 번입니다(서버가 쿠키로 확인). 이름이나 연락처는 받지 않아요.
 */

import { requestJson } from "./api/client.js";
import { el, formatDateTime, headcountFacts, headcountWarning } from "./views/dom.js";

const REFRESH_MS = 5000;
const MAX_PEOPLE = 50;
const url = `/public/boarding/${encodeURIComponent(location.pathname.split("/")[2] || "")}`;
const statusEl = document.getElementById("status");
const contentEl = document.getElementById("content");
let shown = "";
let busy = false;

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

function button(className, text, onClick) {
  const node = el("button", className, text);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

/** 저장하는 동안 버튼을 모두 잠급니다. 실패하면 서버의 지금 상태를 다시 그려요(이미 남겼다면 그 화면이 나와요). */
async function send(options, done) {
  if (busy) return;
  busy = true;
  const locked = [...contentEl.querySelectorAll("button:enabled")];
  locked.forEach((node) => { node.disabled = true; });
  setStatus("저장하는 중이에요");
  try {
    render(await requestJson(url, options));
    setStatus(done, "success");
  } catch (error) {
    await refresh().catch(() => {});
    locked.forEach((node) => { node.disabled = false; });
    setStatus(error.message || String(error), "error");
  } finally {
    busy = false;
  }
}

function askPeople() {
  let people = 1;
  const out = el("output", "");
  const submit = button("btn btn-primary btn-wide", "", () => send({
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ people }),
  }, `${people}명으로 남겼어요.`));
  const change = (delta) => () => {
    people += delta;
    update();
  };
  const minus = button("", "−", change(-1));
  const plus = button("", "+", change(1));
  minus.setAttribute("aria-label", "인원 줄이기");
  plus.setAttribute("aria-label", "인원 늘리기");
  function update() {
    out.textContent = `${people}명`;
    submit.textContent = `${people}명 탔어요`;
    minus.disabled = people <= 1;
    plus.disabled = people >= MAX_PEOPLE;
  }
  update();
  const counter = el("div", "counter", [minus, out, plus]);
  counter.setAttribute("role", "group");
  counter.setAttribute("aria-label", "우리 일행 인원");
  return [
    el("h2", "", "우리 일행은 몇 명 탔나요?"),
    el("p", "", "한 명만 대표로 남겨 주세요. 아이도 세고, 선원은 빼 주세요."),
    counter,
    submit,
    el("p", "muted", "이름과 연락처는 받지 않아요. 남긴 인원은 대여업체가 고치거나 지울 수 없어요."),
  ];
}

function showResult(departure) {
  const verify = el("a", "btn btn-wide", "이 출항 기록 보기");
  verify.href = `/verify/${departure.id}`;
  return [
    el("h2", "", `우리 일행 ${departure.my_people}명을 남겼어요`),
    el("dl", "facts", headcountFacts(departure, departure.reported_people)),
    ...headcountWarning(departure, departure.reported_people),
    verify,
    button("btn btn-ghost", "잘못 남겼어요, 취소하기", () => {
      if (window.confirm("남긴 인원을 취소할까요? 취소한 뒤 다시 남길 수 있어요.")) send({ method: "DELETE" }, "취소했어요. 다시 남길 수 있어요.");
    }),
  ];
}

function render({ yacht_name: name, vessel_number: vessel, departure }) {
  // 인원을 고르는 중에 새로 그려서 처음으로 돌아가지 않게, 보여 줄 것이 달라졌을 때만 그려요.
  const key = JSON.stringify(departure && [departure.id, departure.my_people, departure.my_people ? departure.reported_people : 0]);
  if (key === shown) return;
  shown = key;
  document.getElementById("yacht-name").textContent = name;
  document.getElementById("vessel").textContent = departure
    ? `선박번호 ${vessel}, ${formatDateTime(departure.created_at)} 출항`
    : `선박번호 ${vessel}`;
  if (!departure) {
    contentEl.replaceChildren(
      el("h2", "", "지금은 운항 중이 아니에요"),
      el("p", "", "대여업체가 출항을 기록하면 이 화면에서 바로 인원을 남길 수 있어요. 화면을 켜 두면 저절로 바뀌어요.")
    );
    return;
  }
  contentEl.replaceChildren(...(departure.my_people ? showResult(departure) : askPeople()));
}

async function refresh() {
  render(await requestJson(url));
}

refresh().then(() => {
  setInterval(() => {
    // 잠깐 끊긴 것은 다음 차례에 다시 읽으면 돼요.
    if (!document.hidden && !busy) refresh().catch(() => {});
  }, REFRESH_MS);
}).catch((error) => {
  document.getElementById("yacht-name").textContent = "요트를 찾지 못했어요";
  setStatus(error.message || String(error), "error");
});
