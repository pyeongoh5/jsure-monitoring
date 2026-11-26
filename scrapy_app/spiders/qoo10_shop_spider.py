import re
from datetime import datetime

from scrapy import Spider, Request

from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_shop_item import Qoo10ShopItem


def parse_follower_count(raw: str | None) -> int | None:
    """`<em>` 텍스트(예: '40,276')를 int 로 변환. 실패 시 None."""
    if raw is None:
        return None
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    try:
        return int(digits)
    except ValueError:
        return None


class Qoo10ShopSpider(Spider):
    name = "qoo10_shop_spider"

    base_url = "https://www.qoo10.jp/shop/"
    year_date = datetime.now().strftime("%Y-%m-%d")

    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.qoo10_shop_pipeline.Qoo10ShopPipeline": 300,
        },
        "DOWNLOADER_MIDDLEWARES": {
            "scrapy_app.middlewares.qoo10_block_middleware.Qoo10BlockMiddleware": 550,
        },
        # 브라우저 경유라 동시 32는 페이지 32개를 동시에 띄우는 것이고, 네비게이션이
        # 기본 30초를 넘겨 전부 TimeoutError 가 됐다 (실측: 1,013행 중 992행이 NULL,
        # 성공 21건). sdp 와 같은 수준으로 낮추고 타임아웃도 넉넉히 준다.
        "CONCURRENT_REQUESTS": 8,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        "PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT": 60000,
        "DOWNLOAD_DELAY": 0.25,
        "RANDOMIZE_DOWNLOAD_DELAY": True,
        "RETRY_ENABLED": True,
        "RETRY_TIMES": 3,
        # 4xx/5xx 도 콜백으로 받아 follower_cnt=NULL 로 1행 저장
        "HTTPERROR_ALLOW_ALL": True,
    }

    SELLER_QUERY = """
        SELECT DISTINCT seller
          FROM qoo10_plp
         WHERE year_date = (SELECT MAX(year_date) FROM qoo10_plp);
    """

    def make_shop_url(self, seller: str) -> str:
        return f"{self.base_url}{seller}/"

    def get_sellers_from_db(self):
        conn = PostgreSQLConnection().connect()
        cur = conn.cursor()
        cur.execute(self.SELLER_QUERY)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return [r[0] for r in rows]

    def start_requests(self):
        sellers = self.get_sellers_from_db()
        self.logger.info(f"sellers: {len(sellers)}")
        for seller in sellers:
            url = self.make_shop_url(seller)
            yield Request(
                url,
                callback=self.parse,
                errback=self.errback_shop,
                dont_filter=True,
                meta={"seller": seller, "shop_url": url},
            )

    def parse(self, response):
        seller = response.meta["seller"]
        shop_url = response.meta["shop_url"]

        follower_cnt = None
        # 정상 응답일 때만 파싱 시도 (4xx/5xx 면 어차피 em 없음)
        if 200 <= response.status < 300:
            raw = response.css("span.flw_num em::text").get()
            follower_cnt = parse_follower_count(raw)
        else:
            self.logger.warning(
                f"shop top non-2xx seller={seller} status={response.status}"
            )

        yield self.make_item(seller=seller, shop_url=shop_url, follower_cnt=follower_cnt)

    def errback_shop(self, failure):
        meta = failure.request.meta
        seller = meta.get("seller")
        shop_url = meta.get("shop_url")
        self.logger.warning(f"shop top error seller={seller}: {failure.value!r}")
        yield self.make_item(seller=seller, shop_url=shop_url, follower_cnt=None)

    def make_item(
        self,
        seller: str,
        shop_url: str,
        follower_cnt: int | None,
    ) -> Qoo10ShopItem:
        item = Qoo10ShopItem(year_date=self.year_date)
        item.of(seller=seller, shop_url=shop_url, follower_cnt=follower_cnt)
        return item
