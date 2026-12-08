// 공개 확인 판정 규칙. 실행: node --test tests/verdict.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { judge, missingFromDb, needsHeadcountCheck } from "../app/static/js/domain/verdict.js";

const HASH = "a".repeat(64);
const AT = "2026-12-07T01:00:00+00:00";
const after = (seconds) => new Date(Date.parse(AT) + seconds * 1000);
const run = (chain = {}, rest = {}) => judge({
  chain: { failed: false, memo: `ahoy:v1:y1:${HASH}`, signers: ["Wallet"], blockTime: after(3), ...chain },
  hash: HASH, yachtId: "y1", recordedAt: AT, serviceWallet: "Wallet", ...rest,
});

test("제때 올린 그대로의 기록만 초록", () => {
  assert.equal(run().kind, "match");
  assert.equal(run({ blockTime: after(300) }).kind, "match");
  assert.equal(run({ blockTime: after(-300) }).kind, "match");
});

test("나중에 만든 기록은 내용이 같아도 초록이 아님", () => {
  const late = run({ blockTime: after(3 * 3600 + 12 * 60) });
  assert.equal(late.kind, "caution");
  assert.match(late.text, /3시간 12분 뒤/);
  assert.match(run({ blockTime: after(301) }).text, /5분 뒤/);
  assert.match(run({ blockTime: after(2 * 86400 + 3600) }).text, /2일 1시간 뒤/);
});

test("체인 시각이 더 이르거나 없으면 주의", () => {
  assert.equal(run({ blockTime: after(-301) }).kind, "caution");
  assert.equal(run({ blockTime: null }).kind, "caution");
  assert.equal(run({}, { recordedAt: "이상한 값" }).kind, "caution");
});

test("내용이나 요트가 다르면 불일치", () => {
  assert.equal(run({}, { hash: "b".repeat(64) }).kind, "mismatch");
  assert.equal(run({}, { yachtId: "y2" }).kind, "mismatch");
});

test("다른 지갑이 올렸으면 불일치, 서비스 지갑을 모르면 주의", () => {
  assert.equal(run({ signers: ["Other"] }).kind, "mismatch");
  assert.equal(run({}, { serviceWallet: null }).kind, "caution");
});

test("읽지 못했거나 실패한 거래는 불일치가 아니라 확인 불가", () => {
  assert.equal(run({}, { chain: null }).kind, "unknown");
  assert.equal(run({ failed: true }).kind, "unknown");
  assert.equal(run({ memo: "다른 서비스" }).kind, "unknown");
  assert.equal(run({ memo: undefined }).kind, "unknown");
});

test("여러 문제가 겹치면 더 심각한 쪽", () => {
  assert.equal(run({ blockTime: after(9999), signers: ["Other"] }).kind, "mismatch");
});

test("승객이 남긴 인원이 업체가 적은 승객 수보다 많을 때만 확인 필요", () => {
  const record = { passenger_count: 10, crew_count: 1 };
  assert.equal(needsHeadcountCheck(record, 0), false);
  assert.equal(needsHeadcountCheck(record, 9), false);
  assert.equal(needsHeadcountCheck(record, 10), true);
  assert.equal(needsHeadcountCheck({ passenger_count: 10, crew_count: null }, 10), false);
  assert.equal(needsHeadcountCheck({ passenger_count: 10 }, 11), true);
});

test("체인에는 있는데 DB에 없는 이 요트의 기록만 찾음", () => {
  const h = (c) => c.repeat(64);
  const tx = (signature, memo) => ({ signature, memo });
  const yacht = {
    id: "y1",
    documents: [{ tx_signature: null, record_sha256: null, sha256: h("1") }],
    departures: [{ tx_signature: "S2", sha256: h("2"), arrival_tx_signature: null, arrival_sha256: h("3") }],
    passenger_counts: [{ tx_signature: null, sha256: h("4") }],
  };
  const found = missingFromDb([
    tx("S1", `ahoy:v1:y1:${h("1")}`), // 거래 번호를 저장하지 않던 예전 서류
    tx("S2", `ahoy:v1:y1:${h("9")}`), // 내용을 바꾼 기록은 지운 것이 아님
    tx("S3", `ahoy:v1:y1:${h("3")}`), tx("S4", `ahoy:v1:y1:${h("4")}`),
    tx("S5", `ahoy:v1:y2:${h("5")}`), // 다른 요트
    tx("S6", "ahoy:v1:capacity:y1:10"), tx("S7", `ahoy:v1:yacht:y1:capacity:10:${h("7")}`), tx("S8", "hello"),
    tx("S9", `ahoy:v1:y1:${h("8")}`),
  ], yacht);
  assert.deepEqual(found.map((item) => item.signature), ["S9"]);
});
