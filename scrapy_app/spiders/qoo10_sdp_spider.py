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

class Q10PLPSpider(Spider):
    name = "qoo10_sdp_spider"

    region = 'KR'
    base_url = 'https://www.qoo10.jp/shop-info/'
    year_date = datetime.now().strftime("%Y-%m-%d")
    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.qoo10_sdp_pipeline.Qoo10SDPPipeline": 300,
        },
        "CONCURRENT_REQUESTS": 32,  # 기본 16 → 늘려보기
        "CONCURRENT_REQUESTS_PER_DOMAIN": 8,
        "DOWNLOAD_DELAY": 0,  # 지연 제거
        "PLAYWRIGHT_MAX_CONTEXTS": 8,
        "PLAYWRIGHT_MAX_PAGES_PER_CONTEXT": 4,
    }

    def __init__(self):
        super().__init__()

        self.SDP_QUERY = f"""
            SELECT distinct seller, region FROM qoo10_plp WHERE year_date = ( SELECT MAX(year_date) FROM qoo10_plp );
        """

        # self.SDP_MISSING_QUERY = f"""
        #     WITH target as (
        #         select distinct seller from qoo10_plp where gathered_at > '2026-04-01'
        #     ), collected as (
        #     SELECT
        #         url,
        #         split_part(url, '/', regexp_count(url, '/') + 1) AS seller
        #     FROM qoo10_sdp where gathered_at > '2026-04-01'
        #     )
        #     select distinct target.seller from target left join collected on target.seller = collected.seller
        #     where collected.seller is null
        # """

    def make_q10_url(self, seller):
        return self.base_url + seller

    def get_categories_from_db(self):
        conn = PostgreSQLConnection().connect()
        cur = conn.cursor()
        cur.execute(self.SDP_QUERY)
        # cur.execute(self.SDP_MISSING_QUERY)
        result = cur.fetchall()
        return result

    def start_requests(self):
        # for req in self._build_requests(self.categories):
        #     yield req
        rows = self.get_categories_from_db()
        print("sellers:", len(rows))
        for [seller, region] in rows:
            url = self.make_q10_url(seller)
            yield Request(url, callback=self.parse, meta={"seller": seller, "region": region})

    def parse(self, response):
        region = response.meta["region"]
        seller = response.meta["seller"]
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
        spider_logger = self.logger
        spider_logger.warning(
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

        print("item:", item.to_dict())
        return item
