import scrapy
try:
    from scrapy_playwright.page import PageCoroutine
except Exception:
    # fallback: simple compatibility shim if PageCoroutine is not available
    class PageCoroutine:
        def __init__(self, method, *args, **kwargs):
            self.method = method
            self.args = args
            self.kwargs = kwargs
            self.result = None

class InfiniteScrollSpider(scrapy.Spider):
    name = "infinite_scroll"
    start_urls = ["https://example.com/infinite-scroll"]

    def start_requests(self):
        yield scrapy.Request(
            self.start_urls[0],
            meta={
                "playwright": True,
                "playwright_page_coroutines": [
                    # 조건이 만족될 때까지 스크롤 반복
                    PageCoroutine("evaluate", """
                        async () => {
                            let maxScrolls = 20;
                            let count = 0;
                            while (!document.querySelector('div.end-marker') && count < maxScrolls) {
                                window.scrollBy(0, document.body.scrollHeight);
                                await new Promise(r => setTimeout(r, 2000));
                                count++;
                            }
                        }
                    """),
                ],
            },
            callback=self.parse
        )

    async def parse(self, response):
        items = response.css("div.item")
        for item in items:
            yield {
                "title": item.css("h2::text").get(),
                "url": item.css("a::attr(href)").get()
            }
