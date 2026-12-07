# 출항 안전 증빙 보강 구현 계획

**Spec:** [설계](../specs/2026-12-07-safety-evidence-design.md). 2026-12-07 승인("이번에 안 하는 것" 제외). 이 세션에서 직접 구현한다.

**공통 제약:** 새 의존성 없음. 기존 원본 JSON·해시·거래 번호는 바꾸지 않음. 열 추가만 함. 파일명은 관리자에게만 보임.

## 이름과 계약
| 무엇 | 계약 |
|---|---|
| `domain/verdict.js` | `judge({ chain, hash, yachtId, recordedAt, serviceWallet }) → { kind, text }`, kind는 `match`·`caution`·`mismatch`·`unknown` |
| `chain.service_wallet_address()` | 공개 주소 문자열, 지갑이 없거나 읽지 못하면 `None` |
| `yachts.capacity` | INTEGER NULL, API 1~200 |
| `departures` 추가 열 | `capacity`, `arrived_at`, `arrival_json`, `arrival_sha256`, `arrival_tx_signature` |
| 운항 중 | `capacity IS NOT NULL AND arrived_at IS NULL`. 요트당 하나만 되도록 부분 UNIQUE 인덱스 |
| `documents` 추가 열 | `file_name`, `canonical_json`, `record_sha256`, `tx_signature` |
| `PATCH /yachts/{id}` | `{capacity}`, 관리자만 |
| `POST /departures/{id}/arrival` | 201, 이미 입항했거나 운항 중이 아니면 409 |
| `POST /departures/{id}/chain` | 비어 있는 출항·입항 거래만 다시 전송 |
| `GET /yachts` | 요트마다 `capacity`, `at_sea`(운항 중인 출항 기록 또는 null) |
| `GET /public/departures/{id}` | `service_wallet`, `arrival_json`, `arrival_tx_signature` 추가 |

## 작업
- [x] 1. 판정 함수: `tests/verdict.test.mjs`로 설계 표의 모든 줄과 5분 경계를 먼저 테스트
- [x] 2. 서버: 점검 4항목, 정원, 출항 v2, 입항, 재전송, 서류 기록 지문, 중복 선박번호, 예전 DB 이전. 테스트 먼저
- [x] 3. 업체 화면: 운항 중 목록, 입항, 정원 제한, 다시 보내기
- [x] 4. 관리자 화면: 현황, 정원 입력, 파일명, 같은 내용 안내
- [x] 5. 공개 화면: 새 판정, 정원·입항, 검증 상세
- [x] 6. 하단 메뉴, 쉬운 말, 문서, `devnet_check`, 브라우저 확인

## 특히 볼 것
- 예전 v1 QR이 계속 검증된다.
- 두 사람이 동시에 출항이나 입항을 눌러도 한 건만 저장된다.
- 배포 전에 열어 둔 탭의 오래된 요트 정보로 점검해도 서버 기준으로 막힌다.
- 공개 RPC가 느리거나 막혀도 빨간 "불일치"로 보이지 않는다.
- 같은 이름의 요트가 여럿이거나 이름이 길어도 휴대폰 화면이 깨지지 않는다.
