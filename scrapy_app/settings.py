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




BOT_NAME = "myspider"

SPIDER_MODULES = ["scrapy_app.spiders"]
NEWSPIDER_MODULE = "scrapy_app.spiders"

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

ITEM_PIPELINES = {}

DOWNLOAD_HANDLERS = {
    'http': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
    'https': 'scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler',
}
