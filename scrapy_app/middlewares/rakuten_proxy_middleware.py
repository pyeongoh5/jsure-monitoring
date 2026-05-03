import logging

from scrapy import signals

log = logging.getLogger(__name__)

BLOCK_INDICATORS = [
    "access denied",
    "forbidden",
    "too many requests",
    "rate limit",
    "please try again",
    "temporarily unavailable",
    "captcha",
    "robot",
    "automated",
]


class RakutenProxyMiddleware:
    """
    프록시 로테이션 + 차단 감지 미들웨어.

    spider.proxy_pool (list[str]) 에서 프록시 URL 목록을 읽어옵니다.
    차단 감지 시 fail_count 를 올리고, PROXY_MAX_FAILS 초과 시 다음 프록시로 교체합니다.
    """

    def __init__(self, max_fails: int = 3):
        self.proxy_pool: list[str] = []
        self.fail_counts: dict[str, int] = {}
        self.current_idx = 0
        self.max_fails = max_fails
        self.rotation_count = 0

    @classmethod
    def from_crawler(cls, crawler):
        obj = cls(max_fails=crawler.settings.getint("PROXY_MAX_FAILS", 3))
        crawler.signals.connect(obj.spider_opened, signal=signals.spider_opened)
        return obj

    def spider_opened(self, spider):
        self.proxy_pool = getattr(spider, "proxy_pool", [])
        log.info(f"프록시 미들웨어 초기화: {len(self.proxy_pool)}개 프록시 로드")

    # ── 현재 프록시 ──────────────────────────────────────────

    @property
    def current_proxy(self) -> str | None:
        if not self.proxy_pool:
            return None
        return self.proxy_pool[self.current_idx % len(self.proxy_pool)]

    def rotate_proxy(self):
        if not self.proxy_pool:
            return
        self.current_idx = (self.current_idx + 1) % len(self.proxy_pool)
        self.rotation_count += 1
        log.info(f"프록시 교체 ({self.rotation_count}회) -> {self.current_proxy}")

    # ── 차단 판단 ────────────────────────────────────────────

    def _is_blocked(self, response) -> bool:
        if response.status in [403, 429, 503]:
            return True
        text = response.text.lower()
        return any(indicator in text for indicator in BLOCK_INDICATORS)

    # ── Scrapy 미들웨어 훅 ───────────────────────────────────

    def process_request(self, request, spider):
        proxy = self.current_proxy
        if proxy:
            request.meta["proxy"] = proxy
            request.meta["proxy_url"] = proxy
        else:
            request.meta["proxy_url"] = "직접연결"

    def process_response(self, request, response, spider):
        proxy_url = request.meta.get("proxy_url", "직접연결")

        if self._is_blocked(response):
            log.warning(
                f"차단 감지 [{response.status}] proxy={proxy_url} url={request.url[:60]}"
            )
            request.meta["is_blocked"] = True

            if proxy_url != "직접연결":
                self.fail_counts[proxy_url] = self.fail_counts.get(proxy_url, 0) + 1
                if self.fail_counts[proxy_url] >= self.max_fails:
                    self.rotate_proxy()
        else:
            request.meta["is_blocked"] = False
            if proxy_url != "직접연결":
                self.fail_counts[proxy_url] = 0

        return response

    def process_exception(self, request, exception, spider):
        proxy_url = request.meta.get("proxy_url", "직접연결")
        log.warning(f"프록시 오류: {proxy_url} - {type(exception).__name__}: {exception}")

        if proxy_url != "직접연결":
            self.fail_counts[proxy_url] = self.fail_counts.get(proxy_url, 0) + 1
            if self.fail_counts[proxy_url] >= self.max_fails:
                self.rotate_proxy()
