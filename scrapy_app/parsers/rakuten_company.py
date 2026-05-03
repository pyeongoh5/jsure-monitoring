"""라쿠텐 회사정보(info.html) 텍스트 파서.

검증된 키 마커 기반 추출기. `〒` 를 앵커로 잡고 회사명/주소/연락처/이메일 등 추출.
"""

import re

from parsel import Selector

EMAIL_RE  = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE  = re.compile(r"TEL[:：]\s*([\d\-+()]+)")
FAX_RE    = re.compile(r"FAX[:：]\s*([\d\-+()]+)")
POSTAL_RE = re.compile(r"〒\s*(\d{3})-?(\d{4})")

LABEL_RES = {
    "representative":   re.compile(r"代表者[:：]\s*(.+?)\s*$", re.MULTILINE),
    "store_manager":    re.compile(r"店舗運営責任者[:：]\s*(.+?)\s*$", re.MULTILINE),
    "security_manager": re.compile(r"店舗セキュリティ責任者[:：]\s*(.+?)\s*$", re.MULTILINE),
}

NON_COMPANY_PREFIXES = (
    "〒", "TEL", "FAX",
    "代表者", "店舗運営責任者", "店舗セキュリティ責任者",
    "購入履歴", "Email", "E-mail", "メール",
)


def _dedupe_repeated(s: str) -> str:
    """'A A' 처럼 같은 문자열이 공백으로 두 번 붙어있으면 한 번으로 축약."""
    s = s.strip()
    half = len(s) // 2
    if len(s) % 2 == 1 and s[half] == " " and s[:half] == s[half + 1:]:
        return s[:half]
    return s


def html_to_text(response_or_html) -> str:
    """body 안 모든 ::text 를 줄바꿈으로 join."""
    if hasattr(response_or_html, "css"):
        sel = response_or_html
    else:
        sel = Selector(text=response_or_html)
    chunks = sel.css("body *::text").getall()
    return "\n".join(c.strip() for c in chunks if c.strip())


def parse_company_info(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    postal_idx = next((i for i, ln in enumerate(lines) if ln.startswith("〒")), None)

    company = None
    if postal_idx is not None:
        for i in range(postal_idx - 1, -1, -1):
            ln = lines[i]
            if (
                not ln.startswith(NON_COMPANY_PREFIXES)
                and not ln.startswith(("<!--", "//", "/*", "function", "var ", "●"))
                and ln not in ("会社概要",)
                and len(ln) > 1
            ):
                company = ln
                break

    postal_code, address = None, None
    if postal_idx is not None:
        ln = lines[postal_idx]
        pm = POSTAL_RE.search(ln)
        if pm:
            postal_code = f"{pm.group(1)}-{pm.group(2)}"
            address = _dedupe_repeated(ln[pm.end():])

    full = "\n".join(lines)
    pm = PHONE_RE.search(full)
    fm = FAX_RE.search(full)
    em = EMAIL_RE.search(full)

    fields = {
        key: (m.group(1).strip() if (m := regex.search(full)) else None)
        for key, regex in LABEL_RES.items()
    }

    return {
        "company":          company,
        "postal_code":      postal_code,
        "address":          address,
        "phone":            pm.group(1) if pm else None,
        "fax":              fm.group(1) if fm else None,
        "email":            em.group(0) if em else None,
        "representative":   fields["representative"],
        "store_manager":    fields["store_manager"],
        "security_manager": fields["security_manager"],
    }
