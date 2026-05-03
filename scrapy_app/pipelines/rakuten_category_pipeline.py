from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.rakuten_category_item import RakutenCategoryItem


COLUMNS = (
    "gathered_at",
    "year_date",
    "root_code",
    "root_name",
    "category1_code",
    "category1_name",
    "category2_code",
    "category2_name",
    "category3_code",
    "category3_name",
    "url",
)


class RakutenCategoryPipeline:
    def __init__(self):
        self.cur = None
        self.conn = None

    def open_spider(self, spider):
        self.conn = PostgreSQLConnection().connect()
        self.cur = self.conn.cursor()

    def close_spider(self, spider):
        self.conn.commit()
        self.cur.close()
        self.conn.close()

    def process_item(self, item, spider):
        if isinstance(item, RakutenCategoryItem):
            obj = item.to_dict()
        elif isinstance(item, dict):
            obj = item
        else:
            return item

        placeholders = ", ".join(["%s"] * len(COLUMNS))
        cols = ", ".join(COLUMNS)
        self.cur.execute(
            f"INSERT INTO rakuten_categories ({cols}) VALUES ({placeholders})",
            tuple(obj.get(c) for c in COLUMNS),
        )
        return item
