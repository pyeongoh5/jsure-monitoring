from datetime import datetime

from scrapy import Spider, Request

from scrapy_app.items.qoo10_category_item import Qoo10CategoryItem

COSMETIC_CATEGORY = 'ビューティー・コスメ'

class Q10PLPSpider(Spider):
    name = "qoo10_category_spider"

    url = "https://www.qoo10.jp/"
    year_date = datetime.now().strftime("%Y-%m-%d")

    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.qoo10_category_pipeline.Qoo10CategoryPipeline": 300,
        }
    }

    async def start(self):
        """Async start for Scrapy 2.13+ (async generator)."""
        yield Request(self.url, callback=self.parse, dont_filter=True)

    def parse(self, response):
        # ビューティー・コスメ 항목 li 선택
        beauty_section = response.xpath( '//li[@class="cate_list_item"][a[contains(text(), "ビューティー・コスメ")]]' )

        # 하위 카테고리 추출
        index = 0

        # 서브뎁스 2만 추출: 부모가 cate_depth_item인 a 태그
        for first in beauty_section.xpath('.//li[@class="cate_depth_item"]'):
            category1_name = first.xpath('./a/text()').get()
            category1_href = first.xpath('./a/@href').get()
            category1_code = category1_href.split("/")[-1]

            for sub in first.xpath('./ul/li[@class="cate_depth_item"]/a'):
                category2_name = sub.xpath('text()').get()
                href = sub.xpath('@href').get()
                category2_code = href.split("/")[-1]

                meta = {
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
                category1_code=meta.get("category1_code"),
                category1_name=meta.get("category1_name"),
                category2_code=meta.get("category2_code"),
                category2_name=meta.get("category2_name"),
                category3_code=category3_code,
                category3_name=catgory3_name,
                url=url,
            )
            yield item

