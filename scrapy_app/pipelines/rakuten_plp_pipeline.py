from scrapy_app.db.connection import PostgreSQLConnection
from scrapy_app.items.rakuten_plp_item import RakutenPLPItem


COLUMNS = (
    "gathered_at",
    "year_date",
    "period",
    "category3_code",
    "ranking",
    "product_name",
    "product_price",
    "rank_point",
    "review_count",
    "seller_id",
    "seller_name",
    "company",
    "postal_code",
    "address",
    "phone",
    "fax",
    "email",
    "representative",
    "store_manager",
    "security_manager",
    "plp_url",
    "sdp_url",
)


class RakutenPLPPipeline:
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

    def process_item(self, item, spider):
        if isinstance(item, RakutenPLPItem):
            obj = item.to_dict()
        elif isinstance(item, dict):
            obj = item
        else:
            return item

        placeholders = ", ".join(["%s"] * len(COLUMNS))
        cols = ", ".join(COLUMNS)
        self.cur.execute(
            f"INSERT INTO rakuten_plp ({cols}) VALUES ({placeholders})",
            tuple(obj.get(c) for c in COLUMNS),
        )

        self.counter += 1
        if self.counter % 100 == 0:
            self.conn.commit()
        return item
