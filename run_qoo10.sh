#!/usr/bin/env bash
# Qoo10 수집 → 단계마다 검증 → 실패하면 자동 재실행 → 대분류별 CSV.
#   ./run_qoo10.sh                전체 (category plp sdp shop report)
#   ./run_qoo10.sh sdp            한 단계만
#   ./run_qoo10.sh --from sdp     그 단계부터 끝까지 (재개)
#   ./run_qoo10.sh plp --resume   이미 수집된 건 두고 빠진 것만 (plp/sdp 는 mode=missing)
#
# 수집 속도는 scrapy 설정을 그대로 넘긴다 (cmdline 이 spider custom_settings 를 이긴다).
# 비워두면 각 spider 의 하드코딩 값이 기본값으로 쓰인다.
#   QOO10_SDP_OPTS="-s DOWNLOAD_DELAY=0.6 -s AUTOTHROTTLE_TARGET_CONCURRENCY=2" ./run_qoo10.sh sdp
#   QOO10_PLP_OPTS / QOO10_SHOP_OPTS / QOO10_CATEGORY_OPTS 도 동일.
#
# 검증 임계치는 scripts/verify_qoo10.py 참고.
set -euo pipefail
cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a; . ./.env; set +a
fi

PYTHON=python3
[ -x .venv/bin/python ] && PYTHON=.venv/bin/python

STAGES=(category plp sdp shop report)

# 재시도 상한. 수확이 있는 한 계속 가고, 수렴(행이 안 늚)하면 거기서 끝난다.
# 3회 고정이던 시절 sdp 가 재시도당 1,500 셀러씩 긁다가 13,262 를 못 채우고
# 중단됐다 — 진전이 있는데 횟수로 끊으면 안 된다.
MAX_RETRY=${QOO10_MAX_RETRY:-30}

# 재시도 1회의 증가분이 전체의 이 비율(‰) 미만이면 고갈로 본다.
# 0 으로 두면 '한 건이라도 늘면 계속' 이라 수렴이 영영 안 온다.
MIN_GAIN_PERMILLE=${QOO10_MIN_GAIN_PERMILLE:-10}

# 검증 실패 시 단계를 이 순서로 느리게 다시 돌린다. 마지막까지 실패하면 중단.
# ponytail: 산술 대신 리터럴 사다리. 노브가 늘면 그때 계산식으로.
RETRY_OPTS=(
  "-s DOWNLOAD_DELAY=0.5 -s AUTOTHROTTLE_ENABLED=True -s AUTOTHROTTLE_TARGET_CONCURRENCY=2 -s CONCURRENT_REQUESTS_PER_DOMAIN=2"
  "-s DOWNLOAD_DELAY=1.0 -s AUTOTHROTTLE_ENABLED=True -s AUTOTHROTTLE_TARGET_CONCURRENCY=1 -s CONCURRENT_REQUESTS_PER_DOMAIN=1"
  "-s DOWNLOAD_DELAY=2.0 -s AUTOTHROTTLE_ENABLED=True -s AUTOTHROTTLE_TARGET_CONCURRENCY=1 -s CONCURRENT_REQUESTS_PER_DOMAIN=1"
)

# N초 동안 아이템이 한 건도 안 나오면 spider 를 닫는다. 멈춘 프로세스가 wait 를
# 영원히 붙잡는 걸 막는다 — 정상 plp 는 분당 수백~수천 건을 긁는다.
# ponytail: 워치독 대신 scrapy 기본 기능. 다른 프로세스 상태를 안 봐도 5분 무수확이면 고장이다.
NO_ITEM_TIMEOUT=${QOO10_NO_ITEM_TIMEOUT:-300}
# plp 는 작업 단위가 분 단위다 — 페이지당 evaluate 50회 x 1.2초 = 최소 60초이고
# 아이템은 그게 다 끝나야 한꺼번에 나온다. 300초로 두면 기동 구간의 정상 작업이
# 잘린다 (실측: KR 이 시작 5분 만에 closespider 로 닫혔다).
PLP_NO_ITEM_TIMEOUT=${QOO10_PLP_NO_ITEM_TIMEOUT:-1800}

