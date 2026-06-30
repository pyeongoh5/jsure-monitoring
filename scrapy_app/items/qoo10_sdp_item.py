from scrapy_app.items.base_item import BaseItem


class Qoo10SDPItem(BaseItem):
    company: str | None = None
    address: str | None = None
    mail: str | None = None
    contact: str | None = None
    url: str | None = None
    region: str | None = None
    is_official: bool | None = None

    def __init__(self, year_date: str):
        super().__init__(year_date=year_date)

    def of(self,
            company: str | None = None,
            address: str | None = None,
            mail: str | None = None,
            contact: str | None = None,
            url: str | None = None,
            region: str | None = None,
            is_official: bool | None = None,
        ):
        self.company = company
        self.address = address
        self.mail = mail
        self.contact = contact
        self.url = url
        self.region = region
        self.is_official = is_official
        return self

    def to_dict(self):
        return {
            "gathered_at": self.gathered_at,
            "year_date": self.year_date,
            "company": self.company,
            "address": self.address,
            "mail": self.mail,
            "contact": self.contact,
            "url": self.url,
            "region": self.region,
            "is_official": self.is_official,
        }
