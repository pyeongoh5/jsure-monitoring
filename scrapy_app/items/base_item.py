from datetime import datetime

class BaseItem:
    gathered_at: str = None
    year_date: str = None # YYYY-MM-DD

    def __init__(self, year_date: str):
        self.gathered_at = datetime.strftime(datetime.now(), "%Y-%m-%d")
        self.year_date = year_date