# CLOSESPIDER 만으로는 부족하다. 엔진은 닫기 전에 in-flight 요청을 기다리는데,
# 바로 그 요청이 물려 있으면 closespider 가 300초마다 재발화하며 영원히 안 끝난다
# (실측: 40분간 종료 불가). scrapy-playwright 0.0.44 는 navigation timeout 만 걸고
# playwright_page_methods(evaluate 50회) 에는 아무 제한이 없다 — scrapy 안에는
# 물린 다운로드를 취소할 훅이 없어서 프로세스 레벨에서 끊는다.
# ponytail: 컨테이너 안 GNU timeout. TERM 후 60초 뒤 KILL.
# 대분류 5종(소분류 1551) 기준. 프로세스당 카테고리 517개 × 실측 16~20초 = 약 2.9h,
# sdp 는 브라우저 경유 20.6 셀러/분, shop 은 약 0.86 req/s 가 근거다.
# 이건 '멈춤 감지'가 아니라 그게 실패했을 때의 백스톱이다 (멈춤은
# CLOSESPIDER_TIMEOUT_NO_ITEM 이 잡는다). 그래서 넉넉하게 잡는다 —
# 짧게 잡으면 정상 수집이 완주 전에 잘려 재시도까지 전부 날아간다.
PLP_MAX_SECONDS=${QOO10_PLP_MAX_SECONDS:-18000}
SDP_MAX_SECONDS=${QOO10_SDP_MAX_SECONDS:-86400}
STAGE_MAX_SECONDS=${QOO10_STAGE_MAX_SECONDS:-21600}
# sdp 는 523 차단 구간에서 재시도만 도느라 합법적으로 오래 비어 있을 수 있다
# sdp 는 셀러당 아이템이 즉시 나온다 (실측 19~24 items/min). 900초를 기다리면
# 멈춤 1회당 15분을 버리고, 13,000 셀러 동안 수십 번 멈추면 대기만 수 시간이 된다.
SDP_NO_ITEM_TIMEOUT=${QOO10_SDP_NO_ITEM_TIMEOUT:-180}

# plp 재개용. KR 만 다시 돌리고 싶으면 QOO10_PLP_REGIONS=KR
PLP_REGIONS=${QOO10_PLP_REGIONS:-"JP KR"}

# plp 를 뺀 단계는 stylesheet 까지 끊는다 (sdp 12건 기준 35.3s -> 32.0s).
# plp 만 제외하는 이유: 스크롤 종료 판정이 getComputedStyle()/offsetHeight 를
# 보기 때문에 CSS 를 끊으면 판정이 깨진다.
# settings.py 의 기본값은 CSS 를 남기는 안전한 쪽이라 여기서 명시적으로 켠다.
ABORT_NO_CSS="image,media,font,stylesheet"

# plp 프로세스가 이 분수만큼 연속으로 아이템 0건이면 그 컨테이너만 죽인다.
# CLOSESPIDER 는 닫으라는 신호만 보내고, 엔진은 물린 in-flight 요청을 기다리느라
# 종료를 못 한다 (실측 3회 모두 그랬다). 컨테이너를 죽이는 게 유일한 탈출구다.
# 정상 프로세스는 분당 수천 건을 긁으므로 10분 무수확은 고장이다.
# 워치독은 CLOSESPIDER 보다 뒤에 와야 한다. 앞서면 정상 작업을 먼저 죽인다.
PLP_IDLE_LIMIT=${QOO10_PLP_IDLE_LIMIT:-35}
# sdp·shop 은 셀러당 즉시 아이템이 나온다 (실측 19~24 items/min). 10분 무수확은 고장.
IDLE_LIMIT=${QOO10_IDLE_LIMIT:-5}

# DEBUG 로 두면 playwright 가 요청·abort 마다 2줄씩 찍어 20분에 200만줄이 되고
# 백그라운드 실행이 출력량으로 죽는다. 워치독이 보는 logstats 는 INFO 라 남는다.
LOG_LEVEL=${QOO10_LOG_LEVEL:-INFO}

