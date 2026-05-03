"""
라쿠텐 카테고리 수집기 (3-레벨 평면 구조, qoo10_categories 스타일)
=========================================
- 시작: ranking.rakuten.co.jp/daily/{root_code}/  (기본 100939 = 화장품)
- 각 페이지의 #left-sidebar .genreInnerUl > .genreMenuLink 에서 하위 카테고리 추출
- root → level1 → level2 → level3 순서로 3단 탐색
- 최종 leaf(level3) 단위로 RakutenCategoryItem(category1/2/3) 한 행을 emit
- 결과는 FEEDS 설정으로 CSV / JSON 자동 저장

실행:
    scrapy crawl rakuten_category
    scrapy crawl rakuten_category -a root_code=100939
"""

import re
import logging
from urllib.parse import urljoin

from scrapy import Spider, Request

from scrapy_app.items.base_item import today_kst
from scrapy_app.items.rakuten_category_item import RakutenCategoryItem
from scrapy_app.spiders._rakuten_settings import (
    IMPERSONATE_PROFILE,
    RAKUTEN_COMMON_SETTINGS,
)

log = logging.getLogger(__name__)

ROOT_BASE = "https://ranking.rakuten.co.jp/daily/"
CATEGORY_CODE_RE = re.compile(r"/daily/(\d+)/?")

HEALTH_FOOD_CATEGORY_ID = '100987'
HEALTH_FOOD_CATEGORY_NAME = '건강기능식품'

BEAUTY_CATEGORY_ID = '100939'
BEAUTY_CATEGORY_NAME = '화장품'

# root_code → root_name 매핑. 신규 root 추가 시 여기에 등록하거나 -a root_name=... 으로 강제 지정.
ROOT_NAMES: dict[str, str] = {
    HEALTH_FOOD_CATEGORY_ID: HEALTH_FOOD_CATEGORY_NAME,
    BEAUTY_CATEGORY_ID: BEAUTY_CATEGORY_NAME,
}


