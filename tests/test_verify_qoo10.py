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


def test_check_plp_region_missing():
    # KR 이 통째로 없다
    cur = _Cur([(100,)], [("JP", 5000, 100)])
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

    # 523 차단으로 절반이 비었다
    assert verify.check_sdp(_Cur([(1000, 500, 0)]), SINCE)[0] is False
    # 임계치 이내
    ok, detail = verify.check_sdp(_Cur([(1000, 100, 0)]), SINCE)
    assert ok is True and "10.0%" in detail
    # 비율은 괜찮지만 url 중복이 남았다
    assert verify.check_sdp(_Cur([(1000, 50, 3)]), SINCE)[0] is False
    # 0건을 0% 로 착각하지 않는다
    assert verify.check_sdp(_Cur([(0, 0, 0)]), SINCE)[0] is False
