import importlib.util
import pathlib

import pytest

spec = importlib.util.spec_from_file_location(
    "verify_qoo10", pathlib.Path(__file__).parents[1] / "scripts" / "verify_qoo10.py"
)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)

SINCE = "2026-10-26"


class _Cur:
    """execute() 순서대로 rows 를 돌려주는 가짜 커서."""

    def __init__(self, *results):
        self.results = list(results)

    def execute(self, sql, params=None):
        self.current = self.results.pop(0)

    def fetchone(self):
        return self.current[0]

    def fetchall(self):
        return self.current


@pytest.mark.parametrize("rows,ok", [(0, False), (1, True)])
def test_check_category(rows, ok):
    assert verify.check_category(_Cur([(rows,)]), SINCE)[0] is ok


def test_check_shop_all_null_is_a_failure(monkeypatch):
    """errback 이 남긴 NULL 행이 '수집됨' 으로 통과하면 안 된다.
    실측: 1,013행 중 992행 NULL (성공 21건)."""
    monkeypatch.setenv("QOO10_SHOP_MAX_NULL_PCT", "20")
    cur = _Cur([(13262,)], [(13262, 13262, 12992)])
    assert verify.check_shop(cur, SINCE)[0] is False

    # 정상: 커버리지 충분하고 NULL 적고 중복 없음
    cur = _Cur([(13262,)], [(13259, 13259, 500)])
    ok, detail = verify.check_shop(cur, SINCE)
    assert ok is True, detail

    # 커버리지 미달
    cur = _Cur([(13262,)], [(1013, 1013, 20)])
    assert verify.check_shop(cur, SINCE)[0] is False

    # 같은 셀러가 두 행 — 행 기준으로는 100% 를 넘겨 통과해버린다
    cur = _Cur([(14791,)], [(14791, 15072, 579)])
    assert verify.check_shop(cur, SINCE)[0] is False


def test_check_plp_region_missing():
    # KR 이 통째로 없다 — 행 0 은 region 무관하게 실패
    cur = _Cur([(100,)], [("JP", 5000, 100)])
    assert verify.check_plp(cur, SINCE)[0] is False


def test_check_plp_kr_low_coverage_is_not_a_failure(monkeypatch):
    """KR 은 한국발송 상품이 없는 카테고리가 많아 커버리지 상한이 낮다.
    실측: 카테고리 300002268 이 JP 88개 / KR 0개."""
    monkeypatch.setenv("QOO10_PLP_MIN_CAT_PCT", "90")
    cur = _Cur([(1551,)], [("JP", 1555793, 1544), ("KR", 350200, 838)])
    ok, detail = verify.check_plp(cur, SINCE)
    assert ok is True, detail
    assert "54.0%" in detail


def test_check_plp_jp_low_coverage_still_fails(monkeypatch):
    monkeypatch.setenv("QOO10_PLP_MIN_CAT_PCT", "90")
    cur = _Cur([(1551,)], [("JP", 500000, 800), ("KR", 350200, 838)])
    assert verify.check_plp(cur, SINCE)[0] is False


def test_check_plp_coverage_below_threshold(monkeypatch):
    monkeypatch.setenv("QOO10_PLP_MIN_CAT_PCT", "90")
    # 타임아웃으로 카테고리 89개만 돌았다 → 행 수는 많아도 실패
    cur = _Cur([(100,)], [("JP", 5000, 89), ("KR", 5000, 100)])
    assert verify.check_plp(cur, SINCE)[0] is False

    cur = _Cur([(100,)], [("JP", 5000, 90), ("KR", 5000, 100)])
    assert verify.check_plp(cur, SINCE)[0] is True


def test_check_sdp(monkeypatch):
    monkeypatch.setenv("QOO10_SDP_MAX_NULL_PCT", "10")
    monkeypatch.setenv("QOO10_SDP_MIN_COVER_PCT", "95")
    # 각 커서: [PLP 셀러 수], [(total, nulls, dups)]
    def cur(total, nulls, dups, expected=1000):
        return _Cur([(expected,)], [(total, nulls, dups)])

    # 523 차단으로 절반이 비었다
    assert verify.check_sdp(cur(1000, 500, 0), SINCE)[0] is False
    # 깨끗하고 충분히 긁었다
    ok, detail = verify.check_sdp(cur(1000, 100, 0), SINCE)
    assert ok is True and "10.0%" in detail
    # 비율은 괜찮지만 url 중복이 남았다
    assert verify.check_sdp(cur(1000, 50, 3), SINCE)[0] is False
    # 0건을 0% 로 착각하지 않는다
    assert verify.check_sdp(cur(0, 0, 0), SINCE)[0] is False
    # 깨끗하지만 덜 긁었다 — 실제로 났던 오탐 (6812/7619 = 89.4%)
    ok, detail = verify.check_sdp(cur(6812, 2, 0, expected=7619), SINCE)
    assert ok is False, detail
    assert "89.4%" in detail
