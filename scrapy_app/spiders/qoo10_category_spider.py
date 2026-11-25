from datetime import datetime

from scrapy import Spider, Request
from scrapy.exceptions import CloseSpider

from scrapy_app.items.qoo10_category_item import Qoo10CategoryItem

# 홈 상단 GNB 의 대분류(li.cate_list_item). 이 아래로 category1/2/3 이 달린다.
MAIN_CATEGORIES = (
    'ビューティー・コスメ',
    'レディースファッション',
    'サプリ・ダイエット',
    '日用品・生活',
    '食品・ドラッグストア',
)

MAIN_SECTION_XPATH = '//li[@class="cate_list_item"][a[contains(text(), $name)]]'


def find_main_sections(response, names=MAIN_CATEGORIES):
    """대분류 이름 -> 섹션. 하나라도 못 찾으면 CloseSpider.

    사이트가 대분류 이름을 바꾸면 xpath 가 조용히 0건을 돌려주고, 그 대분류만
    통째로 빠진 채 '행 > 0' 검증은 통과해버린다. 찾은 시점에 끊는다.
    """
    found, missing = {}, []
    for name in names:
        section = response.xpath(MAIN_SECTION_XPATH, name=name)
        if section:
            found[name] = section
        else:
            missing.append(name)
    if missing:
        raise CloseSpider(f"대분류를 홈에서 찾지 못했습니다: {missing}")
    return found

class Q10PLPSpider(Spider):
    name = "qoo10_category_spider"

    url = "https://www.qoo10.jp/"
    year_date = datetime.now().strftime("%Y-%m-%d")

    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.qoo10_category_pipeline.Qoo10CategoryPipeline": 300,
        },
        # 홈/카테고리 페이지도 200 으로 위장한 523 차단을 받는다.
        # sdp 에만 달려 있어서 category 는 차단을 그대로 먹고 0건이 됐다.
        "DOWNLOADER_MIDDLEWARES": {
            "scrapy_app.middlewares.qoo10_block_middleware.Qoo10BlockMiddleware": 550,
        },
        "RETRY_ENABLED": True,
        "RETRY_TIMES": 5,
        "RETRY_HTTP_CODES": [403, 408, 429, 500, 502, 503, 504, 523, 524],
        "DOWNLOAD_DELAY": 0.25,
        "RANDOMIZE_DOWNLOAD_DELAY": True,
    }

    async def start(self):
        """Async start for Scrapy 2.13+ (async generator)."""
        yield Request(self.url, callback=self.parse, dont_filter=True)

    def parse(self, response):
        for main_name, section in find_main_sections(response).items():
            self.logger.info(f"대분류: {main_name}")

            # 서브뎁스 2만 추출: 부모가 cate_depth_item인 a 태그
            for first in section.xpath('.//li[@class="cate_depth_item"]'):
                category1_name = first.xpath('./a/text()').get()
                category1_href = first.xpath('./a/@href').get()
                category1_code = category1_href.split("/")[-1]

                for sub in first.xpath('./ul/li[@class="cate_depth_item"]/a'):
                    category2_name = sub.xpath('text()').get()
                    href = sub.xpath('@href').get()
                    category2_code = href.split("/")[-1]

                    meta = {
                        "main_category": main_name,
                        "category1_code": category1_code,
                        "category1_name": category1_name,
                        "category2_code": category2_code,
                        "category2_name": category2_name,
                    }

                    yield Request(href, meta=meta, callback=self.parse_leaf_category)

    def parse_leaf_category(self, response):
        meta = response.meta
        print('parse_leaf_category')

        for leaf in response.xpath('.//ul[@id="category_result_list"]/li/dl/dt/a'):
            catgory3_name = leaf.xpath('text()').get()
            url = leaf.xpath('@href').get().split("?")[0]
            category3_code = url.split("/")[-1]
            print("leaf:", catgory3_name, url)

            item = Qoo10CategoryItem(year_date=self.year_date)
            item.of(
                main_category=meta.get("main_category"),
                category1_code=meta.get("category1_code"),
                category1_name=meta.get("category1_name"),
                category2_code=meta.get("category2_code"),
                category2_name=meta.get("category2_name"),
                category3_code=category3_code,
                category3_name=catgory3_name,
                url=url,
            )
            yield item

