---
name: qoo10-collect
description: Use when the user asks to run, resume, or debug a Qoo10 collection run in this repo — "qoo10 수집", "qoo10 크롤링 돌려줘", "sdp부터 다시", a stage that failed verification, or 523/차단 troubleshooting. Covers run_qoo10.sh stages, throttle injection, and per-stage verification.
---

# Qoo10 수집

`./run_qoo10.sh` 가 수집 → 검증 → 실패 시 느리게 자동 재실행까지 전부 한다.
직접 `scrapy crawl` 을 치지 말 것 — 단계 순서와 멱등 처리(중복 행 삭제)를 건너뛰게 된다.

## 실행

```bash
docker info >/dev/null 2>&1 || open -a Docker   # 데몬 먼저. 기동까지 20~30초
./run_qoo10.sh --dry-run    # 수집만, 메일 없음
./run_qoo10.sh              # 수집 + 메일 발송
```

메일 발송은 외부로 나가는 동작이다. 사용자가 명시하지 않았으면 `--dry-run` 으로 돌리고 끝나고 물어볼 것.

전체 실행은 몇 시간 걸린다. `run_in_background: true` 로 띄우고 로그를 Monitor 로 지켜볼 것:

```
tail -f <log> | grep -E --line-buffered "^=== |\[verify |Traceback|!! "
```

## 단계

`category → plp → sdp → shop → report`

각 단계가 끝나면 `scripts/verify_qoo10.py` 가 DB 를 검사한다. 떨어지면 같은 단계를
`RETRY_OPTS` 사다리(지연 0.5 → 1.0 → 2.0초)로 최대 3회 다시 돌린다. 3회 다 실패하면 exit 1.

| 단계 | 통과 조건 |
|---|---|
| category | 이번 배치 행 > 0 |
| plp | JP/KR 각각 행 > 0 **그리고** category3 커버리지 ≥ `QOO10_PLP_MIN_CAT_PCT`(90%) |
| sdp | 행 > 0, `company IS NULL` ≤ `QOO10_SDP_MAX_NULL_PCT`(10%), url 중복 0 |
| shop | 행 > 0 |
| report | CSV 행 > 0 (`report_qoo10.py` 가 자체 판정) |

검증 기준일은 실행 시작일(`RUN_DATE`)이고 `year_date >= RUN_DATE` 로 센다 — 수집이 자정을 넘겨도 샌다.

## 멈춤(hang) 처리

plp 는 프로세스 3개를 동시에 돌린다. 하나가 playwright 에 물려 영원히 안 끝나는 일이 실제로 두 번 있었다.

**원인**: plp 요청 하나에 `PageMethod('evaluate', ...)` 가 50개 붙는다(`SCRAPY_PLAYWRIGHT_SCROLLS`).
`PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT` 은 `page.goto()` 만 덮고, scrapy-playwright 0.0.44 는
`DOWNLOAD_TIMEOUT` 도 `set_default_timeout` 도 쓰지 않는다. 그래서 evaluate 루프에는
어떤 시간 제한도 없다. 페이지 JS 가 멈추면 다운로드가 영원히 안 끝난다.

**`CLOSESPIDER_TIMEOUT_NO_ITEM` 만으로는 안 끊긴다.** 엔진은 닫기 전에 in-flight 요청을
기다리는데 그 요청이 바로 물린 요청이다. 실측에서 closespider 가 300초마다 재발화하며
40분이 지나도 컨테이너가 안 내려갔다. 로그에 이렇게 반복해서 찍힌다:

```
INFO: Closing spider since no items were produced in the last 300 seconds.   (13:03)
INFO: Closing spider since no items were produced in the last 300 seconds.   (13:13)
```

그래서 세 겹으로 막는다:

1. `CLOSESPIDER_TIMEOUT_NO_ITEM` (plp/category/shop 300초, sdp 900초) — 정상적으로 닫힐 수 있는
   경우엔 이게 깔끔하게 끝낸다.
