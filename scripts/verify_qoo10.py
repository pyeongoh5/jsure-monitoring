"""Qoo10 단계별 수집 결과 검증. 통과 exit 0 / 실패 exit 1.

    python scripts/verify_qoo10.py sdp --since 2026-10-26

--since 는 이번 실행의 시작일 (UTC). spider 의 year_date 가 컨테이너 UTC 기준이라
호스트 로컬 날짜를 쓰면 KST 새벽에 하루 앞서서 0건으로 오판한다. 수집이 자정을 넘겨도 그 뒤 year_date 가
모두 포함되도록 >= 로 비교한다. 생략하면 오늘.

환경변수 (임계치):
    QOO10_PLP_MIN_CAT_PCT   plp 가 돌아야 할 category3 커버리지 %  (default 90)
    QOO10_PLP_STRICT_REGIONS 커버리지 기준을 적용할 region (default JP)
    QOO10_SDP_MAX_NULL_PCT  sdp 에서 허용할 company NULL 비율 %    (default 10)
    QOO10_SDP_MIN_COVER_PCT PLP 셀러 대비 sdp 커버리지 %           (default 95)
    QOO10_SHOP_MAX_NULL_PCT shop 에서 허용할 follower_cnt NULL %   (default 20)
    DATABASE_URL            (default: postgresql://scrapyuser:scrapypass@localhost:5432/scrapydb)
"""
import os
import sys
from datetime import datetime, timezone

import psycopg2

DEFAULT_DSN = "postgresql://scrapyuser:scrapypass@localhost:5432/scrapydb"
REGIONS = ("JP", "KR")


def check_category(cur, since):
    cur.execute("SELECT count(*) FROM qoo10_categories WHERE year_date >= %s", (since,))
    (n,) = cur.fetchone()
    return n > 0, f"rows={n}"


def check_plp(cur, since):
    """region 별 행 수 + category3 커버리지.

    playwright 타임아웃으로 카테고리가 통째로 빠져도 '행 > 0' 은 통과해버리므로
    커버리지를 본다. 단 커버리지 기준은 JP 에만 적용한다 —

    KR 은 shipFromNation=KR 필터 때문에 한국발송 상품이 아예 없는 카테고리가
    많고, 그런 카테고리는 크롤해도 0건이라 행이 생기지 않는다. 직접 확인한
    예: 카테고리 300002268 이 JP 88개 / KR 0개(목록 요소 자체가 없고 '검색
    결과 없음'). 달성 가능한 KR 커버리지는 대분류 구성에 따라 달라져 사전에
    알 수 없으므로 임계치를 들이대면 도달 불가능한 목표를 쫓게 된다.
    """
    min_pct = float(os.environ.get("QOO10_PLP_MIN_CAT_PCT", 90))
    strict = os.environ.get("QOO10_PLP_STRICT_REGIONS", "JP").split(",")

    cur.execute(
        "SELECT count(DISTINCT category3_code) FROM qoo10_categories WHERE year_date >= %s",
        (since,),
    )
    (total_cats,) = cur.fetchone()

    cur.execute(
        "SELECT region, count(*), count(DISTINCT category3_code)"
        "  FROM qoo10_plp WHERE year_date >= %s GROUP BY region",
        (since,),
    )
    by = {r: (rows, cats) for r, rows, cats in cur.fetchall()}

    ok, parts = True, [f"categories={total_cats}"]
    for region in REGIONS:
        rows, cats = by.get(region, (0, 0))
        pct = 100.0 * cats / total_cats if total_cats else 0.0
        if region in strict:
            if rows == 0 or pct < min_pct:
                ok = False
            note = f"≥{min_pct:.0f}%"
        else:
            if rows == 0:
                ok = False
            note = "행>0만"
        parts.append(f"{region}: rows={rows} cat={cats} ({pct:.1f}%, {note})")
    return ok, " / ".join(parts)


