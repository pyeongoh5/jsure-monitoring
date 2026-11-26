"""Qoo10 소프트블락(523) 감지 미들웨어.

Qoo10 은 차단/오류 시 Akamai 에러 페이지를 **HTTP 200** 으로 내려준다.

    <div class="section_error_full">
        <strong>エラーが発生しました</strong>
        ...
        523 Error

상태코드가 200 이라 Scrapy 기본 retry 미들웨어가 걸리지 않고, 스파이더는
셀렉터가 아무것도 못 찾은 빈 item 을 그대로 저장해버린다. 이 미들웨어가
해당 응답을 재시도로 전환하고, 재시도가 소진되면 IgnoreRequest 로 버려
빈 행이 DB 에 들어가지 않게 한다.
"""
import logging

from scrapy.downloadermiddlewares.retry import get_retry_request
from scrapy.exceptions import IgnoreRequest

log = logging.getLogger(__name__)

# 정상 shop-info 페이지는 100KB 이상. 에러 페이지는 1~2KB 수준이라
# 본문 마커만으로 충분히 구분된다.
BLOCK_MARKERS = (b"section_error_full", b"523 Error")


def is_block_page(body: bytes) -> bool:
    return any(marker in body for marker in BLOCK_MARKERS)


class Qoo10BlockMiddleware:
    def process_request(self, request, spider):
        """모든 요청을 브라우저로 보낸다.

        2026-11 측정: 같은 시점에 plain HTTP 0/24(0%), playwright 8/8(100%).
        Qoo10 가 브라우저 없는 요청을 523 으로 돌려준다. UA·TLS cipher·쿠키 재생
        전부 효과 없었다 (차단은 요청 경로에 걸려 있다).

        요청 지점이 start_requests/parse/parse_official 등으로 흩어져 있어
        개별 meta 로 두면 새 요청이 조용히 plain 으로 나간다. 한 곳에서 건다.
        """
        request.meta.setdefault("playwright", True)
        # scrapy-playwright 기본 wait_until 은 "load" 라 모든 서브리소스를 기다린다.
        # 그런데 PLAYWRIGHT_ABORT_REQUEST 로 이미지·폰트·CSS 를 끊고 있어서 load
        # 이벤트가 떨어지지 않고 navigation timeout 이 난다 — shop 이 성공 21건 뒤
        # 전부 TimeoutError('Page.goto: ... waiting until "load"') 로 전멸했다.
        # plp 는 이 값을 직접 지정해 두어 멀쩡했다. 지정이 없을 때만 채운다.
        request.meta.setdefault("playwright_page_goto_kwargs",
                                {"wait_until": "domcontentloaded"})

    def process_response(self, request, response, spider):
        if not is_block_page(response.body):
            return response

        spider.crawler.stats.inc_value("qoo10/block_page_detected")
        retry_req = get_retry_request(
            request, spider=spider, reason="qoo10_block_page_523"
        )
        if retry_req is not None:
            return retry_req

        # 재시도 소진 — 빈 item 을 만드느니 버린다
        spider.crawler.stats.inc_value("qoo10/block_page_gave_up")
        log.warning(f"523 재시도 소진, 포기: {request.url}")
        raise IgnoreRequest("qoo10 block page, retries exhausted")