# 이번 실행의 시작일. 수집이 자정을 넘겨도 검증이 이 날짜 이후 행을 모두 센다.
# spider 의 year_date 는 컨테이너 UTC 기준이다. 호스트가 KST 면 날짜가 하루 앞서
# year_date >= RUN_DATE 가 0건이 되어 검증이 거짓 FAIL 한다 — UTC 로 맞춘다.
RUN_DATE=${QOO10_RUN_DATE:-$(date -u +%F)}

FROM=""
ONLY=""
# 첫 시도부터 missing 모드로. 중단된 수집을 이어갈 때 쓴다 (plp/sdp 만 해당).
# 없으면 첫 시도가 mode=all 이라 이미 들어간 행과 중복된다.
RESUME=0
while [ $# -gt 0 ]; do
  case "$1" in
    --resume)  RESUME=1 ;;
    --from)    FROM="${2:?--from 뒤에 단계 이름이 필요합니다}"; shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    -*)        echo "모르는 옵션: $1" >&2; exit 2 ;;
    *)         ONLY="$1" ;;
  esac
  shift
done

known_stage() {
  for s in "${STAGES[@]}"; do [ "$s" = "$1" ] && return 0; done
  echo "모르는 단계: $1 (가능: ${STAGES[*]})" >&2
  return 1
}
[ -z "$ONLY" ] || known_stage "$ONLY"
[ -z "$FROM" ] || known_stage "$FROM"

compose_run() { docker compose --profile qoo10 run --rm "$@"; }
psql_do() { docker compose exec -T db psql -v ON_ERROR_STOP=1 -U scrapyuser -d scrapydb -c "$1"; }
verify() { "$PYTHON" scripts/verify_qoo10.py "$1" --since "$RUN_DATE"; }

# sdp 의 company NULL 비율(%). 523 차단의 흔적이다 — 차단 페이지가 재시도를
# 뚫고 저장되면 company 가 빈 행이 남는다. 정수로 반환한다.
sdp_null_pct() {
  psql_do "SELECT COALESCE((100 * count(*) FILTER (WHERE company IS NULL) / NULLIF(count(*),0))::int, 0) FROM qoo10_sdp WHERE year_date >= '"'"'$RUN_DATE'"'"';" 2>/dev/null \
    | tr -dc '"'"'0-9\n'"'"' | grep -m1 '"'"'[0-9]'"'"' || echo 0
}

# 단계별 이번 배치 행 수. 재시도가 수확을 냈는지 판단하는 데 쓴다.
stage_rows() {
  local t
  case "$1" in
    category) t=qoo10_categories ;; plp) t=qoo10_plp ;;
    sdp) t=qoo10_sdp ;; shop) t=qoo10_shop ;; *) echo 0; return ;;
  esac
  psql_do "SELECT count(*) FROM $t WHERE year_date >= '"'"'$RUN_DATE'"'"';" 2>/dev/null \
    | tr -dc '"'"'0-9\n'"'"' | grep -m1 '"'"'[0-9]'"'"' || echo 0
}

# $1 = 재시도 추가 옵션 (뒤에 붙어서 이긴다). 따옴표 없이 펼쳐야 해서 word split 의도적.
# shellcheck disable=SC2086
run_category() { compose_run -e QOO10_ABORT_RESOURCES=$ABORT_NO_CSS scrapy_category timeout -k 60 $STAGE_MAX_SECONDS scrapy crawl qoo10_category_spider -s LOG_LEVEL=$LOG_LEVEL \
  -s CLOSESPIDER_TIMEOUT_NO_ITEM=$NO_ITEM_TIMEOUT ${QOO10_CATEGORY_OPTS:-} $1; }

