/**
 * 관리자 "DB 수정" 화면 (서버를 ``AHOY_DEMO=1`` 로 켰을 때만).
 *
 * 앱을 거치지 않고 누가 DB 를 직접 고친 상황을 시연합니다. 실제 DB 값이 바뀌고 Solana 에는 아무것도 보내지 않아서,
 * 위변조 확인 화면에서 검증하면 드러나요. 원래 값은 서버가 따로 두고 있어 언제든 되돌릴 수 있어요.
 */

import { demoChange, demoDelete, demoRestore } from "../api/client.js";
import { el, formatDateTime } from "./dom.js";

function button(text, onClick, className = "btn") {
  const node = el("button", className, text);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

/** 열 이름과 값 한 칸. ``value`` 가 노드면 입력칸이에요. */
function cell(column, label, value) {
  return el(value instanceof Node ? "label" : "div", "db-cell", [el("code", "", column), el("small", "", label), value]);
}

function input(name, value) {
  const node = el("input", "");
  const number = typeof value === "number";
  Object.assign(node, { name, type: number ? "number" : "text", value, required: true, defaultValue: value });
  if (number) Object.assign(node, { min: 1, max: 200, inputMode: "numeric" });
  else node.maxLength = 200;
  return node;
}

/**
 * @param {{ id: string, cells: HTMLElement[], locked?: string, canDelete?: boolean }} row ``locked`` 는 고칠 수 없는 이유
 * @param {{ deleted: boolean }|undefined} changed 이미 바꿔 두었거나 지운 기록
 */
function dbRow({ id, cells, locked, canDelete }, changed, checkUrl, reload) {
  const form = el("form", changed ? "db-row is-changed" : "db-row", [el("div", "db-cells", cells)]);
  const run = async (request) => {
    const buttons = form.querySelectorAll("button");
    buttons.forEach((node) => { node.disabled = true; });
    form.querySelector(".db-error")?.remove();
    try {
      await request();
      await reload();
    } catch (error) {
      const message = el("p", "db-error", error.message || String(error));
      message.setAttribute("role", "alert");
      form.append(message);
      buttons.forEach((node) => { node.disabled = false; });
    }
  };
  if (changed) {
    const link = el("a", "btn btn-primary", "위변조 확인하러 가기");
    link.href = checkUrl;
    form.append(
      el("p", "db-note", changed.deleted ? "DB에서 지웠어요. Solana에는 알리지 않았어요." : "DB 값을 바꿨어요. Solana에는 알리지 않았어요."),
      el("div", "demo-actions", [link, button("원래대로 되돌리기", () => run(() => demoRestore(id)))])
    );
  }
  if (locked) form.append(el("p", "muted", locked));
  else if (!changed?.deleted) {
    const save = el("button", "btn", "DB에 저장");
    save.type = "submit";
    form.append(el("div", "demo-actions", [save, ...(canDelete ? [button("이 행 지우기", () => run(() => demoDelete(id)))] : [])]));
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(() => demoChange(id, Object.fromEntries(
      [...form.querySelectorAll("input")].map((node) => [node.name, node.type === "number" ? Number(node.value) : node.value])
    )));
  });
  return form;
}

/** @param {() => Promise<void>} reload 저장한 뒤 DB 를 다시 읽어 그리기 */
export function renderDbEditor(container, yacht, reload) {
  const checkUrl = `#/yachts/${encodeURIComponent(yacht.id)}/chain`;
  const changes = new Map(yacht.demo.map((item) => [item.record_id, item]));
  const toRow = (row) => dbRow(row, changes.get(row.id), checkUrl, reload);
  const registered = Boolean(yacht.registration_tx_signature);
  const value = (name) => (registered ? input(name, yacht[name]) : String(yacht[name] ?? "NULL"));

  const departures = [
    ...yacht.departures.map((dep) => ({
      id: dep.id, at: dep.created_at, canDelete: true,
      locked: dep.tx_signature ? "" : "아직 Solana에 없는 기록이라, 바꿔도 비교할 값이 없어요.",
      cells: [
        cell("created_at", "출항 시각", formatDateTime(dep.created_at)),
        cell("passenger_count", "승선 인원", dep.tx_signature ? input("passenger_count", dep.passenger_count) : String(dep.passenger_count)),
      ],
    })),
    ...yacht.demo.filter((item) => item.deleted).map((item) => ({
      id: item.record_id, at: item.created_at, cells: [cell("created_at", "출항 시각", formatDateTime(item.created_at))],
    })),
  ].sort((a, b) => b.at.localeCompare(a.at));

  container.replaceChildren(
    el("section", "db-table", [
      el("h2", "", [el("code", "", "departures"), " 출항 기록"]),
      ...(departures.length ? departures.map(toRow) : [el("p", "empty", "아직 출항 기록이 없어요. 대여업체 화면에서 출항을 저장하면 여기에 나와요.")]),
    ]),
    el("section", "db-table", [
      el("h2", "", [el("code", "", "yachts"), " 요트 등록 정보"]),
      toRow({
        id: yacht.id,
        locked: registered ? "" : "등록 정보를 Solana에 남기지 않은 요트라, 바꿔도 비교할 값이 없어요.",
        cells: [
          cell("name", "요트 이름", value("name")),
          cell("owner_name", "선주", value("owner_name")),
          cell("capacity", "정원", value("capacity")),
        ],
      }),
    ])
  );
}
