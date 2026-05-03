from scrapy_app.items.base_item import BaseItem


class RakutenCategoryItem(BaseItem):
    root_code: str | None = None
    root_name: str | None = None
    category1_code: str | None = None
    category1_name: str | None = None
    category2_code: str | None = None
    category2_name: str | None = None
    category3_code: str | None = None
    category3_name: str | None = None
    url: str | None = None

    def __init__(self, year_date: str):
        super().__init__(year_date=year_date)

    def of(
        self,
        root_code: str | None = None,
        root_name: str | None = None,
        category1_code: str | None = None,
        category1_name: str | None = None,
        category2_code: str | None = None,
        category2_name: str | None = None,
        category3_code: str | None = None,
        category3_name: str | None = None,
        url: str | None = None,
    ):
        self.root_code = root_code
        self.root_name = root_name
        self.category1_code = category1_code
        self.category1_name = category1_name
        self.category2_code = category2_code
        self.category2_name = category2_name
        self.category3_code = category3_code
        self.category3_name = category3_name
        self.url = url
        return self

    def to_dict(self):
        return {
            "gathered_at": self.gathered_at,
            "year_date": self.year_date,
            "root_code": self.root_code,
            "root_name": self.root_name,
            "category1_code": self.category1_code,
            "category1_name": self.category1_name,
            "category2_code": self.category2_code,
            "category2_name": self.category2_name,
            "category3_code": self.category3_code,
            "category3_name": self.category3_name,
            "url": self.url,
        }
