from scrapy_app.items.base_item import BaseItem


class Qoo10ShopItem(BaseItem):
    seller: str | None = None
    shop_url: str | None = None
    follower_cnt: int | None = None

    def __init__(self, year_date: str):
        super().__init__(year_date=year_date)

    def of(
        self,
        seller: str | None = None,
        shop_url: str | None = None,
        follower_cnt: int | None = None,
    ):
        self.seller = seller
        self.shop_url = shop_url
        self.follower_cnt = follower_cnt
        return self

    def to_dict(self):
        return {
            "gathered_at": self.gathered_at,
            "year_date": self.year_date,
            "seller": self.seller,
            "shop_url": self.shop_url,
            "follower_cnt": self.follower_cnt,
        }
