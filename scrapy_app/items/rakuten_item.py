import scrapy


class RakutenRateLimitItem(scrapy.Item):
    timestamp = scrapy.Field()
    url = scrapy.Field()
    proxy = scrapy.Field()
    status_code = scrapy.Field()
    is_blocked = scrapy.Field()
    is_success = scrapy.Field()
    error = scrapy.Field()
    note = scrapy.Field()
    round = scrapy.Field()
