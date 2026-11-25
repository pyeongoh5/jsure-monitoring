# # Fix for local Twisted reactor lacking _handleSignals: add a safe stub so
# # Scrapy's install_shutdown_handlers() doesn't raise AttributeError.
# try:
#     from twisted.internet import reactor as _twisted_reactor
#     if not hasattr(_twisted_reactor, "_handleSignals"):
#         # provide a no-op handler; this avoids calling a missing method on some
#         # reactor implementations in local environments (e.g., conda mac builds).
#         setattr(_twisted_reactor, "_handleSignals", lambda *a, **k: None)
# except Exception:
#     # if twisted is not present or import fails, ignore — settings will handle missing playwright etc.
#     pass
#
# import os
#
# # scrapy_playwright의 최신 배포판은 middleware 모듈을 제공하지 않습니다.
# # 대신 다운로드 핸들러를 등록해야 합니다.
# # Playwright 연동을 강제로 활성화하지 않도록 환경변수로 제어합니다.
# ENABLE_PLAYWRIGHT = os.environ.get("ENABLE_SCRAPY_PLAYWRIGHT", "0") == "1"
# TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
#
# if ENABLE_PLAYWRIGHT:
#     try:
#         import scrapy_playwright  # type: ignore
#         # TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
#         DOWNLOAD_HANDLERS = {
#             'http': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
#             'https': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
#         }
#
#         # Playwright 설정
#         PLAYWRIGHT_BROWSER_TYPE = "chromium"  # chromium, firefox, webkit 가능
#         PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT = 30000
#         PLAYWRIGHT_LAUNCH_OPTIONS = {"headless": True}
#
#         # Playwright 사용 시 권장 Twisted 리액터는 환경변수로 설정하세요:
#         # export TWISTED_REACTOR="twisted.internet.asyncioreactor.AsyncioSelectorReactor"
#     except Exception:
#         DOWNLOAD_HANDLERS = {}
# else:
#     DOWNLOAD_HANDLERS = {}
#
# # Spider 모듈 설정
# SPIDER_MODULES = ['scrapy_app.spiders']
# NEWSPIDER_MODULE = 'scrapy_app.spiders'




import os

BOT_NAME = "myspider"

SPIDER_MODULES = ["scrapy_app.spiders"]
NEWSPIDER_MODULE = "scrapy_app.spiders"

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

ITEM_PIPELINES = {}

DOWNLOAD_HANDLERS = {
    'http': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
    'https': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
}

# 브라우저가 보내는 헤더를 그대로 쓴다.
# scrapy-playwright 기본값은 use_scrapy_headers 라서 브라우저 요청의 UA 를
# 'Scrapy/x.y (+https://scrapy.org)' 로 덮어쓴다. 엔진은 Chrome 인데 UA 는 봇이라
# Qoo10 가 200 위장 523 으로 막는다 (2026-11 측정: 단독 playwright 5/5 통과,
# scrapy-playwright 0/1290).
# -s 로는 문자열 "None" 이 들어가 핸들러가 죽으므로 반드시 여기서 설정한다.
PLAYWRIGHT_PROCESS_REQUEST_HEADERS = None


# 브라우저가 굳이 받을 필요 없는 리소스는 끊어 페이지 로드 시간을 줄인다.
# plp 는 스크롤 종료 판정에 getComputedStyle()/offsetHeight 를 쓰므로
# stylesheet 를 끊으면 판정이 깨진다 — 기본값에서 제외한다.
ABORT_RESOURCE_TYPES = tuple(
    t.strip() for t in os.environ.get("QOO10_ABORT_RESOURCES", "image,media,font").split(",")
    if t.strip()
)


def _abort_heavy_assets(request):
    return request.resource_type in ABORT_RESOURCE_TYPES


PLAYWRIGHT_ABORT_REQUEST = _abort_heavy_assets
