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
        # 컨텍스트/페이지 상한이 없으면 브라우저가 일정 수 뒤로 새 페이지를 못 만들고
        # (plp 에서 Target.createTarget: Not supported 로 관측) 이후 전부 타임아웃된다.
        # 실측: 상한 없이 성공 21건 뒤 전멸. plp 는 같은 상한으로 수천 페이지를 버텼다.
        "PLAYWRIGHT_MAX_CONTEXTS": 4,
        "PLAYWRIGHT_MAX_PAGES_PER_CONTEXT": 4,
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

    # mode=missing: 이번 배치에서 아직 follower_cnt 를 못 받은 셀러만.
    # 멈춤으로 중간에 끊겨도 전체를 다시 긁지 않기 위함 (sdp 와 같은 구조).
    SELLER_MISSING_QUERY = """
        WITH target AS (
            SELECT DISTINCT seller FROM qoo10_plp
             WHERE year_date = (SELECT MAX(year_date) FROM qoo10_plp)
        ),
        got AS (
            SELECT DISTINCT seller FROM qoo10_shop
             WHERE year_date = (SELECT MAX(year_date) FROM qoo10_shop)
               AND follower_cnt IS NOT NULL
        )
        SELECT t.seller FROM target t
          LEFT JOIN got g ON g.seller = t.seller
         WHERE g.seller IS NULL;
    """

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

    def make_shop_url(self, seller: str) -> str:
        return f"{self.base_url}{seller}/"

    def get_sellers_from_db(self):
        conn = PostgreSQLConnection().connect()
        cur = conn.cursor()
        sql = self.SELLER_MISSING_QUERY if self.mode == 'missing' else self.SELLER_QUERY
        cur.execute(sql)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return [r[0] for r in rows]

    def start_requests(self):
        sellers = self.get_sellers_from_db()
        self.logger.info(f"sellers: {len(sellers)} (mode={self.mode})")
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
        """실패는 행을 남기지 않는다.

        전에는 follower_cnt=NULL 행을 저장했는데, 그러면 (1) 실패가 '수집됨' 으로
        보이고 (2) 아이템이 계속 나오는 셈이라 CLOSESPIDER_TIMEOUT_NO_ITEM 과
        워치독이 영영 발화하지 않아 멈춤을 자동 복구할 수 없었다.
        행을 안 남기면 mode=missing 이 다음 회차에 다시 집어간다.
        """
        seller = failure.request.meta.get("seller")
        self.crawler.stats.inc_value("qoo10_shop/request_failed")
        self.logger.warning(f"shop top error seller={seller}: {failure.value!r}")

    def make_item(
        self,
        seller: str,
        shop_url: str,
        follower_cnt: int | None,
    ) -> Qoo10ShopItem:
        item = Qoo10ShopItem(year_date=self.year_date)
        item.of(seller=seller, shop_url=shop_url, follower_cnt=follower_cnt)
        return item
