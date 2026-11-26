"""Qoo10 통합 조회 결과를 대분류별 CSV 로 뽑아 메일로 보낸다.

    python scripts/report_qoo10.py            # CSV 생성 + 메일 발송
    python scripts/report_qoo10.py --dry-run  # CSV 만 생성 (발송 안 함)

대분류 귀속은 셀러 -> plp.category3_code -> qoo10_categories.main_category 로
따라간다. sdp/shop 은 셀러 단위라 대분류 정보가 없기 때문이다. 한 셀러가 여러
대분류에 상품을 올렸으면 해당 대분류 CSV 에 모두 등장한다.

환경변수:
    DATABASE_URL         (default: postgresql://scrapyuser:scrapypass@localhost:5432/scrapydb)
    GMAIL_USER           보내는 Gmail 주소
    GMAIL_APP_PASSWORD   Gmail 앱 비밀번호 (일반 비번 아님)
    MAIL_TO              받는사람. 콤마로 여러 명
"""
import csv
import os
import smtplib
import sys
from datetime import date
from email.message import EmailMessage

import psycopg2

# README '통합 조회 쿼리 / Qoo10' 와 동일
# README '통합 조회 쿼리 / Qoo10' 와 동일 + 대분류 귀속
QUERY = """
WITH latest_sdp AS (SELECT MAX(year_date) yd FROM qoo10_sdp),
latest_plp AS (SELECT MAX(year_date) yd FROM qoo10_plp),
latest_cat AS (SELECT MAX(year_date) yd FROM qoo10_categories),
sdp AS (
    SELECT s.*,
           split_part(regexp_replace(s.url, '/$', ''), '/',
                      regexp_count(regexp_replace(s.url, '/$', ''), '/') + 1) AS seller,
           'https://www.qoo10.jp/shop/'
               || split_part(regexp_replace(s.url, '/$', ''), '/',
                             regexp_count(regexp_replace(s.url, '/$', ''), '/') + 1)
               || '/' AS shop_url
      FROM qoo10_sdp s
     WHERE s.year_date = (SELECT yd FROM latest_sdp)
),
shop AS (
    SELECT DISTINCT ON (seller) seller, follower_cnt
      FROM qoo10_shop
     WHERE year_date = (SELECT MAX(year_date) FROM qoo10_shop)
     ORDER BY seller, follower_cnt DESC NULLS LAST
),
seller_main AS (
    -- 콤마 조인과 JOIN 을 섞으면 JOIN 이 바로 앞 테이블에만 붙어 p 를 못 본다
    SELECT DISTINCT p.seller, c.main_category
      FROM qoo10_plp p
      JOIN qoo10_categories c ON c.category3_code = p.category3_code
     WHERE p.year_date = (SELECT yd FROM latest_plp)
       AND c.year_date = (SELECT yd FROM latest_cat)
       AND c.main_category IS NOT NULL
)
SELECT sdp.*, shop.follower_cnt
  FROM sdp
  JOIN seller_main m ON m.seller = sdp.seller AND m.main_category = %(main)s
  LEFT JOIN shop ON shop.seller = sdp.seller
 ORDER BY shop.follower_cnt DESC NULLS LAST;
"""

# 파일명에 쓸 라틴 슬러그. 일본어 파일명은 메일/OS 간 깨지기 쉽다.
MAIN_CATEGORIES = {
    "ビューティー・コスメ": "beauty",
    "レディースファッション": "ladies-fashion",
    "サプリ・ダイエット": "supplement-diet",
    "日用品・生活": "daily-goods",
    "食品・ドラッグストア": "food-drugstore",
}

DEFAULT_DSN = "postgresql://scrapyuser:scrapypass@localhost:5432/scrapydb"


def write_csv(path, main_category=None):
    """쿼리를 돌려 path 에 CSV 를 쓰고 행 수를 반환. Excel 대비 utf-8-sig."""
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_DSN))
    try:
        cur = conn.cursor()
        cur.execute(QUERY, {"main": main_category})
        rows = cur.fetchall()
        header = [c.name for c in cur.description]
    finally:
        conn.close()

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def send_mail(paths, row_count, today):
    user = os.environ["GMAIL_USER"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    to = [addr.strip() for addr in os.environ["MAIL_TO"].split(",") if addr.strip()]

    msg = EmailMessage()
    msg["Subject"] = f"[Qoo10] 수집 결과 {today}"
    msg["From"] = user
    msg["To"] = ", ".join(to)
    lines = "\n".join(f"  {os.path.basename(p)}: {n}행" for p, n in paths)
    msg.set_content(f"수집일자: {today}\n총 행 수: {row_count}\n\n대분류별:\n{lines}\n\n첨부 CSV 확인 바랍니다.")

    for path, _ in paths:
        with open(path, "rb") as f:
            msg.add_attachment(f.read(), maintype="text", subtype="csv",
                               filename=os.path.basename(path))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)


def main():
    today = date.today().isoformat()

    paths, empty = [], []
    for name, slug in MAIN_CATEGORIES.items():
        path = f"qoo10_report_{today}_{slug}.csv"
        n = write_csv(path, name)
        print(f"wrote {path} ({n} rows) <- {name}")
        paths.append((path, n))
        if n == 0:
            empty.append(name)

    row_count = sum(n for _, n in paths)

    # 0건은 dry-run 에서도 실패로 본다 — report 단계의 검증 역할을 겸한다.
    # 대분류 하나라도 비면 그 대분류 수집이 통째로 빠진 것이다.
    if empty:
        sys.exit(f"행이 0건인 대분류가 있습니다: {empty}. 수집이 정상인지 확인하세요.")

    if "--dry-run" in sys.argv:
        print("dry-run: 메일 발송 생략")
        return

    send_mail(paths, row_count, today)
    print(f"sent to {os.environ['MAIL_TO']}")


if __name__ == "__main__":
    main()
