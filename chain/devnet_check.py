"""실행 중인 서버로 요트 토큰·서류·출항·입항 기록을 실제 devnet 에 쓰고, 체인에서 다시 읽어 대조합니다.

사용법 (서버에서): docker compose exec ahoy-marina python -m chain.devnet_check [BASE_URL]
  - BASE_URL 기본값 http://127.0.0.1:8000, 로그인 정보는 AHOY_BASIC_AUTH_FILE(/secrets/basic-auth.txt)
  - 지갑 주소는 AHOY_WALLET_ADDRESS, 없으면 AHOY_SOLANA_KEYPAIR(/secrets/solana-devnet.json)의 공개키.
  - 서버 밖에서도 됩니다: AHOY_WALLET_ADDRESS=주소 python -m chain.devnet_check https://배포주소
  - 점검용 요트 1척과 기록이 실제 DB·체인에 남습니다(삭제 API 없음).
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import httpx

from chain import read_recorded_hash, solana_memo, solana_token

failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {label}{'  ' + detail if detail else ''}")
    if not ok:
        failures.append(label)
    return ok


def rpc(method: str, params: list) -> dict:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return httpx.post(solana_memo.rpc_url(), json=body, timeout=30).json()


def until(read, seconds: int = 60):
    """devnet 확정까지 몇 초 걸리므로, 값이 나올 때까지 다시 읽습니다."""
    deadline = time.monotonic() + seconds
    while True:
        value = read()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(3)


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "http://127.0.0.1:8000"
    user, _, password = Path(os.environ.get("AHOY_BASIC_AUTH_FILE", "/secrets/basic-auth.txt")).read_text(
        encoding="utf-8").strip().partition(":")
    staff = httpx.Client(base_url=base, auth=(user, password), timeout=90)
    public = httpx.Client(base_url=base, timeout=30)
    # 서버 밖에서 돌릴 때는 키 없이 지갑 주소만 AHOY_WALLET_ADDRESS 로 줍니다.
    wallet = os.environ.get("AHOY_WALLET_ADDRESS") or str(solana_memo.load_keypair(solana_memo.keypair_path()).pubkey())
    print(f"server {base}  rpc {solana_memo.rpc_url()}  wallet {wallet}")

    check("잠금: 로그인 없이 요트 목록 401", public.get("/yachts").status_code == 401)
    check("잠금: 로그인 없이 요트 등록 401", public.post("/yachts", json={}).status_code == 401)

    # 요트 등록 → 토큰 발행
    # 같은 선박번호는 거절되므로 실행할 때마다 다른 번호를 씁니다.
    body = {"name": "점검용-devnet", "vessel_number": f"CHECK-{int(time.time())}", "owner_name": "점검", "capacity": 4}
    yacht = staff.post("/yachts", json=body).json()
    yacht_id = yacht["id"]
    mint = yacht.get("mint_address")
    if check("요트 등록 + 토큰 발행", bool(mint), f"yacht={yacht.get('id')} mint={mint}"):
        account = until(lambda: rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}]).get("result", {}).get("value"))
        check("체인: 토큰 mint 계정 존재", bool(account))
        digest = hashlib.sha256(yacht["registration_json"].encode("utf-8")).hexdigest()
        memo = until(lambda: solana_memo.read_memo(yacht["registration_tx_signature"]))
        check("체인: 발행 거래에 정원과 등록 지문", memo == solana_token.yacht_memo(yacht["id"], 4, digest), f"memo={memo}")
    check("등록: 같은 선박번호 409", staff.post("/yachts", json=body).status_code == 409)
    history = staff.get(f"/yachts/{yacht['id']}").json()
    check("조회: 요트 정보에 mint 저장됨", history.get("mint_address") == mint)
    check("조회: 요트 목록에 포함", any(y["id"] == yacht["id"] for y in staff.get("/yachts").json()))

    # 서류 업로드 → 기록 지문 Memo
    content = f"devnet check {time.time()}".encode()
    doc = staff.post(f"/yachts/{yacht['id']}/documents", data={"kind": "정비"},
                     files={"file": ("check.txt", content, "text/plain")}).json()
    check("서류 업로드", doc.get("sha256") == hashlib.sha256(content).hexdigest())
    doc_sig = doc.get("tx_signature")
    on_chain = until(lambda: read_recorded_hash(yacht["id"], doc_sig)) if doc_sig else None
    check("체인: 서류 기록 지문 = 체인 Memo", bool(on_chain) and on_chain == doc.get("record_sha256"), f"tx={doc_sig}")
    stored = staff.get(f"/yachts/{yacht['id']}").json()["documents"]
    check("조회: 서류 이력", any(d["record_sha256"] == doc.get("record_sha256") for d in stored))

    # 출항 기록 → Memo → 공개 페이지 데이터로 재계산해 대조
    checks = {k: True for k in ("manifest_checked", "id_verified", "lifejacket_worn", "safety_weather_briefed")}
    over = staff.post(f"/yachts/{yacht['id']}/departures", json={"passenger_count": 5, "crew_count": 5, "checks": checks})
    check("출항: 정원 초과 422", over.status_code == 422)
    dep = staff.post(f"/yachts/{yacht['id']}/departures", json={"passenger_count": 3, "crew_count": 1, "checks": checks}).json()
    sig = dep.get("tx_signature")
    check("출항 기록 저장 + Memo 전송", bool(sig), f"tx={sig}")
    original = public.get(f"/public/departures/{dep.get('id')}")
    check("공개: 로그인 없이 원본 조회 200", original.status_code == 200)
    if sig and original.status_code == 200:
        recomputed = hashlib.sha256(original.json()["canonical_json"].encode("utf-8")).hexdigest()
        on_chain = until(lambda: read_recorded_hash(yacht["id"], sig))
        check("체인: 공개 원본 재계산 해시 = 체인 Memo", recomputed == on_chain, f"{recomputed[:16]}… vs {(on_chain or '')[:16]}…")
        check("공개: 원본에 개인정보 없음", "inspector" not in original.json()["canonical_json"])
        check("공개: 서비스 지갑 주소", original.json()["service_wallet"] == wallet)
    check("공개: 확인 페이지 200", public.get(f"/verify/{dep.get('id')}").status_code == 200)
    check("공개: QR 200", public.get(f"/verify/{dep.get('id')}/qr.svg").status_code == 200)
    check("조회: 출항 이력", any(d["id"] == dep.get("id") for d in staff.get(f"/yachts/{yacht['id']}/departures").json()))

    # 승객이 QR 로 남긴 인원 → Memo (로그인 없이, 쿠키로 한 번만)
    boarding = f"/public/boarding/{staff.get(f'/yachts/{yacht_id}').json()['boarding_token']}"
    public.get(boarding)
    check("승객: 일행 인원 남기기", public.post(boarding, json={"people": 2}).status_code == 201)
    check("승객: 같은 브라우저는 한 번만 409", public.post(boarding, json={"people": 2}).status_code == 409)
    [count] = public.get(f"/public/departures/{dep.get('id')}").json()["passenger_counts"]
    on_chain = until(lambda: read_recorded_hash(yacht_id, count["tx_signature"])) if count["tx_signature"] else None
    check("체인: 승객 인원 해시 = 체인 Memo",
          on_chain == hashlib.sha256(count["canonical_json"].encode("utf-8")).hexdigest(), f"tx={count['tx_signature']}")

    # 입항 → Memo
    arrived = staff.post(f"/departures/{dep.get('id')}/arrival").json()
    arrival_sig = arrived.get("arrival_tx_signature")
    on_chain = until(lambda: read_recorded_hash(yacht["id"], arrival_sig)) if arrival_sig else None
    check("체인: 입항 해시 = 체인 Memo", bool(on_chain) and on_chain == arrived.get("arrival_sha256"), f"tx={arrival_sig}")
    print(f"공개 확인 페이지: {base}/verify/{dep.get('id')}")

    print("\n" + ("모두 통과" if not failures else f"실패 {len(failures)}건: " + ", ".join(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
