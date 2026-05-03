from scrapy_app.items.base_item import BaseItem


class RakutenPLPItem(BaseItem):
    period: str | None = None
    category3_code: str | None = None
    ranking: int | None = None
    product_name: str | None = None
    product_price: str | None = None
    rank_point: float | None = None
    review_count: int | None = None
    seller_id: str | None = None
    seller_name: str | None = None

    company: str | None = None
    postal_code: str | None = None
    address: str | None = None
    phone: str | None = None
    fax: str | None = None
    email: str | None = None
    representative: str | None = None
    store_manager: str | None = None
    security_manager: str | None = None

    plp_url: str | None = None
    sdp_url: str | None = None

    def __init__(self, year_date: str):
        super().__init__(year_date=year_date)

    def of(
        self,
        period: str | None = None,
        category3_code: str | None = None,
        ranking: int | None = None,
        product_name: str | None = None,
        product_price: str | None = None,
        rank_point: float | None = None,
        review_count: int | None = None,
        seller_id: str | None = None,
        seller_name: str | None = None,
        company: str | None = None,
        postal_code: str | None = None,
        address: str | None = None,
        phone: str | None = None,
        fax: str | None = None,
        email: str | None = None,
        representative: str | None = None,
        store_manager: str | None = None,
        security_manager: str | None = None,
        plp_url: str | None = None,
        sdp_url: str | None = None,
    ):
        self.period = period
        self.category3_code = category3_code
        self.ranking = ranking
        self.product_name = product_name
        self.product_price = product_price
        self.rank_point = rank_point
        self.review_count = review_count
        self.seller_id = seller_id
        self.seller_name = seller_name
        self.company = company
        self.postal_code = postal_code
        self.address = address
        self.phone = phone
        self.fax = fax
        self.email = email
        self.representative = representative
        self.store_manager = store_manager
        self.security_manager = security_manager
        self.plp_url = plp_url
        self.sdp_url = sdp_url
        return self

    def to_dict(self):
        return {
            "gathered_at":    self.gathered_at,
            "year_date":      self.year_date,
            "period":         self.period,
            "category3_code": self.category3_code,
            "ranking":        self.ranking,
            "product_name":   self.product_name,
            "product_price":  self.product_price,
            "rank_point":     self.rank_point,
            "review_count":   self.review_count,
            "seller_id":      self.seller_id,
            "seller_name":    self.seller_name,
            "company":        self.company,
            "postal_code":    self.postal_code,
            "address":        self.address,
            "phone":          self.phone,
            "fax":            self.fax,
            "email":          self.email,
            "representative":   self.representative,
            "store_manager":    self.store_manager,
            "security_manager": self.security_manager,
            "plp_url":        self.plp_url,
            "sdp_url":        self.sdp_url,
        }
