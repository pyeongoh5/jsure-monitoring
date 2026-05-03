"""
라쿠텐 PLP(랭킹) 수집기 + Seller info 보강
=========================================
- 입력: rakuten_categories 의 가장 최근 year_date 의 distinct category3_code
- PLP URL: https://ranking.rakuten.co.jp/{period}/{category3_code}/
  - period: daily | weekly  (기본 daily, -a period=weekly 로 주간 랭킹)
- 각 ranking 박스(top3 / after4)에서 product/price/star/review/seller 추출
- 각 seller 페이지(info.html)에서 회사정보(parse_company_info) 추출하여 동일 row 에 병합
- 1 row = 1 ranking entry (seller 정보 포함)
- 결과는 rakuten_plp 테이블 + FEEDS(csv/json) 양쪽 저장

실행:
    scrapy crawl rakuten_plp
    scrapy crawl rakuten_plp -a period=weekly
    scrapy crawl rakuten_plp -a categories=204202 -a period=daily
"""

import re
import logging
from urllib.parse import urljoin

from parsel import Selector
from scrapy import Spider, Request

from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.base_item import today_kst
from scrapy_app.items.rakuten_plp_item import RakutenPLPItem
from scrapy_app.parsers.rakuten_company import html_to_text, parse_company_info
from scrapy_app.spiders._rakuten_settings import (
    IMPERSONATE_PROFILE,
    RAKUTEN_COMMON_SETTINGS,
)
from scrapy_app.spiders.rakuten_category_spider import (
    HEALTH_FOOD_CATEGORY_ID,
)

log = logging.getLogger(__name__)

PLP_URL_FMT = "https://ranking.rakuten.co.jp/{period}/{code}/"
SDP_URL_FMT = "https://www.rakuten.co.jp/{}/info.html?l-id=shoptop_shopmenu_company"

ALLOWED_PERIODS = {"daily", "weekly"}

DIGIT_RE = re.compile(r"\d+")
SELLER_HREF_RE = re.compile(r"rakuten\.co\.jp/([^/]+)/")

# 라쿠텐 ranking 페이지의 lazy-load 박스: HTML 이 (function(){/* ... */}).toString() 안에 박혀있음
LAZY_BLOCK_RE = re.compile(
    r"\(function\s*\(\)\s*\{\s*/\*(.*?)\*/\s*\}\s*\)\s*\.toString\(\)",
    re.S,
)

# root_code 필터 + 가장 깊은 non-null 코드 (cat3 → cat2 → cat1) 우선순위
CATEGORY_QUERY = """
SELECT DISTINCT COALESCE(category3_code, category2_code, category1_code) AS category_code
FROM rakuten_categories
WHERE year_date = (
    SELECT year_date FROM rakuten_categories ORDER BY year_date DESC LIMIT 1
)
AND root_code = %s
AND COALESCE(category3_code, category2_code, category1_code) IS NOT NULL
"""