class RakutenCategorySpider(Spider):
    name = "rakuten_category"

    custom_settings = {
        **RAKUTEN_COMMON_SETTINGS,

        "ITEM_PIPELINES": {
            "scrapy_app.pipelines.rakuten_category_pipeline.RakutenCategoryPipeline": 300,
        },

        "FEEDS": {
            "rakuten_categories.csv": {
                "format": "csv",
                "encoding": "utf-8",
                "overwrite": True,
            },
            "rakuten_categories.json": {
                "format": "json",
                "encoding": "utf-8",
                "overwrite": True,
                "indent": 2,
            },
        },
    }

    def __init__(
        self,
        root_code: str = HEALTH_FOOD_CATEGORY_ID,
        root_name: str | None = None,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.root_code = str(root_code)
        # CLI 인자 우선, 없으면 매핑 lookup, 그래도 없으면 None
        self.root_name = root_name or ROOT_NAMES.get(self.root_code)
        self.year_date = today_kst()
        self._stats = {"items": 0, "pages": 0}
        if not self.root_name:
            log.warning(
                f"root_name 미지정 + 매핑에 root_code={self.root_code} 없음. "
                f"필요 시 -a root_name=... 또는 ROOT_NAMES 매핑에 추가하세요."
            )

    # ── 시작 ─────────────────────────────────────────────────

    async def start(self):
        url = f"{ROOT_BASE}{self.root_code}/"
        log.info(
            f"카테고리 수집 시작: root_code={self.root_code} root_name={self.root_name!r}"
        )
        yield Request(
            url=url,
            callback=self.parse_lvl1,
            dont_filter=True,
            meta={
                "impersonate": IMPERSONATE_PROFILE,
                "root_code": self.root_code,
                "root_name": self.root_name,
            },
        )

    # ── 사이드바 파서 ─────────────────────────────────────────

    def _extract_subcategories(self, response) -> list[tuple[str, str, str]]:
        """#left-sidebar 사이드바의 하위 카테고리 (code, name, url) 목록."""
        links = response.css("#left-sidebar .genreInnerUl > .genreMenuLink")
        if not links:
            links = response.css("#left-sidebar .genreInnerUl a.genreMenuLink")

        out: list[tuple[str, str, str]] = []
        for a in links:
            href = a.css("::attr(href)").get()
            if not href:
                continue
            abs_url = urljoin(response.url, href)
            m = CATEGORY_CODE_RE.search(abs_url)
            if not m:
                continue
            code = m.group(1)

            name = a.css("font font::text").get()
            if not name:
                name = "".join(a.css("::text").getall())
            name = (name or "").strip()
            if not name:
                continue

            out.append((code, name, abs_url))
        return out

    # ── 레벨별 콜백 ──────────────────────────────────────────

    def parse_lvl1(self, response):
        self._stats["pages"] += 1
        root_code = response.meta.get("root_code", self.root_code)
        root_name = response.meta.get("root_name", self.root_name)
        subs = self._extract_subcategories(response)
        log.info(f"[lvl1] {response.url} -> {len(subs)}개")
        for code, name, url in subs:
            yield Request(
                url=url,
                callback=self.parse_lvl2,
                dont_filter=True,
                meta={
                    "impersonate": IMPERSONATE_PROFILE,
                    "root_code": root_code,
                    "root_name": root_name,
                    "category1_code": code,
                    "category1_name": name,
                    "category1_url": url,
                },
            )

    def parse_lvl2(self, response):
        self._stats["pages"] += 1
        meta = response.meta
        subs = self._extract_subcategories(response)
        log.info(
            f"[lvl2] cat1={meta.get('category1_code')} -> {len(subs)}개"
        )
        # lvl2 자식이 없으면 cat1 만 가진 row 한 번 emit
        if not subs:
            yield self._build_item(
                root_code=meta["root_code"],
                root_name=meta.get("root_name"),
                category1_code=meta["category1_code"],
                category1_name=meta["category1_name"],
                url=meta.get("category1_url") or response.url,
            )
            return

        for code, name, url in subs:
            yield Request(
                url=url,
                callback=self.parse_lvl3,
                dont_filter=True,
                meta={
                    "impersonate": IMPERSONATE_PROFILE,
                    "root_code": meta["root_code"],
                    "root_name": meta.get("root_name"),
                    "category1_code": meta["category1_code"],
                    "category1_name": meta["category1_name"],
                    "category2_code": code,
                    "category2_name": name,
                    "category2_url": url,
                },
            )

    def parse_lvl3(self, response):
        self._stats["pages"] += 1
        meta = response.meta
        subs = self._extract_subcategories(response)
        log.info(
            f"[lvl3] cat1={meta.get('category1_code')} cat2={meta.get('category2_code')} "
            f"-> {len(subs)}개"
        )

        # lvl3(leaf) 없으면 cat1+cat2 까지 가진 row 한 번 emit (cat3 은 NULL)
        if not subs:
            yield self._build_item(
                root_code=meta["root_code"],
                root_name=meta.get("root_name"),
                category1_code=meta["category1_code"],
                category1_name=meta["category1_name"],
                category2_code=meta["category2_code"],
                category2_name=meta["category2_name"],
                url=meta.get("category2_url") or response.url,
            )
            return

        for code, name, url in subs:
            yield self._build_item(
                root_code=meta["root_code"],
                root_name=meta.get("root_name"),
                category1_code=meta["category1_code"],
                category1_name=meta["category1_name"],
                category2_code=meta["category2_code"],
                category2_name=meta["category2_name"],
                category3_code=code,
                category3_name=name,
                url=url,
            )

    # ── 아이템 빌드 ──────────────────────────────────────────

    def _build_item(self, **fields):
        self._stats["items"] += 1
        return RakutenCategoryItem(year_date=self.year_date).of(**fields).to_dict()

    # ── 종료 ─────────────────────────────────────────────────

    def closed(self, reason):
        log.info("=" * 60)
        log.info(
            f"수집 완료 - 페이지: {self._stats['pages']}건, "
            f"카테고리(leaf): {self._stats['items']}건"
        )
        log.info("=" * 60)
