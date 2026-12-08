/**
 * 승선 신고 페이지(``/board/{token}``): 승객이 직원 화면의 QR 을 찍어 로그인 없이 엽니다.
 * 링크는 출항할 때마다 바뀌고, 출항하면 닫힙니다.
 */

import { requestJson } from "./api/client.js";

const url = `/public/boarding/${encodeURIComponent(location.pathname.split("/")[2] || "")}`;
const form = document.getElementById("board-form");
const titleEl = document.getElementById("yacht-name");
const guideEl = document.getElementById("guide");
const statusEl = document.getElementById("status");
const nextButton = document.getElementById("next-person");

function setStatus(message, kind = "") {
  statusEl.textContent = message;
  statusEl.className = kind ? `status-banner ${kind}` : "status-banner";
}

function showForm(open) {
  form.hidden = !open;
  nextButton.hidden = open;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button");
  const { name, birth_date, phone } = Object.fromEntries(new FormData(form).entries());
  button.disabled = true;
  try {
    await requestJson(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, birth_date, phone, agreed: form.elements.agreed.checked }),
    });
    form.reset();
    showForm(false);
    setStatus(`${name.trim()} 님의 승선 신고를 마쳤어요.`, "success");
  } catch (error) {
    setStatus(error.message || String(error), "error");
  } finally {
    button.disabled = false;
  }
  window.scrollTo({ top: 0 });
});

nextButton.addEventListener("click", () => {
  setStatus("");
  showForm(true);
  form.elements.name.focus();
});

requestJson(url)
  .then((yacht) => {
    titleEl.textContent = yacht.yacht_name;
    guideEl.textContent = `선박번호 ${yacht.vessel_number}. 타는 사람마다 한 번씩 신고해 주세요.`;
    form.hidden = false;
  })
  .catch((error) => {
    titleEl.textContent = "승선 신고를 할 수 없어요";
    setStatus(error.message || String(error), "error");
  });