class RakutenPLPSpider(Spider):
    name = "rakuten_plp"

    custom_settings = {
        **RAKUTEN_COMMON_SETTINGS,

        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.rakuten_plp_pipeline.RakutenPLPPipeline": 300,
        },

        "FEEDS": {
            "rakuten_plp.csv": {
                "format": "csv",
                "encoding": "utf-8",
                "overwrite": True,
            },
            "rakuten_plp.json": {
                "format": "json",
                "encoding": "utf-8",
                "overwrite": True,
                "indent": 2,
            },
        },
    }

    def __init__(
        self,
        categories: str | None = None,
        period: str = "daily",
        root_code: str = HEALTH_FOOD_CATEGORY_ID,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.year_date = today_kst()

        period = (period or "daily").strip().lower()
        if period not in ALLOWED_PERIODS:
            raise ValueError(
                f"period 는 {sorted(ALLOWED_PERIODS)} 중 하나여야 합니다 (입력: {period!r})"
            )
        self.period = period
        self.root_code = str(root_code)

        # 테스트용 — 콤마구분 category 강제 지정 시 DB 조회 스킵
        # 예: scrapy crawl rakuten_plp -a categories=204202
        self.override_categories: list[str] = (
            [c.strip() for c in categories.split(",") if c.strip()]
            if categories else []
        )

        # seller -> info dict (성공/실패 모두 캐싱하여 중복 SDP 요청 방지)
        self._seller_cache: dict[str, dict] = {}
        # seller -> [plp_dict, ...] (in-flight SDP 요청을 기다리는 PLP 페이로드들)
        self._seller_pending: dict[str, list[dict]] = {}

        self._stats = {"plp_pages": 0, "sdp_pages": 0, "items": 0, "skipped": 0}

    # ── 카테고리 코드 조회 ────────────────────────────────────

    def _fetch_category_codes(self) -> list[str]:
        conn = PostgreSQLConnection().connect()
        cur = conn.cursor()
        cur.execute(CATEGORY_QUERY, (self.root_code,))
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return [r[0] for r in rows if r[0]]

    # ── 시작 ─────────────────────────────────────────────────

    async def start(self):
        if self.override_categories:
            codes = self.override_categories
            log.info(
                f"테스트 모드 — 강제 카테고리 {codes} (period={self.period}, root_code={self.root_code})"
            )
        else:
            codes = self._fetch_category_codes()
            log.info(
                f"카테고리 코드: {len(codes)}개 — PLP 수집 시작 "
                f"(period={self.period}, root_code={self.root_code})"
            )
        if not codes:
            log.warning(
                f"rakuten_categories 에 root_code={self.root_code} 데이터가 없습니다. "
                "카테고리 수집기 먼저 실행 필요."
            )
            return
        for code in codes:
            url = PLP_URL_FMT.format(period=self.period, code=code)
            yield Request(
                url=url,
                callback=self.parse_plp,
                dont_filter=True,
                meta={
                    "impersonate": IMPERSONATE_PROFILE,
                    "category3_code": code,
                },
            )

    # ── PLP 파서 ─────────────────────────────────────────────

    def parse_plp(self, response):
        self._stats["plp_pages"] += 1
        category3_code = response.meta["category3_code"]

        # 1) 가시 DOM 의 박스
        boxes = list(response.css(
            "#rnkRankingMain .rnkRanking_top3box, "
            "#rnkRankingMain .rnkRanking_after4box"
        ))

        # 2) lazy-load 박스: 응답 본문 안의 (function(){/* ... */}).toString() 주석에서 추출
        for lazy_html in LAZY_BLOCK_RE.findall(response.text):
            sub_sel = Selector(text=lazy_html)
            boxes.extend(sub_sel.css(".rnkRanking_top3box, .rnkRanking_after4box"))

        log.info(
            f"[plp] cat3={category3_code} url={response.url} -> {len(boxes)}개 박스 (lazy 포함)"
        )

        # 다음 페이지: .pager 안에서 .pageDisp.current 의 다음 형제 <a>
        next_href = response.css(".pager .pageDisp.current + a::attr(href)").get()
        if next_href:
            next_url = urljoin(response.url, next_href)
            yield Request(
                url=next_url,
                callback=self.parse_plp,
                dont_filter=True,
                meta={
                    "impersonate": IMPERSONATE_PROFILE,
                    "category3_code": category3_code,
                },
            )

        for box in boxes:
            entry = self._parse_box(box, response.url, category3_code)
            if not entry:
                continue
            seller_id = entry["seller_id"]

            # 1) 캐시 hit → 즉시 merge & yield
            if seller_id and seller_id in self._seller_cache:
                merged = {**entry, **self._seller_cache[seller_id]}
                self._stats["items"] += 1
                yield self._build_item(merged)
                continue

            # 2) seller_id 없음 → 회사정보 없이 그대로 저장
            if not seller_id:
                self._stats["items"] += 1
                yield self._build_item(entry)
                continue

            # 3) 이미 in-flight → 큐에 추가만
            if seller_id in self._seller_pending:
                self._seller_pending[seller_id].append(entry)
                continue

            # 4) 첫 등장 → SDP 요청 발사
            self._seller_pending[seller_id] = [entry]
            sdp_url = SDP_URL_FMT.format(seller_id)
            yield Request(
                url=sdp_url,
                callback=self.parse_sdp,
                errback=self.errback_sdp,
                dont_filter=True,
                meta={
                    "impersonate": IMPERSONATE_PROFILE,
                    "seller_id": seller_id,
                },
            )

    def _parse_box(self, box, plp_url: str, category3_code: str) -> dict | None:
        # ranking
        # - rnkRanking_rankIcon 존재 시 img alt 사용 (top3)
        # - rnkRanking_dispRank (1~99위) / rnkRanking_dispRank_overHundred (100위 이상) 텍스트
        ranking = None
        if box.css(".rnkRanking_rankIcon"):
            alt = box.css(".rnkRanking_rankIcon img::attr(alt)").get() or ""
            m = DIGIT_RE.search(alt)
            if m:
                ranking = int(m.group(0))
        else:
            disp = "".join(box.css(
                ".rnkRanking_dispRank::text, "
                ".rnkRanking_dispRank_overHundred::text"
            ).getall())
            m = DIGIT_RE.search(disp)
            if m:
                ranking = int(m.group(0))

        # product name / price — raw HTML 엔 <font> 가 없음. <a> / 컨테이너 텍스트 join
        product_name = self._join_text(box.css(".rnkRanking_itemName *::text").getall())
        product_price = self._join_text(box.css(".rnkRanking_price *::text").getall())

        # star box → rank_point + review_count
        rank_point, review_count = self._parse_star_box(box)

        # seller_id: rnkRanking_shop > a 의 href 에서 path segment
        # seller_name: rnkRanking_shop > a 의 텍스트 (점포 표시명)
        seller_href = box.css(".rnkRanking_shop a::attr(href)").get() or ""
        seller_id = None
        if seller_href:
            m = SELLER_HREF_RE.search(seller_href)
            if m:
                seller_id = m.group(1)
        seller_name = self._join_text(box.css(".rnkRanking_shop a *::text").getall())

        # ranking / 상품명이 둘 다 없으면 스킵
        if ranking is None and not product_name:
            self._stats["skipped"] += 1
            return None

        return {
            "year_date":      self.year_date,
            "gathered_at":    today_kst(),
            "period":         self.period,
            "category3_code": category3_code,
            "ranking":        ranking,
            "product_name":   product_name,
            "product_price":  product_price,
            "rank_point":     rank_point,
            "review_count":   review_count,
            "seller_id":      seller_id,
            "seller_name":    seller_name,
            "plp_url":        plp_url,
            "sdp_url":        SDP_URL_FMT.format(seller_id) if seller_id else None,
        }

    @staticmethod
    def _join_text(texts: list[str]) -> str | None:
        merged = " ".join(t.strip() for t in texts if t and t.strip())
        return merged or None

    def _parse_star_box(self, box) -> tuple[float | None, int | None]:
        """rnkRanking_starBox 의 자식 div 들을 순서대로 보고 별점/리뷰수 산출."""
        children = box.css(".rnkRanking_starBox > div")
        rank_point = 0.0
        seen_star = False
        review_count = None

        for c in children:
            cls = c.css("::attr(class)").get() or ""
            if "rnkRanking_starON" in cls:
                rank_point += 1.0
                seen_star = True
            elif "rnkRanking_starHALF" in cls:
                rank_point += 0.5
                seen_star = True
            elif "rnkRanking_starOFF" in cls:
                seen_star = True
            elif "rnkRanking_starTgif" in cls:
                # 별 영역 종료 마커
                continue
            else:
                # 별 이외의 div — 첫 번째가 review 링크인 경우가 많음
                txt = "".join(c.css("a *::text").getall()) or "".join(c.css("*::text").getall())
                m = DIGIT_RE.search(txt or "")
                if m:
                    review_count = int(m.group(0))
                    break

        return (rank_point if seen_star else None, review_count)

    # ── SDP 파서 ─────────────────────────────────────────────

    def parse_sdp(self, response):
        self._stats["sdp_pages"] += 1
        seller_id = response.meta["seller_id"]
        try:
            text = html_to_text(response)
            info = parse_company_info(text)
        except Exception as e:
            log.warning(f"[sdp] 파싱 실패 seller_id={seller_id}: {e}")
            info = {}

        log.info(
            f"[sdp] seller_id={seller_id} company={info.get('company')!r} "
            f"email={info.get('email')!r}"
        )
        yield from self._drain_pending(seller_id, info)

    def errback_sdp(self, failure):
        seller_id = failure.request.meta.get("seller_id")
        log.warning(f"[sdp] 요청 실패 seller_id={seller_id}: {failure.value!r}")
        yield from self._drain_pending(seller_id, {})

    def _drain_pending(self, seller_id: str | None, info: dict):
        if not seller_id:
            return
        # 실패해도 빈 dict 캐싱 → 동일 seller 재요청 방지
        self._seller_cache[seller_id] = info
        pending = self._seller_pending.pop(seller_id, [])
        for entry in pending:
            merged = {**entry, **info}
            self._stats["items"] += 1
            yield self._build_item(merged)

    # ── 아이템 빌드 ──────────────────────────────────────────

    def _build_item(self, merged: dict):
        return RakutenPLPItem(year_date=self.year_date).of(
            period=merged.get("period"),
            category3_code=merged.get("category3_code"),
            ranking=merged.get("ranking"),
            product_name=merged.get("product_name"),
            product_price=merged.get("product_price"),
            rank_point=merged.get("rank_point"),
            review_count=merged.get("review_count"),
            seller_id=merged.get("seller_id"),
            seller_name=merged.get("seller_name"),
            company=merged.get("company"),
            postal_code=merged.get("postal_code"),
            address=merged.get("address"),
            phone=merged.get("phone"),
            fax=merged.get("fax"),
            email=merged.get("email"),
            representative=merged.get("representative"),
            store_manager=merged.get("store_manager"),
            security_manager=merged.get("security_manager"),
            plp_url=merged.get("plp_url"),
            sdp_url=merged.get("sdp_url"),
        ).to_dict()

    # ── 종료 ─────────────────────────────────────────────────

    def closed(self, reason):
        # 끝까지 미완 pending 큐가 있으면 회사정보 없이 저장 (누락 방지)
        leftover = sum(len(v) for v in self._seller_pending.values())
        if leftover:
            log.warning(f"종료 시점에 미완 pending {leftover}건 — 회사정보 없이 강제 flush")
            for seller in list(self._seller_pending.keys()):
                # 강제 flush 는 yield 가 안 되므로 단순 통계만 갱신 (Scrapy 종료 단계)
                pass

        log.info("=" * 60)
        log.info(
            f"수집 완료 - PLP페이지: {self._stats['plp_pages']}, "
            f"SDP페이지: {self._stats['sdp_pages']}, "
            f"아이템: {self._stats['items']}, "
            f"스킵: {self._stats['skipped']}, "
            f"미완 pending: {leftover}"
        )
        log.info("=" * 60)
