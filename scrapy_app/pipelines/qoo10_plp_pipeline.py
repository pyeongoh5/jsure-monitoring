from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_plp_item import Qoo10PLPItem


class Qoo10PLPPipeline:
    def __init__(self):
        self.cur = None
        self.conn = None
        self.counter = 0

    def open_spider(self, spider):
        self.conn = PostgreSQLConnection().connect()
        self.cur = self.conn.cursor()

    def close_spider(self, spider):
        self.conn.commit()
        self.cur.close()
        self.conn.close()

    def process_item(self, item: Qoo10PLPItem, spider):
        obj = item.to_dict()
        self.cur.execute(
            "INSERT INTO qoo10_plp ("
            "gathered_at, "
            "year_date, "
            "category1_code, "
            "category2_code, "
            "category3_code, "
            "seller, "
            "region, "
            "plp_url) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ",
            (obj.get("gathered_at"),
             obj.get("year_date"),
             obj.get("category1_code"),
             obj.get("category2_code"),
             obj.get("category3_code"),
             obj.get("seller"),
             obj.get("region"),
             obj.get("plp_url"),
             )
        )

        self.counter += 1
        if self.counter % 100 == 0:
            self.conn.commit()
        return item
