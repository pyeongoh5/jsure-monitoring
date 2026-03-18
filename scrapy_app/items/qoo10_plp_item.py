from scrapy_app.items.base_item import BaseItem


class Qoo10PLPItem(BaseItem):
    category1_code: str | None = None
    category2_code: str | None = None
    category3_code: str | None = None
    seller: str | None = None
    plp_url: str | None = None
    region: str | None = None

    def __init__(self, year_date: str):
        super().__init__(year_date=year_date)

    def of(self,
           category1_code: str | None,
           category2_code: str | None,
           category3_code: str | None,
           seller: str | None,
           plp_url: str | None,
           region: str | None = None
        ):
        self.category1_code = category1_code
        self.category2_code = category2_code
        self.category3_code = category3_code
        self.seller = seller
        self.plp_url = plp_url
        self.region = region
        return self

    def to_dict(self):
        return {
            "gathered_at": self.gathered_at,
            "year_date": self.year_date,
            "category1_code": self.category1_code,
            "category2_code": self.category2_code,
            "category3_code": self.category3_code,
            "seller": self.seller,
            "plp_url": self.plp_url,
            "region": self.region
        }