2. **컨테이너 안 GNU `timeout -k 60 <N>`** — 1번이 안 먹을 때의 실질적 백스톱.
   TERM 후 60초 뒤 KILL. scrapy 안에는 물린 다운로드를 취소할 훅이 없어서
   프로세스를 소유한 계층에서 끊는 수밖에 없다.
   `QOO10_PLP_MAX_SECONDS`(2h) / `QOO10_SDP_MAX_SECONDS`(6h) / `QOO10_STAGE_MAX_SECONDS`(1h)
3. `wait "$p" || true` — 한 프로세스가 죽어도 나머지 단계가 계속 간다.

KILL 되면 파이프라인의 `close_spider` 커밋이 안 돈다. plp/sdp 파이프라인은 100건마다
커밋하므로 손실은 100행 미만이고, 그 몫은 verify 가 잡아 자동 재실행이 메운다.

조절: `QOO10_NO_ITEM_TIMEOUT=600` / `QOO10_SDP_NO_ITEM_TIMEOUT=1200`

## 재개 / 부분 실행

```bash
./run_qoo10.sh --from sdp    # sdp 부터 끝까지
./run_qoo10.sh plp           # plp 만

# JP 는 이미 DB 에 들어갔고 KR 만 남았을 때 (JP 재수집 안 함)
QOO10_PLP_REGIONS=KR QOO10_RUN_DATE=2026-10-26 ./run_qoo10.sh --from plp --dry-run
```

`QOO10_PLP_REGIONS` 는 재시도 시 DELETE 범위도 같이 좁힌다 — KR 만 돌 때 JP 행은 안 지운다.

중간 단계부터 재개할 땐 `QOO10_RUN_DATE=2026-10-26` 를 같이 넘겨 원래 배치 날짜를 고정할 것.
안 그러면 어제 시작한 수집을 오늘 이어받을 때 검증이 오늘 행만 세서 오판한다.

## 수집 속도 조절 (523 차단 대응)

spider 의 `custom_settings` 는 기본값일 뿐이다. scrapy 는 cmdline `-s` 가 더 높은 우선순위라,
스크립트가 환경변수를 그대로 흘려보낸다. **spider 파일을 고치지 말 것.**

```bash
QOO10_SDP_OPTS="-s DOWNLOAD_DELAY=0.6 -s AUTOTHROTTLE_TARGET_CONCURRENCY=2" ./run_qoo10.sh sdp
```

`QOO10_CATEGORY_OPTS` / `QOO10_PLP_OPTS` / `QOO10_SDP_OPTS` / `QOO10_SHOP_OPTS`.

주요 노브:
- `DOWNLOAD_DELAY` — 올린다
- `AUTOTHROTTLE_TARGET_CONCURRENCY` — 내린다. **`CONCURRENT_REQUESTS_PER_DOMAIN` 보다 우선한다**
- `CONCURRENT_REQUESTS`

## 증상별 대응

- **sdp 검증이 NULL 비율로 계속 떨어짐** → 523 차단. `QOO10_SDP_OPTS` 로 더 느리게. 로그의 `block_page_detected` 카운터로 확인.
- **plp 검증이 커버리지로 떨어짐** → playwright `TimeoutError` 로 카테고리가 통째로 빠진 것. `PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT` 을 올리거나 `QOO10_PLP_OPTS` 로 동시성을 낮춘다.
- **url 중복** → 재실행이 중간에 죽어 생긴다. `./run_qoo10.sh sdp` 재시도가 `mode=missing` 으로 돌며 `CLEANUP_QUERY` 가 정리한다.

## 주의

파이프라인에 `ON CONFLICT` 가 없다. 그래서 재시도는 sdp 를 뺀 나머지 단계에서 해당 테이블의
`year_date >= RUN_DATE` 행을 먼저 지운다. 수동으로 `scrapy crawl` 을 다시 돌리면 중복 행이 쌓인다.
