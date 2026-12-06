/**
 * ① 요트 목록 화면.
 *
 * 각 요트 카드에 이름, 토큰 발행 여부(토큰 ✔), 오늘 출항 건수,
 * [출항 준비] 버튼과 최근 박제 기록 바로가기를 렌더링합니다.
 */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * 요트 목록 카드를 컨테이너에 그립니다.
 *
 * @param {HTMLElement} container
 * @param {Array<object>} yachts
 * @param {{ onStartChecklist: (yacht: object) => void, onViewLatestRecord: (yacht: object) => void }} handlers
 */
export function renderYachtList(container, yachts, { onStartChecklist, onViewLatestRecord }) {
  container.replaceChildren();

  if (!yachts.length) {
    const empty = el("div", "panel");
    empty.append(
      el("p", "", "등록된 요트가 없습니다. 상단의 '요트 등록 · 서류 관리' 탭에서 먼저 요트를 등록해 주세요.")
    );
    container.append(empty);
    return;
  }

  const grid = el("div", "card-grid");
  for (const yacht of yachts) {
    const card = el("article", "card yacht-card");

    const head = el("div", "yacht-card-head");
    const titleWrap = el("div");
    titleWrap.append(
      el("h3", "yacht-title", `${yacht.name} ⛵`),
      el("p", "yacht-meta", `${yacht.vessel_number} · 선주 ${yacht.owner_name}`)
    );

    const tokenBadge = yacht.mint_address
      ? el("span", "badge badge-success", "토큰 ✔")
      : el("span", "badge badge-neutral", "토큰 미발행");

    head.append(titleWrap, tokenBadge);

    const stats = el("div", "yacht-stats");
    stats.append(
      el("span", "", `오늘 출항 ${yacht.today_departures_count ?? 0}건`),
      el("span", "yacht-meta", yacht.latest_departure ? "최근 박제 있음" : "출항 기록 없음")
    );

    const actions = el("div", "card-actions");
    const prepareBtn = el("button", "btn-primary", "출항 준비");
    prepareBtn.type = "button";
    prepareBtn.addEventListener("click", () => onStartChecklist(yacht));
    actions.append(prepareBtn);

    if (yacht.latest_departure) {
      const recordBtn = el("button", "btn-sm", "최근 기록");
      recordBtn.type = "button";
      recordBtn.addEventListener("click", () => onViewLatestRecord(yacht));
      actions.append(recordBtn);
    }

    card.append(head, stats, actions);
    grid.append(card);
  }

  container.append(grid);
}
