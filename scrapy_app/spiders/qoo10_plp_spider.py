from scrapy import Spider, Request
import os
from datetime import datetime
from urllib.parse import urlparse

from scrapy_playwright.page import PageMethod

from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_plp_item import Qoo10PLPItem


class Q10PLPSpider(Spider):
    name = "qoo10_plp_spider"
    year_date = datetime.now().strftime("%Y-%m-%d")
    custom_settings = {
        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.qoo10_plp_pipeline.Qoo10PLPPipeline": 300,
        },
        "PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT": 60000,
        "CONCURRENT_REQUESTS": 32,  # 기본 16 → 늘려보기
        "CONCURRENT_REQUESTS_PER_DOMAIN": 8,
        "DOWNLOAD_DELAY": 0,  # 지연 제거
        "PLAYWRIGHT_MAX_CONTEXTS": 8,
        "PLAYWRIGHT_MAX_PAGES_PER_CONTEXT": 4,
    }


    def __init__(self, process_id=0, region="JP", mode="all", year_date=None, *args, **kwargs):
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
        self.process_id = int(process_id)
        self.region = region
        self.query_string = f"?keywordArrLength=1&brand_keyword=&keyword_hist=&keyword=&within_keyword_auto_change=&sortType=SORT_RANK_POINT&dispType=LIST&flt_pri_idx=&filterDelivery=NNNNNANNNN&search_global_yn=&basis=&shipFromNation={region}&shipto=&SearchNationCode=&is_research_yn=Y&hid_keyword=&video_goods_yn=&coupon_filter_no=&gd_type=&drugs_type=&promotion_yn=&priceMin=&priceMax=&category_specific_kw_nos=&curPage=1&pageSize=40&partial=on&brandno=#anchor_detail_top"

        self.CATEGORY_QUERY = f"""
            SELECT distinct url FROM qoo10_categories WHERE year_date = ( SELECT year_date FROM qoo10_categories ORDER BY year_date DESC LIMIT 1 ) AND MOD(id, 3) = {process_id};
        """

        # mode=missing 용. 이번 배치에서 아직 안 긁힌 카테고리만 돌려준다.
        # 멈춘 프로세스를 죽여도 전체를 wipe 하지 않고 빈 구멍만 메우기 위함.
        # collected 에 year_date 필터가 빠져 있었다 — 과거 배치에서 수집된
        # 카테고리를 '이미 됨' 으로 쳐서 영영 건너뛰는 버그였다.
        # 샤딩 기준이 본 쿼리(MOD(id,3))와 다르지만 세 프로세스의 합집합이
        # 전체를 덮으므로 구멍 메우기에는 문제없다.
        self.CATEGORY_MISSING_QUERY = f"""
        WITH batch AS (
            SELECT year_date FROM qoo10_categories ORDER BY year_date DESC LIMIT 1
        ),
        target AS (
            SELECT DISTINCT category3_code, url
              FROM qoo10_categories, batch
             WHERE qoo10_categories.year_date = batch.year_date
               AND MOD(category3_code::bigint, 3) = {self.process_id}
        ),
        collected AS (
            SELECT DISTINCT category3_code
              FROM qoo10_plp, batch
             WHERE region = '{self.region}'
               AND qoo10_plp.year_date = batch.year_date
        )
        SELECT DISTINCT t.url
          FROM target t
          LEFT JOIN collected c ON t.category3_code = c.category3_code
         WHERE c.category3_code IS NULL;
        """

    def make_q10_url(self, base_url):
        url = ''
        url += base_url
        url += self.query_string

        return url

    def get_categories_from_db(self):
        conn = PostgreSQLConnection().connect()
        cur = conn.cursor()
        sql = self.CATEGORY_MISSING_QUERY if self.mode == "missing" else self.CATEGORY_QUERY
        cur.execute(sql)
        result = cur.fetchall()
        self.logger.info(f"카테고리 {len(result)}건 (mode={self.mode}, process_id={self.process_id})")
        return result

    def _build_requests(self, base_url):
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
        url = self.make_q10_url(base_url)

        meta = {
            "playwright": True,
            "url": url,
            "playwright_page_goto_kwargs": {
                "wait_until": "domcontentloaded"
            },
        }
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

        if meta_methods:
            meta['playwright_page_methods'] = meta_methods

        return Request(url, meta=meta, callback=self.parse, dont_filter=True)

    def start_requests(self):
        # for req in self._build_requests(self.categories):
        #     yield req
        urls = self.get_categories_from_db()
        print("urls:", len(urls))
        retries = 0
        for row in urls:
            print("url:", row[0])
            try:
                yield self._build_requests(row[0])
            except:
                retries += 1
                print("retrying...", retries)
                if retries < 5:
                    yield self._build_requests(row[0])
        #     yield scrapy.Request(url=row[0], callback=self.parse)
        # return self.get_categories_from_db()


    def parse(self, response):
        try:
            categories = response.meta.get('categories', [])
            hrefs = response.css('#search_result_item_list a.lnk_sh::attr(href)').getall()

            print("hrefs:", len(hrefs))
            #
            for href in hrefs:
                yield self.make_q10_item(href = href, url=response.url)
        except Exception as e:
            print("parse error:", e)

    def make_q10_item(self, href, url):
        item = Qoo10PLPItem(year_date=self.year_date)

        parsed = urlparse(url)
        path_parts = parsed.path.split("/")  # ['/cat', '120000019', '220000187', '320001770']

        category1_code, category2_code, category3_code = path_parts[2], path_parts[3], path_parts[4]
        plp_url = url
        seller = self.get_seller_name(href)

        item.of(
            category1_code=category1_code,
            category2_code=category2_code,
            category3_code=category3_code,
            seller=seller,
            plp_url=plp_url,
            region=self.region,
        )

        self.logger.debug(f"make_q10_item: {item.to_dict()}")
        return item

    def get_seller_name(self, href: str) -> str:
        parsed = urlparse(href)
        seller = parsed.path.split("/")[-1]
        return seller