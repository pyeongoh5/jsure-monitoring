from datetime import datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def today_kst() -> str:
    """KST 기준 오늘 날짜 'YYYY-MM-DD'."""
    return datetime.now(KST).strftime("%Y-%m-%d")


class BaseItem:
    gathered_at: str = None
    year_date: str = None  # YYYY-MM-DD

    def __init__(self, year_date: str):
        self.gathered_at = today_kst()
        self.year_date = year_date
