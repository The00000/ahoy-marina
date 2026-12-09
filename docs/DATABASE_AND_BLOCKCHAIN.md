# 데이터와 블록체인

DB에는 기록 원본을 저장하고, Solana devnet에는 그 원본의 SHA-256 지문만 남긴다. 둘을 비교하면 DB 기록이 나중에 바뀌었는지 알 수 있다.

## 1. DB 테이블 (SQLite)

| 테이블 | 담는 것 |
|---|---|
| `yachts` | 요트 이름, 선박번호, 선주, 정원, 토큰 mint 주소, 승객용 QR 토큰 |
| `capacity_changes` | 정원 변경 이력 |
| `documents` | 서류(등록증, 정비, 보험) 파일 지문과 기록 지문. 파일은 `uploads/`에 저장 |
| `departures` | 출항 기록(승선 인원, 선원 수, 정원, 점검 항목)과 입항 기록 |
| `passenger_counts` | 승객이 QR로 남긴 일행 인원. 취소는 음수 행으로 쌓음 |
| `demo_backups` | 위변조 시연에서 바꾸기 전 원래 값 |

각 기록 행에는 지문을 계산한 원본 문자열(`canonical_json`), 그 SHA-256, Solana 거래 서명이 함께 저장된다.

## 2. 지문 계산

원본 객체를 키 정렬, 공백 없는 JSON 문자열로 만들고 UTF-8 바이트의 SHA-256을 구한다.

```json
{"capacity":10,"checks":{"id_verified":true,"lifejacket_worn":true,"manifest_checked":true,"safety_weather_briefed":true},"created_at":"2026-12-08T01:02:03+00:00","crew_count":1,"passenger_count":5,"schema":"ahoy:departure:v4","yacht_id":"0123456789abcdef0123456789abcdef"}
```

검증할 때는 객체를 다시 만들지 않고 저장된 문자열 그대로 해시한다.

## 3. Solana에 남기는 것

| 언제 | 기록 |
|---|---|
| 요트 등록 | SPL 토큰 1개 발행, 추가 발행 권한 제거. Memo `ahoy:v1:yacht:<요트ID>:capacity:<정원>:<등록 지문>` |
| 서류, 출항, 입항, 승객 인원 | Memo `ahoy:v1:<요트ID>:<지문>` |
| 정원 변경 | Memo `ahoy:v1:capacity:<요트ID>:<정원>` |

- 이름, 선박번호, 선주, 서류 파일은 체인에 올리지 않는다. 요트 ID와 지문만 공개된다.
- 별도 스마트컨트랙트 없이 SPL Token과 Memo 프로그램을 쓴다. 수수료는 서비스 지갑이 낸다.
- 체인 전송이 실패해도 DB 저장은 된다. 서명이 빈 출항·입항 기록은 다시 보낼 수 있다.

## 4. 검증

**공개 확인 (`/verify/{id}`)**: 브라우저가 원본 문자열을 해시하고, Solana에서 거래를 직접 읽어 비교한다.

| 조건 | 판정 |
|---|---|
| 거래를 읽지 못함 | 확인할 수 없음 |
| Memo의 지문이나 요트 ID가 다름, 서비스 지갑이 올린 거래가 아님 | 불일치 |
| 거래 시각이 원본 시각과 5분 넘게 차이 남 | 주의 |
| 모두 통과 | 일치 |

**위변조 확인 (관리자)**: 한 요트의 모든 기록을 체인과 비교한다. 서비스 지갑의 최근 거래 1000건에서 이 요트의 Memo를 찾아, DB에 없는 지문이 있으면 지워진 기록으로 표시한다.

**증명하는 것**: 기록이 적힌 시각 무렵 서비스 지갑으로 올라갔고, 그 뒤 바뀌거나 지워지지 않았다.

**증명하지 못하는 것**: 처음부터 틀리게 입력한 기록, 점검을 실제로 했는지 여부. 체인에는 지문만 있어 지워진 기록의 내용은 되살릴 수 없다.

## 5. 위변조 시연

`AHOY_DEMO=1`이면 관리자에게 DB 수정 메뉴가 보인다. 체인에 알리지 않고 실제 DB의 출항 인원, 요트 정보를 바꾸거나 출항 기록을 지울 수 있고, 원래대로 되돌릴 수 있다. 시연을 끄기 전에 바꾼 기록을 먼저 되돌린다.

## 6. API

| 경로 | 권한 | 하는 일 |
|---|---|---|
| `POST /yachts`, `PATCH /yachts/{id}` | 관리자 | 요트 등록, 정원 변경 |
| `POST /yachts/{id}/documents` | 관리자 | 서류 업로드 (최대 10 MiB) |
| `POST /yachts/{id}/departures` | 관리자, 대여업체 | 출항 기록. 정원 초과, 이미 운항 중이면 거절 |
| `POST /departures/{id}/arrival` | 관리자, 대여업체 | 입항 기록 |
| `POST /departures/{id}/chain` | 관리자, 대여업체 | 체인에 못 간 출항·입항 다시 보내기 |
| `GET /yachts`, `GET /yachts/{id}` | 관리자, 대여업체 | 요트 목록과 상세 |
| `POST`, `DELETE /public/boarding/{token}` | 누구나 | 승객 인원 남기기, 취소 (브라우저당 출항 한 번) |
| `GET /public/departures` | 누구나 | 선박번호로 최근 출항 조회 |
| `GET /public/departures/{id}` | 누구나 | 출항 원본과 거래 서명 |
| `PUT`, `DELETE /demo/records/{id}`, `POST /demo/records/{id}/restore` | 관리자, 시연 켰을 때만 | DB 값 바꾸기, 지우기, 되돌리기 |

코드 위치: DB는 [app/storage.py](../app/storage.py), API는 [app/main.py](../app/main.py), 체인은 [chain/](../chain/), 판정은 [verdict.js](../app/static/js/domain/verdict.js).
