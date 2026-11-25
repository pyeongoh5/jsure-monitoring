import pytest
from scrapy.exceptions import CloseSpider
from scrapy.http import HtmlResponse

from scrapy_app.spiders.qoo10_category_spider import MAIN_CATEGORIES, find_main_sections


def _home(*names):
    items = "".join(
        f'<li class="cate_list_item"><a href="/gmkt.inc/Category/{i}">{n}</a>'
        f'<ul><li class="cate_depth_item"><a href="/cat/1200000{i}">sub</a></li></ul>'
        f"</li>"
        for i, n in enumerate(names)
    )
    return HtmlResponse(
        url="https://www.qoo10.jp/",
        body=f"<html><body><ul>{items}</ul></body></html>".encode(),
        encoding="utf-8",
    )


def test_finds_all_main_categories():
    found = find_main_sections(_home(*MAIN_CATEGORIES))
    assert set(found) == set(MAIN_CATEGORIES)


def test_missing_main_category_stops_the_spider():
    """이름이 바뀌면 조용히 0건이 아니라 즉시 멈춰야 한다."""
    partial = _home(*MAIN_CATEGORIES[:-1])
    with pytest.raises(CloseSpider) as e:
        find_main_sections(partial)
    # CloseSpider 는 메시지를 str() 이 아니라 .reason 에 담는다 (finish_reason 으로 찍힌다)
    assert MAIN_CATEGORIES[-1] in e.value.reason


def test_section_is_scoped_to_its_own_category():
    """다른 대분류의 하위 항목을 끌어오면 안 된다."""
    found = find_main_sections(_home(*MAIN_CATEGORIES))
    for name, section in found.items():
        subs = section.xpath('.//li[@class="cate_depth_item"]')
        assert len(subs) == 1, f"{name} 가 이웃 섹션까지 집었다"
