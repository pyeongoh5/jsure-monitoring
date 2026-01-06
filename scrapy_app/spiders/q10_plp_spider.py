from scrapy import Spider, Request
import os
import datetime
from urllib.parse import urlparse

from scrapy_playwright.page import PageMethod
from scrapy_app.items.q10_plp_item import Q10PLPItem
import base64
import collections

# Try to import both PageMethod and PageCoroutine (different versions use different names)
# try:
#     from scrapy_playwright.page import PageMethod
# except Exception:
#     PageMethod = None
#
# try:
#     from scrapy_playwright.page import PageCoroutine
# except Exception:
#     PageCoroutine = None

# Provide simple fallback classes so the module imports even if scrapy-playwright isn't installed
# if PageMethod is None:
#     class PageMethod:
#         def __init__(self, method, *args, **kwargs):
#             self.method = method
#             self.args = args
#             self.kwargs = kwargs
#
# if PageCoroutine is None:
#     class PageCoroutine:
#         def __init__(self, method, *args, **kwargs):
#             self.method = method
#             self.args = args
#             self.kwargs = kwargs


class Q10PLPSpider(Spider):
    name = "q10_plp_spider"

    categories = ["120000017", "220000183"]
    base_url = "https://www.qoo10.jp/cat"
    query_string = "?keywordArrLength=1&brand_keyword=&keyword_hist=&keyword=&within_keyword_auto_change=&sortType=SORT_RANK_POINT&dispType=LIST&flt_pri_idx=&filterDelivery=NNNNNANNNN&search_global_yn=&basis=&shipFromNation=KR&shipto=&SearchNationCode=&is_research_yn=Y&hid_keyword=&video_goods_yn=&coupon_filter_no=&gd_type=&drugs_type=&promotion_yn=&priceMin=&priceMax=&category_specific_kw_nos=&curPage=1&pageSize=40&partial=on&brandno=#anchor_detail_top"
    year_date = datetime.datetime.now().strftime("%Y-%m-%d")

    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.q10_plp_pipeline.Q10PLPPipeline": 300,
        }
    }

    def make_q10_url(self, categories):
        url = ''
        url += self.base_url
        for cat in categories:
            url += "/" + cat
        url += self.query_string

        return url


    def _build_requests(self, categories):
        """Common generator that yields Requests (used by both start() and start_requests())."""
        # A evaluate snippet that scrolls to bottom and returns diagnostic info
        # and whether to stop. It will be called repeatedly by Playwright.
        detect_mode = os.environ.get('SCRAPY_PLAYWRIGHT_DETECT_MODE', 'visible')

        # snippet returns {stop: bool, exists: bool, visible: bool, style: str|null, count: number}
        snippet = (
            """
            (function(){
                try{window.scrollTo(0,document.body.scrollHeight);}catch(e){}
                return new Promise(function(resolve){
                  setTimeout(function(){
                    var el=document.querySelector('#append_end_span');
                    var exists=!!el;
                    var visible=false;
                    var style=null;
                    if(el){
                      try{
                        style=el.getAttribute('style')||'';
                        var s=window.getComputedStyle(el);
                        visible=s&&s.display!=='none'&&s.visibility!=='hidden'&&el.offsetHeight>0&&el.offsetWidth>0;
                      }catch(e){visible=false;}
                    }
                    var count=document.querySelectorAll('a.lnk_sh').length;
                    var stop = false; if ('""" + detect_mode + """' === 'exists') { stop = exists; } else { stop = visible || exists; }
                    resolve({stop: stop, exists: exists, visible: visible, style: style, count: count});
                  },1200);
                });
            })()"""
        )

        debug = os.environ.get('SCRAPY_PLAYWRIGHT_DEBUG') == '1'
        iterations = int(os.environ.get('SCRAPY_PLAYWRIGHT_SCROLLS', '80'))
        self.start_urls = [self.make_q10_url(categories)]

        for url in self.start_urls:
            meta = {"playwright": True, "categories": categories}
            meta_methods = []

            # add repeated evaluate calls to simulate continuous scrolling and allow early stop
            # We'll add as many evaluate calls as iterations, followed by a final diagnostic evaluate
            for _ in range(iterations):
                # if PageMethod is not None:
                meta_methods.append(PageMethod('evaluate', snippet))
                # if PageCoroutine is not None:
                #     meta_coros.append(PageCoroutine('evaluate', snippet))

            # final diagnostic evaluate to get the last state
            diag = "() => ({exists: !!document.querySelector('#append_end_span'), count: document.querySelectorAll('a.lnk_sh').length, inner: document.querySelector('#append_end_span') ? document.querySelector('#append_end_span').innerText : null})"
            if PageMethod is not None:
                meta_methods.append(PageMethod('evaluate', diag))
            # if PageCoroutine is not None:
            #     meta_coros.append(PageCoroutine('evaluate', diag))

            # debug screenshot + diagnostics
            if debug and PageMethod is not None:
                meta_methods.append(PageMethod('screenshot', path='/app/playwright_debug.png', full_page=True))
                meta['playwright_include_page'] = True
            # else:
            #     meta['playwright_include_page'] = False

            if meta_methods:
                meta['playwright_page_methods'] = meta_methods
            # if meta_coros:
            #     meta['playwright_page_coroutines'] = meta_coros

            yield Request(url, meta=meta, callback=self.parse, dont_filter=True)

    async def start(self):
        """Async start for Scrapy 2.13+ (async generator)."""
        for req in self._build_requests(self.categories):
            yield req


    def parse(self, response):
        categories = response.meta.get('categories', [])
        hrefs = response.css('#search_result_item_list a.lnk_sh::attr(href)').getall()

        print("hrefs:", len(hrefs))
        #
        for href in hrefs:
            yield from self.make_q10_item(href = href, categories=categories, url=response.url)

    def make_q10_item(self, href, categories, url):
        item = Q10PLPItem(year_date=self.year_date)
        category1_code = categories[0] if len(categories) > 0 else None
        category2_code = categories[1] if len(categories) > 1 else None
        category3_code = categories[2] if len(categories) > 2 else None
        plp_url = url

        seller = self.get_seller_name(href)

        item.of(
            category1_code=category1_code,
            category2_code=category2_code,
            category3_code=category3_code,
            seller=seller,
            plp_url=plp_url,
        )

        print("make_q10_item:", item.to_dict())
        yield item

    def get_seller_name(self, href: str) -> str:
        parsed = urlparse(href)
        seller = parsed.path.split("/")[-1]
        return seller