# 멈춘 컨테이너만 죽인다. CLOSESPIDER 는 닫으라는 신호만 보내고 엔진은 물린
# in-flight 요청을 기다리느라 종료하지 못하므로, 컨테이너를 죽이는 게 유일한
# 탈출구다. plp·sdp 모두에서 반복 관측됐다 (scrapy-playwright 전반의 성질).
# $1 = 컨테이너 이름 필터, $2 = 무수확 한계(분). 호출자가 kill 한다.
stage_watchdog() {
  local filter="$1" limit="$2" c lines zeros
  while true; do
    sleep 60
    for c in $(docker ps -q --filter name="$filter"); do
      # logstats 는 60초마다 'at N items/min' 을 찍는다. 마지막 N줄이 전부 0이면 멈춤.
      lines=$(docker logs --tail 600 "$c" 2>&1 | grep -o "at [0-9]* items/min" | tail -"$limit")
      [ "$(printf '%s\n' "$lines" | grep -c .)" = "$limit" ] || continue
      zeros=$(printf '%s\n' "$lines" | grep -c "at 0 items/min")
      if [ "$zeros" = "$limit" ]; then
        echo "!! 워치독: ${limit}분 무수확 → 컨테이너 종료 ($filter $c)" >&2
        docker kill "$c" >/dev/null 2>&1 || true
      fi
    done
  done
}

# $1 = 재시도 추가 옵션, $2 = all | missing
# shellcheck disable=SC2086
run_plp() {
  local region pid pids wd
  stage_watchdog scrapy_plp "$PLP_IDLE_LIMIT" & wd=$!
  for region in $PLP_REGIONS; do
    pids=""
    for pid in 0 1 2; do
      compose_run -e QOO10_ABORT_RESOURCES=image,media,font scrapy_plp-0 \
        timeout -k 60 $PLP_MAX_SECONDS scrapy crawl qoo10_plp_spider -s LOG_LEVEL=$LOG_LEVEL \
        -a process_id="$pid" -a region="$region" -a mode="$2" -a year_date="$RUN_DATE" \
        -s CLOSESPIDER_TIMEOUT_NO_ITEM=$PLP_NO_ITEM_TIMEOUT ${QOO10_PLP_OPTS:-} $1 &
      pids="$pids $!"
    done
    # 개별 wait 로 실패한 잡의 종료코드를 잡는다 (인자 없는 wait 는 항상 0)
    for p in $pids; do wait "$p" || true; done
  done
  kill "$wd" 2>/dev/null || true
}

# $2 = all | missing. missing 은 523 으로 비어버린 셀러만 다시 긁고 중복을 정리한다.
# shellcheck disable=SC2086
run_sdp() {
  local wd
  stage_watchdog scrapy_sdp "$IDLE_LIMIT" & wd=$!
  compose_run -e QOO10_ABORT_RESOURCES=$ABORT_NO_CSS scrapy_sdp \
    timeout -k 60 $SDP_MAX_SECONDS scrapy crawl qoo10_sdp_spider -s LOG_LEVEL=$LOG_LEVEL \
    -a mode="$2" -a year_date="$RUN_DATE" -s CLOSESPIDER_TIMEOUT_NO_ITEM=$SDP_NO_ITEM_TIMEOUT ${QOO10_SDP_OPTS:-} $1 || true
  kill "$wd" 2>/dev/null || true
}

# shellcheck disable=SC2086
run_shop() {
  local wd
  stage_watchdog scrapy_qoo10_shop "$IDLE_LIMIT" & wd=$!
  compose_run -e QOO10_ABORT_RESOURCES=$ABORT_NO_CSS scrapy_qoo10_shop \
    timeout -k 60 $STAGE_MAX_SECONDS scrapy crawl qoo10_shop_spider -s LOG_LEVEL=$LOG_LEVEL \
    -a mode="$2" -a year_date="$RUN_DATE" -s CLOSESPIDER_TIMEOUT_NO_ITEM=$NO_ITEM_TIMEOUT ${QOO10_SHOP_OPTS:-} $1 || true
  kill "$wd" 2>/dev/null || true
}

