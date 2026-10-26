import pytest
from scrapy import Request, Spider
from scrapy.http import HtmlResponse

from scrapy_app.middlewares.qoo10_block_middleware import (
    Qoo10BlockMiddleware,
    is_block_page,
)
from scrapy_app.spiders.qoo10_sdp_spider import Q10PLPSpider

# 실제로 받아본 Qoo10 차단 응답 (HTTP 200 으로 내려온다)
BLOCK_HTML = """<!DOCTYPE html><html><body>
<div class="section_error_full">
    <div class="middle">
        <strong>エラーが発生しました</strong>
        <p>connecting 116.33.25.150</p>
    </div>
    <div class="bottom">18.94a52b17.1788668561.79218b00</br>523 Error</div>
</div></body></html>"""

GOOD_HTML = """<html><body><div class="seller"><div class="slr_info">
<dl><dt>販売者/会社名</dt><dd>주식회사 테스트</dd></dl>
<dl><dt>住所</dt><dd>Tokyo</dd></dl>
</div></div></body></html>"""


def _response(html, url="https://www.qoo10.jp/shop-info/abc", status=200):
    req = Request(url, meta={"seller": "abc", "region": "JP"})
    return HtmlResponse(url, body=html.encode(), encoding="utf-8",
                        status=status, request=req)


def test_is_block_page():
    assert is_block_page(BLOCK_HTML.encode())
    assert not is_block_page(GOOD_HTML.encode())


def test_block_page_becomes_retry():
    """차단 페이지는 200 이어도 재시도로 전환돼야 한다."""
    spider = Spider(name="t")
    spider.crawler = _FakeCrawler()
    resp = _response(BLOCK_HTML)

    out = Qoo10BlockMiddleware().process_response(resp.request, resp, spider)

    assert isinstance(out, Request), "차단 페이지가 응답으로 통과됐다"
    assert out.meta["retry_times"] == 1
    assert spider.crawler.stats.get_value("qoo10/block_page_detected") == 1


def test_normal_page_passes_through():
    spider = Spider(name="t")
    spider.crawler = _FakeCrawler()
    resp = _response(GOOD_HTML)
    assert Qoo10BlockMiddleware().process_response(resp.request, resp, spider) is resp


def test_parse_skips_page_without_slr_info():
    """빈 행이 DB 에 들어가면 '수집됨' 으로 보이므로 아무것도 emit 하지 않는다."""
    spider = Q10PLPSpider()
    spider.crawler = _FakeCrawler()
    assert list(spider.parse(_response(BLOCK_HTML)) or []) == []


def test_parse_emits_shop_top_request_for_good_page():
    spider = Q10PLPSpider()
    spider.crawler = _FakeCrawler()
    out = list(spider.parse(_response(GOOD_HTML)))
    assert len(out) == 1
    assert out[0].url == "https://www.qoo10.jp/shop/abc/"
    assert out[0].meta["result"]["販売者/会社名"] == "주식회사 테스트"


def test_mode_arg_validated():
    assert Q10PLPSpider().mode == "all"
    assert Q10PLPSpider(mode="missing").mode == "missing"
    with pytest.raises(ValueError):
        Q10PLPSpider(mode="typo")


class _FakeCrawler:
    """get_retry_request / stats 가 요구하는 최소한의 crawler 스텁."""

    def __init__(self):
        from scrapy.settings import Settings
        from scrapy.statscollectors import MemoryStatsCollector

        self.settings = Settings()
        self.stats = MemoryStatsCollector(self)


def test_cleanup_query_keeps_one_best_row_per_url():
    """company 있는 행 우선, 그 안에서 최신 id — url 당 정확히 한 행만 남긴다."""
    from scrapy_app.spiders.qoo10_sdp_spider import CLEANUP_QUERY

    assert "DISTINCT ON (url)" in CLEANUP_QUERY
    assert "(company IS NOT NULL) DESC, id DESC" in CLEANUP_QUERY
    # NULL 행만 지우면 중복된 정상 행이 남는다 — 그 회귀를 막는다
    assert "company IS NULL" not in CLEANUP_QUERY
