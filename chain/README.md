# chain/

Solana와 주고받는 코드는 모두 여기에 있습니다. `app/`은 `create_yacht_token`, `record_capacity`, `record_hash`, `service_wallet_address`만 부릅니다.

## 무엇을 남기나

| 언제 | Solana에 남는 것 |
|---|---|
| 요트 등록 | 토큰 1개 발행(추가 발행 불가). Memo `ahoy:v1:yacht:<yacht_id>:capacity:<정원>:<등록 지문>` |
| 서류, 출항, 입항, 승객 인원 | Memo `ahoy:v1:<yacht_id>:<sha256>` |
| 정원 변경 | Memo `ahoy:v1:capacity:<yacht_id>:<정원>` |

- 네트워크는 devnet만 씁니다. `AHOY_SOLANA_RPC_URL`에는 `devnet`이 들어가거나 로컬 주소여야 합니다.
- 지갑은 `/secrets/solana-devnet.json`입니다(`AHOY_SOLANA_KEYPAIR`로 변경 가능). 키는 출력하거나 로그에 남기지 않습니다.
- 지갑이 없거나 체인 오류가 나도 DB 저장은 됩니다. 보내지 못한 출항·입항 기록은 `POST /departures/{id}/chain`으로 다시 보냅니다.

## 서버 첫 설정

```bash
# 1. 지갑 만들기 (공개키만 출력)
docker compose run --rm -v /home/to/ahoy-secrets:/out ahoy-marina python -m chain.keygen /out/solana-devnet.json
# 2. 출력된 주소에 https://faucet.solana.com (Devnet)에서 SOL을 받고 실행
docker compose up -d
# 3. 전체 점검 (단계마다 PASS/FAIL)
docker compose exec ahoy-marina python -m chain.devnet_check
```

3번을 실행하면 `점검용-devnet` 요트와 그 기록이 실제 DB와 devnet에 남습니다. 운영 중인 서버에서는 실행하지 마세요.
