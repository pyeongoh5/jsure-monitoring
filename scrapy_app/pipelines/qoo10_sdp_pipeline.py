from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.qoo10_sdp_item import Qoo10SDPItem


class Qoo10SDPPipeline:
    def __init__(self):
        self.cur = None
        self.conn = None

    def open_spider(self, spider):
        try:
            self.conn = PostgreSQLConnection().connect()
            self.cur = self.conn.cursor()
        except Exception as e:
            print('connect error', e)


    def close_spider(self, spider):
        self.conn.commit()
        self.cur.close()
        self.conn.close()

    def process_item(self, item: Qoo10SDPItem, spider):
        try:
            obj = item.to_dict()
            self.cur.execute(
                "INSERT INTO qoo10_sdp ("
                "gathered_at, "
                "year_date, "
                "company, "
                "address, "
                "mail, "
                "contact, "
                "region, "
                "url, "
                "is_official) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (obj.get("gathered_at"),
                 obj.get("year_date"),
                 obj.get("company"),
                 obj.get("address"),
                 obj.get("mail"),
                 obj.get("contact"),
                 obj.get("region"),
                 obj.get("url"),
                 obj.get("is_official"))
            )
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            spider.logger.error(f"DB 에러: {e}")
            spider.logger.error(f"item: {item.to_dict()}")
        return item