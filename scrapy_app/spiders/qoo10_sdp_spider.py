from scrapy import Spider, Request
import os
from datetime import datetime
from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_sdp_item import Qoo10SDPItem

process_id = int(os.environ.get("SCRAPY_PROCESS_ID", 0))

COMPANY_NAME = '販売者/会社名'
ADDRESS = '住所'
MAIL = 'メール'
CONTACT = '連絡先'
target_keys = [COMPANY_NAME, ADDRESS, MAIL, CONTACT]

official_text = '公式'

# url -> seller ('https://www.qoo10.jp/shop-info/abc' -> 'abc')
SELLER_FROM_URL = "regexp_replace(rtrim(url, '/'), '^.*/', '')"

# 전체 수집: 최신 PLP 의 distinct seller
SDP_QUERY = """
    SELECT DISTINCT seller, region
      FROM qoo10_plp
     WHERE year_date = (SELECT MAX(year_date) FROM qoo10_plp);
"""

# 재수집(mode=missing): 최신 SDP 배치에서 523 차단으로 company 가 비어버린 셀러
# + PLP 에는 있는데 SDP 행 자체가 없는 셀러
SDP_MISSING_QUERY = f"""
    WITH target_date AS (SELECT MAX(year_date) AS yd FROM qoo10_sdp),
    blocked AS (
        SELECT DISTINCT {SELLER_FROM_URL} AS seller, region
          FROM qoo10_sdp, target_date
         WHERE year_date = target_date.yd AND company IS NULL
    ),
    plp AS (
        SELECT DISTINCT seller, region
          FROM qoo10_plp
         WHERE year_date = (SELECT MAX(year_date) FROM qoo10_plp)
    ),
    got AS (
        SELECT DISTINCT {SELLER_FROM_URL} AS seller
          FROM qoo10_sdp, target_date
         WHERE year_date = target_date.yd
    ),
    missing AS (
        SELECT p.seller, p.region
          FROM plp p
          LEFT JOIN got ON got.seller = p.seller
         WHERE got.seller IS NULL
    )
    SELECT seller, region FROM blocked
    UNION
    SELECT seller, region FROM missing;
"""

# 재수집 후 같은 배치를 url 당 한 행으로 정리한다.
# company 가 있는 행을 우선하고, 그 안에서는 최신(id 큰) 행을 남긴다.
#
# NULL 행만 지우는 것으로는 부족하다: 재수집이 중간에 죽으면 정상 행이 남은 채
# 다음 실행이 같은 셀러를 다시 수집해 정상 행이 2개가 된다 (실제로 발생했음).
CLEANUP_QUERY = """
    DELETE FROM qoo10_sdp d
     WHERE d.year_date = %(yd)s
       AND d.id NOT IN (
           SELECT DISTINCT ON (url) id
             FROM qoo10_sdp
            WHERE year_date = %(yd)s
            ORDER BY url, (company IS NOT NULL) DESC, id DESC
       );
"""


