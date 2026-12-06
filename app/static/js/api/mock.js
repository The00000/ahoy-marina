/**
 * 백엔드 미연결 상태에서 화면 동작을 검증하기 위한 Mock 저장소.
 *
 * localStorage 를 사용하므로 새로고침 후에도 등록/박제 이력이 유지되며,
 * 상단의 "초기화" 버튼으로 언제든 초기 해커톤 데모 상태로 되돌릴 수 있습니다.
 */

import { buildChecklistPayload, canonicalizeJson, sha256Hex } from "../domain/canonical.js";

const STORAGE_KEY = "ahoy_marina_mock_v1";

function todayIsoAt(hourMinute) {
  const now = new Date();
  const yyyy = now.getFullYear();
  const mm = String(now.getMonth() + 1).padStart(2, "0");
  const dd = String(now.getDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}T${hourMinute}:00+09:00`;
}

async function createSeedData() {
  const dep1Payload = buildChecklistPayload({
    yachtId: "yacht-abc-001",
    inspectorName: "김선장",
    passengerCount: 5,
    checks: {
      manifest_checked: true,
      id_verified: true,
      lifejacket_worn: true,
      safety_weather_briefed: true,
    },
    checkedAt: todayIsoAt("09:30"),
  });
  const dep1Json = canonicalizeJson(dep1Payload);
  const dep1Hash = await sha256Hex(dep1Json);

  const dep2Payload = buildChecklistPayload({
    yachtId: "yacht-abc-001",
    inspectorName: "김선장",
    passengerCount: 4,
    checks: {
      manifest_checked: true,
      id_verified: true,
      lifejacket_worn: true,
      safety_weather_briefed: true,
    },
    checkedAt: todayIsoAt("14:10"),
  });
  const dep2Json = canonicalizeJson(dep2Payload);
  const dep2Hash = await sha256Hex(dep2Json);

  return {
    yachts: [
      {
        id: "yacht-abc-001",
        name: "ABC호",
        vessel_number: "BS-2041",
        owner_name: "김선장",
        created_at: "2026-12-01T09:00:00+09:00",
        mint_address: "7xKXwM9vR4nQ2Lp8tY3cF6hJ1dZ5bV9pQmA",
      },
      {
        id: "yacht-seastar-002",
        name: "Sea Star",
        vessel_number: "BC-204",
        owner_name: "박해양",
        created_at: "2026-12-03T11:20:00+09:00",
        mint_address: "4mN9pL2xK8vQ7rT5wB1cD6fH3jY8sZ2kWeR",
      },
      {
        id: "yacht-blue-003",
        name: "블루마린호",
        vessel_number: "JJ-8812",
        owner_name: "이마린",
        created_at: "2026-12-05T15:00:00+09:00",
        mint_address: null,
      },
    ],
    documents: [
      {
        id: "doc-seed-001",
        yacht_id: "yacht-abc-001",
        kind: "등록증",
        sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        created_at: "2026-12-01T09:05:00+09:00",
        tx_signature: "5MockTxSigRegistrationAbc001Devnet",
        is_mock: true,
      },
    ],
    departures: [
      {
        id: "dep-seed-001",
        yacht_id: "yacht-abc-001",
        inspector_name: dep1Payload.inspector_name,
        passenger_count: dep1Payload.passenger_count,
        checks: dep1Payload.checks,
        manifest_file_name: null,
        manifest_file_sha256: null,
        sha256: dep1Hash,
        canonical_json: dep1Json,
        tx_signature: "3MockTxSigDepartureAbc001MorningDevnet",
        created_at: dep1Payload.checked_at,
        is_mock: true,
      },
      {
        id: "dep-seed-002",
        yacht_id: "yacht-abc-001",
        inspector_name: dep2Payload.inspector_name,
        passenger_count: dep2Payload.passenger_count,
        checks: dep2Payload.checks,
        manifest_file_name: null,
        manifest_file_sha256: null,
        sha256: dep2Hash,
        canonical_json: dep2Json,
        tx_signature: "4MockTxSigDepartureAbc001AfternoonDevnet",
        created_at: dep2Payload.checked_at,
        is_mock: true,
      },
    ],
  };
}

async function loadDb() {
  const raw = localStorage.getItem(STORAGE_KEY);
  if (raw) {
    try {
      return JSON.parse(raw);
    } catch {
      // 손상된 경우 초기 시드로 복구
    }
  }
  const seed = await createSeedData();
  saveDb(seed);
  return seed;
}

function saveDb(db) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(db));
}

function randomHex(length) {
  const bytes = new Uint8Array(Math.ceil(length / 2));
  crypto.getRandomValues(bytes);
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, length);
}

function isSameLocalDay(isoA, dateB) {
  const d = new Date(isoA);
  return (
    d.getFullYear() === dateB.getFullYear() &&
    d.getMonth() === dateB.getMonth() &&
    d.getDate() === dateB.getDate()
  );
}

export async function resetMockDb() {
  const seed = await createSeedData();
  saveDb(seed);
  return seed;
}

export async function mockListYachts() {
  const db = await loadDb();
  const today = new Date();
  return db.yachts.map((yacht) => {
    const yachtDeps = db.departures.filter((d) => d.yacht_id === yacht.id);
    const todayCount = yachtDeps.filter((d) => isSameLocalDay(d.created_at, today)).length;
    const latestDeparture = yachtDeps.length
      ? [...yachtDeps].sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
      : null;
    return {
      ...yacht,
      today_departures_count: todayCount,
      latest_departure: latestDeparture,
    };
  });
}

export async function mockGetYachtHistory(yachtId) {
  const db = await loadDb();
  const yacht = db.yachts.find((y) => y.id === yachtId);
  if (!yacht) throw new Error("요트를 찾을 수 없습니다.");
  const documents = db.documents
    .filter((d) => d.yacht_id === yachtId)
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const departures = db.departures
    .filter((d) => d.yacht_id === yachtId)
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
  return { ...yacht, documents, departures };
}

export async function mockRegisterYacht({ name, vessel_number, owner_name }) {
  const db = await loadDb();
  const yacht = {
    id: randomHex(32),
    name: name.trim(),
    vessel_number: vessel_number.trim(),
    owner_name: owner_name.trim(),
    created_at: new Date().toISOString(),
    mint_address: `MockMint${randomHex(24)}`,
  };
  db.yachts.unshift(yacht);
  saveDb(db);
  return yacht;
}

export async function mockUploadDocument(yachtId, kind, file) {
  const db = await loadDb();
  const yacht = db.yachts.find((y) => y.id === yachtId);
  if (!yacht) throw new Error("요트를 찾을 수 없습니다.");
  const buffer = await file.arrayBuffer();
  const sha256 = await sha256Hex(buffer);
  const doc = {
    id: randomHex(32),
    yacht_id: yachtId,
    kind,
    sha256,
    created_at: new Date().toISOString(),
    tx_signature: `MockDocTx${randomHex(24)}`,
    is_mock: true,
  };
  db.documents.push(doc);
  saveDb(db);
  return doc;
}

export async function mockCreateDeparture(yachtId, payload, { simulateChainFailure = false } = {}) {
  const db = await loadDb();
  const yacht = db.yachts.find((y) => y.id === yachtId);
  if (!yacht) throw new Error("요트를 찾을 수 없습니다.");

  const checkedAt = payload.checked_at || new Date().toISOString();
  const canonicalObj = buildChecklistPayload({
    yachtId,
    inspectorName: payload.inspector_name,
    passengerCount: payload.passenger_count,
    checks: payload.checks,
    checkedAt,
    manifestFileName: payload.manifest_file_name || null,
    manifestFileSha256: payload.manifest_file_sha256 || null,
  });
  const canonicalJson = canonicalizeJson(canonicalObj);
  const sha256 = await sha256Hex(canonicalJson);

  const record = {
    id: `dep-${randomHex(12)}`,
    yacht_id: yachtId,
    inspector_name: canonicalObj.inspector_name,
    passenger_count: canonicalObj.passenger_count,
    checks: canonicalObj.checks,
    manifest_file_name: canonicalObj.manifest_file_name,
    manifest_file_sha256: canonicalObj.manifest_file_sha256,
    sha256,
    canonical_json: canonicalJson,
    tx_signature: simulateChainFailure ? null : `MockTx${randomHex(28)}`,
    created_at: checkedAt,
    is_mock: true,
  };
  db.departures.push(record);
  saveDb(db);
  return record;
}
