from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.q10_plp_item import Q10PLPItem


class Q10PLPPipeline:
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

    def process_item(self, item: Q10PLPItem, spider):
        obj = item.to_dict()
        self.cur.execute(
            "INSERT INTO q10_plp ("
            "gathered_at, "
            "year_date, "
            "category1_code, "
            "category2_code, "
            "category3_code, "
            "seller, "
            "plp_url) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ",
            (obj.get("gathered_at"),
             obj.get("year_date"),
             obj.get("category1_code"),
             obj.get("category2_code"),
             obj.get("category3_code"),
             obj.get("seller"),
             obj.get("plp_url"),
             )
        )
        print("process_item:", obj.get("seller"))
        return item