class Q10PLPSpider(Spider):
    name = "qoo10_sdp_spider"

    base_url = 'https://www.qoo10.jp/shop-info/'
    year_date = datetime.now().strftime("%Y-%m-%d")
    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.qoo10_sdp_pipeline.Qoo10SDPPipeline": 300,
        },
        # 200 으로 위장한 523 차단 페이지를 재시도로 전환
        "DOWNLOADER_MIDDLEWARES": {
            "scrapy_app.middlewares.qoo10_block_middleware.Qoo10BlockMiddleware": 550,
        },

        # ── 차단 회피 ──────────────────────────────────────────
        # 셀러당 2요청(shop-info + shop top) × 약 7,700 셀러 = 15,000 요청.
        # 이전 DOWNLOAD_DELAY=0 / PER_DOMAIN=8 조합에서 60~80% 가 523 으로 막혔다.
        # 실측 응답지연 0.25s. 이전 설정(동시 8 / 지연 0)의 1/4 수준 압력.
        # ponytail: 아래 4개가 튜닝 노브다. block_page_detected 가 올라가면
        #           TARGET_CONCURRENCY 를 내리고 DELAY 를 올릴 것.
        #           TARGET_CONCURRENCY 가 PER_DOMAIN 보다 우선한다 —
        #           1.0 으로 두면 PER_DOMAIN 을 아무리 올려도 실효 동시성이 1이 된다.
        "DOWNLOAD_DELAY": 0.25,
        "RANDOMIZE_DOWNLOAD_DELAY": True,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        "AUTOTHROTTLE_TARGET_CONCURRENCY": 4.0,

        "CONCURRENT_REQUESTS": 8,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": 0.25,
        "AUTOTHROTTLE_MAX_DELAY": 30.0,

        "RETRY_ENABLED": True,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [403, 408, 429, 500, 502, 503, 504, 523, 524],
    }

    def __init__(self, mode="all", year_date=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if mode not in ("all", "missing"):
            raise ValueError(f"mode 는 'all' 또는 'missing' 이어야 합니다: {mode!r}")
        # year_date 는 클래스 속성이라 임포트 시점(컨테이너 UTC)으로 굳는다.
        # 긴 수집이 UTC 자정을 넘기면 같은 배치가 두 날짜로 쪼개지고,
        # missing 쿼리가 배치 날짜만 보므로 방금 수집한 것을 계속 미수집으로
        # 재크롤한다 (실측: KR 156,760행 중 고유 조합 38,392 = 4배 중복).
        if year_date:
            self.year_date = year_date
        self.mode = mode

    def make_q10_url(self, seller):
        return self.base_url + seller

    def _query_one(self, sql):
        conn = PostgreSQLConnection().connect()
        try:
            cur = conn.cursor()
            cur.execute(sql)
            return cur.fetchall()
        finally:
            conn.close()

    def get_categories_from_db(self):
        if self.mode == "missing":
            # 재수집 행이 별도 배치로 갈라지지 않도록 대상 배치의 날짜를 그대로 쓴다
            (target_year_date,), = self._query_one(
                "SELECT MAX(year_date) FROM qoo10_sdp;"
            )
            self.year_date = target_year_date.isoformat()
            self.logger.info(f"재수집 대상 배치 year_date={self.year_date}")
            return self._query_one(SDP_MISSING_QUERY)
        return self._query_one(SDP_QUERY)

    def start_requests(self):
        rows = self.get_categories_from_db()
        self.logger.info(f"sellers: {len(rows)} (mode={self.mode})")
        for seller, region in rows:
            url = self.make_q10_url(seller)
            yield Request(url, callback=self.parse, meta={"seller": seller, "region": region})

    def closed(self, reason):
        if self.mode != "missing":
            return
        conn = PostgreSQLConnection().connect()
        try:
            cur = conn.cursor()
            cur.execute(CLEANUP_QUERY, {"yd": self.year_date})
            conn.commit()
            self.logger.info(f"중복/빈 행 {cur.rowcount}건 정리")
        finally:
            conn.close()

    def parse(self, response):
        region = response.meta["region"]
        seller = response.meta["seller"]

        if not response.css(".seller .slr_info"):
            # 차단 페이지가 재시도를 뚫고 여기까지 왔거나 셀러가 사라진 경우.
            # 빈 행을 저장하면 '수집됨' 으로 보이므로 버린다.
            self.crawler.stats.inc_value("qoo10_sdp/no_slr_info")
            self.logger.warning(f"slr_info 없음, 스킵 seller={seller}")
            return

        result = {key: None for key in target_keys}
        dts = response.css(".seller .slr_info dl dt::text").getall()
        dds = response.css(".seller .slr_info dl dd::text").getall()

        for key, value in zip(dts, dds):
            key = key.strip()
            value = value.strip()
            if key in result:
                result[key] = value

        # 공식점포 여부는 shop top 페이지를 별도로 가져와서 판정
        shop_url = f"https://www.qoo10.jp/shop/{seller}/"
        yield Request(
            shop_url,
            callback=self.parse_official_and_emit,
            errback=self.errback_official,
            dont_filter=True,
            meta={
                "seller": seller,
                "region": region,
                "info_url": response.url,
                "result": result,
            },
        )

    def parse_official_and_emit(self, response):
        meta = response.meta
        yield self.make_q10_item(
            url=meta["info_url"],
            seller_info=meta["result"],
            region=meta["region"],
            is_official=self.parse_official(response),
        )

    def errback_official(self, failure):
        # shop top 요청 실패 시에도 SDP 정보는 저장 (is_official 만 None)
        meta = failure.request.meta
        self.logger.warning(
            f"shop top 요청 실패 seller={meta.get('seller')}: {failure.value!r}"
        )
        yield self.make_q10_item(
            url=meta["info_url"],
            seller_info=meta["result"],
            region=meta["region"],
            is_official=None,
        )

    def parse_official(self, response) -> bool:
        """shop top 페이지가 공식점포인지 판정."""
        if response.css(".official"):
            return True
        item = response.css(".item").get()
        return bool(item) and official_text in item

    def make_q10_item(
        self,
        url: str,
        seller_info: dict[str, str | None],
        region: str,
        is_official: bool | None = None,
    ):
        item = Qoo10SDPItem(year_date=self.year_date)

        item.of(
            company=seller_info.get(COMPANY_NAME),
            address=seller_info.get(ADDRESS),
            mail=seller_info.get(MAIL),
            contact=seller_info.get(CONTACT),
            url=url,
            region=region,
            is_official=is_official,
        )
        return item
