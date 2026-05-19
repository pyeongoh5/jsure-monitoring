from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_shop_item import Qoo10ShopItem


class Qoo10ShopPipeline:
    def __init__(self):
        self.cur = None
        self.conn = None

    def open_spider(self, spider):
        try:
            self.conn = PostgreSQLConnection().connect()
            self.cur = self.conn.cursor()
        except Exception as e:
            print("connect error", e)

    def close_spider(self, spider):
        self.conn.commit()
        self.cur.close()
        self.conn.close()

    def process_item(self, item: Qoo10ShopItem, spider):
        try:
            obj = item.to_dict()
            self.cur.execute(
                "INSERT INTO qoo10_shop ("
                "gathered_at, "
                "year_date, "
                "seller, "
                "shop_url, "
                "follower_cnt) "
                "VALUES (%s, %s, %s, %s, %s)",
                (
                    obj.get("gathered_at"),
                    obj.get("year_date"),
                    obj.get("seller"),
                    obj.get("shop_url"),
                    obj.get("follower_cnt"),
                ),
            )
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            spider.logger.error(f"DB 에러: {e}")
            spider.logger.error(f"item: {item.to_dict()}")
        return item
