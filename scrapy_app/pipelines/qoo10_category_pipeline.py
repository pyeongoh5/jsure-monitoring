from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_category_item import Qoo10CategoryItem

class Qoo10CategoryPipeline:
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

    def process_item(self, item: Qoo10CategoryItem, spider):
        obj = item.to_dict()
        self.cur.execute(
            "INSERT INTO qoo10_categories ("
            "gathered_at, "
            "year_date, "
            "main_category, "
            "category1_code, "
            "category1_name, "
            "category2_code, "
            "category2_name, "
            "category3_code, "
            "category3_name, "
            "url) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ",
            (obj.get("gathered_at"),
             obj.get("year_date"),
             obj.get("main_category"),
             obj.get("category1_code"),
             obj.get("category1_name"),
             obj.get("category2_code"),
             obj.get("category2_name"),
             obj.get("category3_code"),
             obj.get("category3_name"),
             obj.get("url"),
             )
        )

        return item
