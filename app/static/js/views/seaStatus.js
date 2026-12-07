/**
 * 운항 현황 표시. 업체 요트 목록과 관리자 요트 목록이 같이 씁니다.
 */

import { formatElapsed } from "../domain/verdict.js";
import { el, formatDateTime } from "./dom.js";

/** 운항 중인 요트를 먼저, 나머지는 원래 순서대로 */
export function atSeaFirst(yachts) {
  return [...yachts].sort((a, b) => Boolean(b.at_sea) - Boolean(a.at_sea));
}

/** ``운항 중 2척 / 바다에 20명``. 인원에는 선원도 들어 있어요. */
export function seaSummary(yachts) {
  const out = yachts.filter((yacht) => yacht.at_sea);
  const people = out.reduce((sum, yacht) => sum + yacht.at_sea.passenger_count, 0);
  const item = (label, value, unit) => el("div", "", [el("dt", "", label), el("dd", "", [el("strong", "figure", String(value)), unit])]);
  return el("dl", `sea-summary${out.length ? " is-out" : ""}`, [item("운항 중", out.length, "척"), item("바다에", people, "명")]);
}

/** ``12-07 14:20 출항, 35분 지남`` / ``정박 중`` / ``정원 입력 필요`` */
export function seaStatus(yacht) {
  if (yacht.at_sea) {
    const elapsed = formatElapsed(Date.now() - new Date(yacht.at_sea.created_at).getTime());
    return el("span", "is-out", `${formatDateTime(yacht.at_sea.created_at).slice(5)} 출항, ${elapsed} 지남`);
  }
  return yacht.capacity ? el("span", "", "정박 중") : el("span", "is-missing", "정원 입력 필요");
}
