# rakuten plp 페이지 크롤링 스펙문서

# 크롤링 타겟 url

rakuten_categories Table의 category3_code 컬럼 값을 사용해서 https://ranking.rakuten.co.jp/daily/{category3_code}/ 형식 url을 만들어서 사용

# 수집 Item

#rnkRankingMain 엘리먼트 하위의 rnkRanking_top3box엘리먼트와 rnkRanking_after4box 엘리먼트가 수집 대상 Item
아래는 컬럼 이름과 수집방법 페어 (컬럼이름 => 수집방법)
ranking => rnkRanking_rankIcon > img 태그의 alt값에서 숫자만 추출
product_name => rnkRanking_itemName > font의 텍스트 값
product_price => rnkRanking_price > font의 텍스트 값
rank_point => rnkRanking_starBox 엘리먼트 하위에 첫번째 엘리먼트부터 class name이 {rnkRanking_starON, rnkRanking_starHALF, rnkRanking_starOFF} 중 하나의 값으로 이루어져 있으며 예시는 아래와 같음, 그리고 이어지는 두번재 div에서 review_count 추출
- rnkRanking_starON: +1점
- rnkRanking_starHALF: +0.5점
- rnkRanking_starOFF: 가산 없음
```html
<div class="rnkRanking_starBox">
    <div class="rnkRanking_starON"></div> // -> rank_point +1
    <div class="rnkRanking_starON"></div> // -> rank_point +1
    <div class="rnkRanking_starON"></div> // -> rank_point +1
    <div class="rnkRanking_starHALF"></div> // -> rank_point +0.5
    <div class="rnkRanking_starOFF"></div> // -> rank_point +0
    <div class="rnkRanking_starTgif"><img src="https://r.r10s.jp/com/img/home/t.gif" width="5" height="1" alt=""></div>
    <div><a href="https://review.rakuten.co.jp/item/1/238071_10001164/1.1/"><font dir="auto" style="vertical-align: inherit;"><font dir="auto" style="vertical-align: inherit;">리뷰(11건)</font></font></a></div> // -> 여기서 11 이라는 숫자를 추출
</div>
```
위 예시에서 rank_point는 3.5, review_count는 11
seller => rnkRanking_shop > a 엘리먼트의 href에서 https://www.rakuten.co.jp/{seller}/ 와 같이 구성된 값이서 seller 추출

추출한 seller값을 사용해서 https://www.rakuten.co.jp/{seller}/info.html?l-id=shoptop_shopmenu_company url 이동
아래 로직을 사용해서 추출
```python
import re                                                                                                                                                 

  # ── 정규식 ─────────────────────────────────────────────────                                                                                             
  EMAIL_RE  = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
  PHONE_RE  = re.compile(r"TEL[:：]\s*([\d\-+()]+)")                                                                                                        
  FAX_RE    = re.compile(r"FAX[:：]\s*([\d\-+()]+)")                                                                                                        
  POSTAL_RE = re.compile(r"〒\s*(\d{3})-?(\d{4})")                                                                                                          
                                                                                                                                                            
  # 라벨:값 (한 줄짜리 값)                                                                                                                                  
  LABEL_RES = {                                                                                                                                             
      "representative": re.compile(r"代表者[:：]\s*(.+?)\s*$", re.MULTILINE),                                                                               
      "operations":     re.compile(r"店舗運営責任者[:：]\s*(.+?)\s*$", re.MULTILINE),                                                                       
      "security":       re.compile(r"店舗セキュリティ責任者[:：]\s*(.+?)\s*$", re.MULTILINE),
  }                                                                                                                                                         
                                                                                                                                                          
  # 회사명 후보에서 제외할 prefix                                                                                                                           
  NON_COMPANY_PREFIXES = (                                                                                                                                
      "〒", "TEL", "FAX",                                                                                                                                   
      "代表者", "店舗運営責任者", "店舗セキュリティ責任者",                                                                                               
      "購入履歴", "Email", "E-mail", "メール",                                                                                                              
  )                                                                                                                                                       
                                                                                                                                                            
                                                                                                                                                          
  # ── 헬퍼 ──────────────────────────────────────────────────                                                                                              
  def _dedupe_repeated(s: str) -> str:                                                                                                                    
      """'A A' 처럼 같은 문자열이 공백으로 두 번 붙어있으면 한 번으로 축약."""                                                                              
      s = s.strip()                                                                                                                                         
      half = len(s) // 2                                                                                                                                    
      if len(s) % 2 == 1 and s[half] == " " and s[:half] == s[half + 1:]:                                                                                   
          return s[:half]                                                                                                                                   
      return s
                                                                                                                                                            
                                                                                                                                                          
  def html_to_text(response_or_html) -> str:                                                                                                                
      """body 안 모든 ::text 를 줄바꿈으로 join."""                                                                                                       
      from parsel import Selector                                                                                                                           
      if hasattr(response_or_html, "css"):                                                                                                                  
          sel = response_or_html                                                                                                                            
      else:                                                                                                                                                 
          sel = Selector(text=response_or_html)                                                                                                           
      chunks = sel.css("body *::text").getall()                                                                                                             
      return "\n".join(c.strip() for c in chunks if c.strip())                                                                                            
                                                                                                                                                            
                                                                                                                                                            
  # ── 메인 추출기 ───────────────────────────────────────────                                                                                              
  def parse_company_info(text: str) -> dict:                                                                                                                
      lines = [ln.strip() for ln in text.splitlines() if ln.strip()]                                                                                      

      # 〒 라인 위치 — 모든 추출의 앵커                                                                                                                     
      postal_idx = next((i for i, ln in enumerate(lines) if ln.startswith("〒")), None)
                                                                                                                                                            
      # 1) 회사명: 〒 직전부터 위로 거슬러 올라가며 첫 의미있는 라인                                                                                        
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
                                                                                                                                                            
      # 2) 우편번호 + 주소 (〒 라인 한 줄로 모두 처리)                                                                                                      
      postal_code, address = None, None                                                                                                                     
      if postal_idx is not None:                                                                                                                            
          ln = lines[postal_idx]                                                                                                                          
          pm = POSTAL_RE.search(ln)                                                                                                                         
          if pm:
              postal_code = f"{pm.group(1)}-{pm.group(2)}"                                                                                                  
              address = _dedupe_repeated(ln[pm.end():])                                                                                                   
                                                                                                                                                            
      # 3) 전체 텍스트 기반 정규식 추출                                                                                                                     
      full = "\n".join(lines)                                                                                                                               
                                                                                                                                                            
      pm = PHONE_RE.search(full)                                                                                                                            
      fm = FAX_RE.search(full)
      em = EMAIL_RE.search(full)                                                                                                                            
                                                                                                                                                          
      fields = {key: (m.group(1).strip() if (m := regex.search(full)) else None)                                                                            
                for key, regex in LABEL_RES.items()}
                                                                                                                                                            
      return {                                                                                                                                            
          "company":        company,                                                                                                                        
          "postal_code":    postal_code,                                                                                                                  
          "address":        address,
          "phone":          pm.group(1) if pm else None,
          "fax":            fm.group(1) if fm else None,                                                                                                    
          "email":          em.group(0) if em else None,
          "representative": fields["representative"],                                                                                                       
          "operations":     fields["operations"],                                                                                                           
          "security":       fields["security"],
      }                                                   
```

# Table

해당 plp 에서 수집하는 데이터들을 저장하는 Table 생성 쿼리

# 수집기 구성

spider, item과 db에 저장하기 위한 pipeline 필요