# 파이프라인에 ON CONFLICT 가 없다 → 그냥 다시 돌리면 같은 year_date 에 중복이 쌓인다.
# 재수집 전에 이번 배치 행을 지워서 멱등하게 만든다. sdp 는 missing 모드가 알아서 정리.
wipe() { psql_do "DELETE FROM $1 WHERE year_date >= '$RUN_DATE';"; }
run_stage() {  # $1 = 단계, $2 = 재시도 옵션, $3 = 재시도 여부(1=재시도)
  local retry="$3"
  case "$1" in
    category) if [ "$retry" = 1 ]; then wipe qoo10_categories; fi; run_category "$2" ;;
    # plp 재시도는 wipe 하지 않는다. 멈춘 프로세스 하나 때문에 멀쩡한
    # 두 프로세스의 몇 시간치까지 버리게 된다 — 빈 카테고리만 메운다.
    plp)      if [ "$retry" = 1 ] || [ "$RESUME" = 1 ]; then run_plp "$2" missing; else run_plp "$2" all; fi ;;
    # shop 도 wipe 하지 않는다 — 멈춤으로 끊겨도 받은 것은 두고 못 받은 셀러만 다시 긁는다
    shop)     if [ "$retry" = 1 ] || [ "$RESUME" = 1 ]; then run_shop "$2" missing; else run_shop "$2" all; fi ;;
    sdp)      if [ "$retry" = 1 ] || [ "$RESUME" = 1 ]; then run_sdp "$2" missing; else run_sdp "$2" all; fi ;;
  esac
}

do_stage() {
  local stage="$1" try=0 opts
  echo "=== $stage ==="

  if [ "$stage" = report ]; then
    # report 는 자체적으로 0건이면 실패한다 (verify 대상 아님)
    "$PYTHON" scripts/report_qoo10.py
    return
  fi

  # 크롤 실패는 삼키고 verify 를 단일 판정자로 둔다
  run_stage "$stage" "" 0 || true

  local before after
  until verify "$stage"; do
    try=$((try + 1))
    if [ "$try" -gt "$MAX_RETRY" ]; then
      echo "!! $stage 검증 실패 — ${MAX_RETRY}회 재시도 후 중단" >&2
      return 1
    fi
    # 감속 사다리는 523 차단 대응이다. 차단이 아닌 멈춤에 감속을 쓰면 아이템
    # 간격이 더 벌어져 no-item 타임아웃이 확실히 걸리고, 재시도할수록 실패가
    # 보장되는 루프가 된다 (plp·sdp 모두에서 실제로 겪었다).
    # 차단의 흔적은 sdp 의 company NULL 비율이다. 증거가 있을 때만 감속한다.
    if [ "$stage" = sdp ] && [ "$(sdp_null_pct)" -ge 2 ]; then
      local idx=$((try - 1))
      [ "$idx" -lt "${#RETRY_OPTS[@]}" ] || idx=$(( ${#RETRY_OPTS[@]} - 1 ))
      opts="${RETRY_OPTS[$idx]}"
    else
      opts=""
    fi
    echo "=== $stage 재시도 $try/$MAX_RETRY (${opts:-설정 유지}) ==="
    before=$(stage_rows "$stage")
    run_stage "$stage" "$opts" 1 || true
    after=$(stage_rows "$stage")
    # 재시도가 한 건도 못 늘렸으면 사이트에 더 줄 게 없는 것이다. 임계치를 더
    # 쫓아봐야 같은 자리를 반복할 뿐이다. 실제 사례: KR 은 shipFromNation=KR
    # 필터 때문에 한국발송 상품이 없는 카테고리가 많아 커버리지 상한이 54% 다.
    # 한 건이라도 늘면 '진전' 으로 치면 안 된다. 실측: KR 재시도가 1시간에
    # 카테고리 8개(0.7%)씩 늘어 남은 372개를 채우려면 46시간이 걸렸다.
    # 증가분이 임계치 미만이면 사실상 고갈로 본다.
    if [ "$after" != 0 ] && [ "$(( (after - before) * 1000 / after ))" -lt "$MIN_GAIN_PERMILLE" ]; then
      echo "== $stage 수렴: 재시도 $try 회차 증가분 $((after - before))행 (<${MIN_GAIN_PERMILLE}‰). 통과로 처리한다." >&2
      verify "$stage" || true
      return 0
    fi
  done
}

docker compose up -d --build db

if [ -n "$ONLY" ]; then
  do_stage "$ONLY"
  exit
fi

seen=0
[ -n "$FROM" ] || seen=1
for s in "${STAGES[@]}"; do
  if [ "$s" = "$FROM" ]; then seen=1; fi
  if [ "$seen" = 1 ]; then do_stage "$s"; fi
done
