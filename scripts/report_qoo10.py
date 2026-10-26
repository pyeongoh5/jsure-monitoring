"""Qoo10 통합 조회 결과를 CSV 로 뽑아 메일로 보낸다.

    python scripts/report_qoo10.py            # CSV 생성 + 메일 발송
    python scripts/report_qoo10.py --dry-run  # CSV 만 생성 (발송 안 함)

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
QUERY = """
WITH sdp AS (
    SELECT s.*,
           split_part(regexp_replace(s.url, '/$', ''), '/',
                      regexp_count(regexp_replace(s.url, '/$', ''), '/') + 1) AS seller,
           'https://www.qoo10.jp/shop/'
               || split_part(regexp_replace(s.url, '/$', ''), '/',
                             regexp_count(regexp_replace(s.url, '/$', ''), '/') + 1)
               || '/' AS shop_url
      FROM qoo10_sdp s
     WHERE s.year_date = (SELECT MAX(year_date) FROM qoo10_sdp)
),
shop AS (
    SELECT DISTINCT ON (seller) seller, follower_cnt
      FROM qoo10_shop
     WHERE year_date = (SELECT MAX(year_date) FROM qoo10_shop)
     ORDER BY seller, follower_cnt DESC NULLS LAST
)
SELECT sdp.*, shop.follower_cnt
  FROM sdp
  LEFT JOIN shop ON shop.seller = sdp.seller
 ORDER BY shop.follower_cnt DESC NULLS LAST;
"""

DEFAULT_DSN = "postgresql://scrapyuser:scrapypass@localhost:5432/scrapydb"


def write_csv(path):
    """쿼리를 돌려 path 에 CSV 를 쓰고 행 수를 반환. Excel 대비 utf-8-sig."""
    conn = psycopg2.connect(os.environ.get("DATABASE_URL", DEFAULT_DSN))
    try:
        cur = conn.cursor()
        cur.execute(QUERY)
        rows = cur.fetchall()
        header = [c.name for c in cur.description]
    finally:
        conn.close()

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def send_mail(path, row_count, today):
    user = os.environ["GMAIL_USER"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    to = [addr.strip() for addr in os.environ["MAIL_TO"].split(",") if addr.strip()]

    msg = EmailMessage()
    msg["Subject"] = f"[Qoo10] 수집 결과 {today}"
    msg["From"] = user
    msg["To"] = ", ".join(to)
    msg.set_content(f"수집일자: {today}\n행 수: {row_count}\n\n첨부 CSV 확인 바랍니다.")

    with open(path, "rb") as f:
        msg.add_attachment(f.read(), maintype="text", subtype="csv",
                           filename=os.path.basename(path))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)


def main():
    today = date.today().isoformat()
    path = f"qoo10_report_{today}.csv"

    row_count = write_csv(path)
    print(f"wrote {path} ({row_count} rows)")

    # 0건은 dry-run 에서도 실패로 본다 — report 단계의 검증 역할을 겸한다
    if row_count == 0:
        sys.exit("행이 0건입니다. 수집이 정상인지 확인하세요.")

    if "--dry-run" in sys.argv:
        print("dry-run: 메일 발송 생략")
        return

    send_mail(path, row_count, today)
    print(f"sent to {os.environ['MAIL_TO']}")


if __name__ == "__main__":
    main()
