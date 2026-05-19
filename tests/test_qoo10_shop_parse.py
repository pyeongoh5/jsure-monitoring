import pytest

from scrapy_app.spiders.qoo10_shop_spider import parse_follower_count


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("40,276", 40276),
        ("0", 0),
        ("1", 1),
        ("  12,345  ", 12345),
        ("", None),
        (None, None),
        ("abc", None),
    ],
)
def test_parse_follower_count(raw, expected):
    assert parse_follower_count(raw) == expected
