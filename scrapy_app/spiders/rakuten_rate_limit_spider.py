"""
라쿠텐 Rate Limit 테스터 (Scrapy 버전)
=========================================
- Decodo 유료 프록시 사용
- RakutenProxyMiddleware 가 프록시 교체 및 차단 감지를 담당
- DOWNLOAD_DELAY 로 요청 간격 조절 → rate limit 탐색
- 결과는 FEEDS 설정으로 CSV / JSON 자동 저장

실행:
    scrapy crawl rakuten_rate_limit
    scrapy crawl rakuten_rate_limit -s DOWNLOAD_DELAY=1.0   # 더 빠르게
    scrapy crawl rakuten_rate_limit -s DOWNLOAD_DELAY=5.0   # 더 느리게
"""

import random
import logging
from datetime import datetime

from scrapy import Spider, Request

from scrapy_app.items.rakuten_item import RakutenRateLimitItem

log = logging.getLogger(__name__)

# ── Decodo 유료 프록시 설정 ──────────────────────────────────
DECODO_USERNAME = "spjpqm0jb6"
DECODO_PASSWORD = "ne4st3XC+w5f1zTiDu"
DECODO_HOST = "gate.decodo.com"
DECODO_PORT = 10001

DECODO_PROXY = f"http://{DECODO_USERNAME}:{DECODO_PASSWORD}@{DECODO_HOST}:{DECODO_PORT}"

# ── 설정 ────────────────────────────────────────────────────

TARGET_URLS = [
    "https://www.rakuten.co.jp/wellsuppli/info.html",
    "https://search.rakuten.co.jp/search/mall/-/100939/?p=1",
    "https://search.rakuten.co.jp/search/mall/-/100939/?p=2",
]

ROUNDS = 2000  # URL 목록 반복 횟수

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]


# ── 스파이더 ─────────────────────────────────────────────────

class RakutenRateLimitSpider(Spider):
    name = "rakuten_rate_limit"

    custom_settings = {
        # playwright 대신 기본 HTTP 핸들러 사용 (이 스파이더에서만)
        "DOWNLOAD_HANDLERS": {},

        # 요청 간격 — 0으로 설정해 최대 속도로 rate limit 탐색
        "DOWNLOAD_DELAY": 0,
        "RANDOMIZE_DOWNLOAD_DELAY": False,

        # 동시 요청 수 최대화
        "CONCURRENT_REQUESTS": 30,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 30,

        # 프록시 로테이션 + 차단 감지 미들웨어
        "DOWNLOADER_MIDDLEWARES": {
            "scrapy_app.middlewares.rakuten_proxy_middleware.RakutenProxyMiddleware": 350,
        },
        "PROXY_MAX_FAILS": 3,  # 프록시 교체 기준 실패 횟수

        # 403/429 등 HTTP 에러도 parse() 로 전달 (차단 감지 목적)
        "HTTPERROR_ALLOW_ALL": True,

        # 재시도 비활성화 (미들웨어에서 직접 제어)
        "RETRY_ENABLED": False,

        # 결과 저장 (Feed Exporter)
        "FEEDS": {
            "rakuten_results.csv": {
                "format": "csv",
                "encoding": "utf-8",
                "overwrite": True,
            },
            "rakuten_rate_limit_report.json": {
                "format": "json",
                "encoding": "utf-8",
                "overwrite": True,
                "indent": 2,
            },
        },

        "LOG_LEVEL": "INFO",
    }

    # ── 초기화 ──────────────────────────────────────────────────

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stats = {"total": 0, "success": 0, "blocked": 0, "errors": 0}

        self.proxy_pool = [DECODO_PROXY]
        log.info(f"Decodo 유료 프록시 사용: {DECODO_HOST}:{DECODO_PORT}")

    # ── 요청 생성 ────────────────────────────────────────────

    async def start(self):
        log.info("=" * 60)
        log.info("라쿠텐 Rate Limit 테스트 시작")
        log.info(f"대상 URL: {len(TARGET_URLS)}개  반복: {ROUNDS}회")
        log.info(f"프록시 풀: {len(self.proxy_pool)}개")
        log.info("=" * 60)

        for round_num in range(1, ROUNDS + 1):
            for url in TARGET_URLS:
                yield Request(
                    url=url,
                    callback=self.parse,
                    errback=self.errback,
                    headers={
                        "User-Agent": random.choice(USER_AGENTS),
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.8",
                        "Referer": "https://www.rakuten.co.jp/",
                    },
                    meta={
                        "round": round_num,
                        "dont_merge_cookies": True,
                        "download_timeout": 15,
                    },
                    dont_filter=True,  # 동일 URL 중복 요청 허용
                )

    # ── 파싱 ─────────────────────────────────────────────────

    def parse(self, response):
        is_blocked = response.meta.get("is_blocked", False)
        proxy_url = response.meta.get("proxy_url", "직접연결")
        round_num = response.meta.get("round", 0)
        is_success = not is_blocked and response.status == 200

        icon = "[OK]" if is_success else ("[BLOCK]" if is_blocked else "[WARN]")
        log.info(
            f"{icon} Round {round_num} [{response.status}] "
            f"proxy={proxy_url.split('://')[-1]} | {response.url[:60]}"
        )

        self._stats["total"] += 1
        if is_success:
            self._stats["success"] += 1
        elif is_blocked:
            self._stats["blocked"] += 1

        yield RakutenRateLimitItem(
            timestamp=datetime.now().isoformat(),
            url=response.url,
            proxy=proxy_url,
            status_code=response.status,
            is_blocked=is_blocked,
            is_success=is_success,
            error="",
            note="차단" if is_blocked else "정상",
            round=round_num,
        )

    def errback(self, failure):
        request = failure.request
        proxy_url = request.meta.get("proxy_url", "직접연결")
        round_num = request.meta.get("round", 0)

        log.error(
            f"[ERROR] Round {round_num}: {failure.type.__name__} | {request.url[:60]}"
        )

        self._stats["total"] += 1
        self._stats["errors"] += 1

        yield RakutenRateLimitItem(
            timestamp=datetime.now().isoformat(),
            url=request.url,
            proxy=proxy_url,
            status_code=None,
            is_blocked=False,
            is_success=False,
            error=str(failure.value)[:100],
            note="오류",
            round=round_num,
        )

    # ── 종료 요약 ────────────────────────────────────────────

    def closed(self, reason):
        s = self._stats
        total = max(s["total"], 1)
        block_rate = s["blocked"] / total * 100

        log.info("\n" + "=" * 60)
        log.info("테스트 결과 요약")
        log.info("=" * 60)
        log.info(f"  총 요청:  {s['total']}건")
        log.info(f"  성공:     {s['success']}건")
        log.info(f"  차단:     {s['blocked']}건")
        log.info(f"  오류:     {s['errors']}건")
        log.info(f"  차단율:   {block_rate:.1f}%")

        if block_rate == 0:
            log.info("hint: 차단 없음 -> DOWNLOAD_DELAY를 줄여서 재테스트")
        elif block_rate < 20:
            log.info("hint: 간헐적 차단 -> rate limit 경계 근처")
        else:
            log.info("hint: 차단율 높음 -> DOWNLOAD_DELAY 증가 또는 프록시 품질 개선 필요")
        log.info("=" * 60)