def check_sdp(cur, since):
    """셀러 커버리지 + company NULL 비율 + url 중복.

    NULL 비율만 보면 '적게 긁고 깨끗한' 결과가 통과해버린다. 실제로 수집이
    중간에 끊겨 7619 중 6812 만 들어왔는데 OK 가 났다. PLP 셀러 수 대비
    몇 %를 실제로 가져왔는지 같이 본다.
    """
    max_null_pct = float(os.environ.get("QOO10_SDP_MAX_NULL_PCT", 10))
    min_cover_pct = float(os.environ.get("QOO10_SDP_MIN_COVER_PCT", 95))

    cur.execute(
        "SELECT count(DISTINCT seller) FROM qoo10_plp WHERE year_date >= %s",
        (since,),
    )
    (expected,) = cur.fetchone()

    cur.execute(
        "SELECT count(*), count(*) FILTER (WHERE company IS NULL),"
        "       count(*) - count(DISTINCT url)"
        "  FROM qoo10_sdp WHERE year_date >= %s",
        (since,),
    )
    total, nulls, dups = cur.fetchone()
    null_pct = 100.0 * nulls / total if total else 100.0
    cover_pct = 100.0 * total / expected if expected else 0.0
    ok = (total > 0 and null_pct <= max_null_pct and dups == 0
          and cover_pct >= min_cover_pct)
    return ok, (f"rows={total}/{expected} ({cover_pct:.1f}% / 최소 {min_cover_pct}%) "
                f"null={nulls} ({null_pct:.1f}% / 허용 {max_null_pct}%) dup={dups}")


def check_shop(cur, since):
    """셀러 커버리지 + follower_cnt NULL 비율.

    errback 이 실패한 요청마다 follower_cnt=NULL 행을 남긴다. 행 수만 보면
    전부 실패해도 통과한다 — 실측으로 1,013행 중 992행이 NULL 인 상태가
    '수집됨' 으로 보였다.
    """
    max_null_pct = float(os.environ.get("QOO10_SHOP_MAX_NULL_PCT", 20))

    cur.execute(
        "SELECT count(DISTINCT seller) FROM qoo10_plp WHERE year_date >= %s",
        (since,),
    )
    (expected,) = cur.fetchone()

    # 커버리지는 행이 아니라 고유 셀러로 센다. 재수집이 같은 셀러에 두 행을
    # 남기면 행 기준으로는 101.9% 같은 값이 나와 중복을 못 걸러낸다.
    cur.execute(
        "SELECT count(DISTINCT seller), count(*),"
        "       count(*) FILTER (WHERE follower_cnt IS NULL)"
        "  FROM qoo10_shop WHERE year_date >= %s",
        (since,),
    )
    sellers, total, nulls = cur.fetchone()
    dups = total - sellers
    null_pct = 100.0 * nulls / total if total else 100.0
    cover_pct = 100.0 * sellers / expected if expected else 0.0
    ok = (sellers > 0 and null_pct <= max_null_pct
          and cover_pct >= 95.0 and dups == 0)
    return ok, (f"sellers={sellers}/{expected} ({cover_pct:.1f}%) dup={dups} "
                f"follower NULL={nulls} ({null_pct:.1f}% / 허용 {max_null_pct}%)")


CHECKS = {
    "category": check_category,
    "plp": check_plp,
    "sdp": check_sdp,
    "shop": check_shop,
}


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] not in CHECKS:
        sys.exit(f"사용법: verify_qoo10.py {{{'|'.join(CHECKS)}}} [--since YYYY-MM-DD]")
    stage = argv[0]
    since = (argv[argv.index("--since") + 1] if "--since" in argv
             else datetime.now(timezone.utc).date().isoformat())

    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_DSN))
    try:
        ok, detail = CHECKS[stage](conn.cursor(), since)
    finally:
        conn.close()

    print(f"[verify {stage}] {'OK' if ok else 'FAIL'} since={since} {detail}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
