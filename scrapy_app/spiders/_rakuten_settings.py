"""
라쿠텐 스파이더 공통 설정
=========================================
- scrapy-impersonate(curl-cffi) 다운로드 핸들러
- Chrome 124 풀세트 헤더 / 흉내 프로파일
- retry/backoff/예외 처리
- 동시성 / 지연

각 라쿠텐 스파이더(custom_settings)에서 `**RAKUTEN_COMMON_SETTINGS` 로 펼쳐 사용.
ITEM_PIPELINES, FEEDS 같은 스파이더 고유 설정은 호출부에서 별도 추가.

파일명에 underscore prefix 를 둔 이유: Scrapy 가 spiders 디렉토리를 자동 import 하므로
'spider 가 없는 모듈' 임을 코드 리뷰어에게 명시하기 위함.
"""

# curl-cffi 가 흉내낼 브라우저 프로파일 (UA 와 일치해야 함)
IMPERSONATE_PROFILE = "chrome124"


RAKUTEN_COMMON_SETTINGS: dict = {
    # scrapy-impersonate: curl-cffi 기반 TLS/HTTP2 핑거프린트 위장
    "DOWNLOAD_HANDLERS": {
        "http": "scrapy_impersonate.ImpersonateDownloadHandler",
        "https": "scrapy_impersonate.ImpersonateDownloadHandler",
    },
    "TWISTED_REACTOR": "twisted.internet.asyncioreactor.AsyncioSelectorReactor",

    # 동시성 / 지연 — 프록시/게이트웨이 부담 + 안정성 균형
    "DOWNLOAD_DELAY": 0.2,
    "RANDOMIZE_DOWNLOAD_DELAY": True,
    "CONCURRENT_REQUESTS": 8,
    "CONCURRENT_REQUESTS_PER_DOMAIN": 8,

    # 풀세트 브라우저 헤더 (Chrome 124, macOS) — IMPERSONATE_PROFILE 과 일치
    "USER_AGENT": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "DEFAULT_REQUEST_HEADERS": {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Sec-Ch-Ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"macOS"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "Referer": "https://www.rakuten.co.jp/",
    },

    # 4xx/5xx 는 retry 미들웨어가 처리하도록 통과시킴
    "HTTPERROR_ALLOW_ALL": False,

    # 차단(403) / 게이트웨이(522) / rate limit(429) 자동 재시도
    "RETRY_ENABLED": True,
    "RETRY_TIMES": 5,
    "RETRY_HTTP_CODES": [403, 408, 429, 500, 502, 503, 504, 522, 524],
    # curl-cffi ProxyError 등 다운로드 단계 예외도 재시도
    "RETRY_EXCEPTIONS": [
        "twisted.internet.defer.TimeoutError",
        "twisted.internet.error.TimeoutError",
        "twisted.internet.error.DNSLookupError",
        "twisted.internet.error.ConnectionRefusedError",
        "twisted.internet.error.ConnectionDone",
        "twisted.internet.error.ConnectError",
        "twisted.internet.error.ConnectionLost",
        "twisted.internet.error.TCPTimedOutError",
        "twisted.web.client.ResponseFailed",
        "builtins.OSError",
        "curl_cffi.requests.exceptions.ProxyError",
        "curl_cffi.requests.exceptions.ConnectionError",
        "curl_cffi.requests.exceptions.Timeout",
        "curl_cffi.curl.CurlError",
    ],

    "LOG_LEVEL": "INFO",
}
