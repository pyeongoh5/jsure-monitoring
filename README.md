# jsure-monitoring

Qoo10 / Rakuten 카테고리 · 상품 정보 수집기 (Scrapy 기반).

## Pre-requirements
- Docker / Docker Desktop
- Python 3.11+

## Execution

### Docker Compose
기본 `up` 은 **`db` 서비스만** 띄웁니다. 모든 스파이더는 프로파일(`qoo10` / `rakuten`)로 분리되어 있어 필요한 것만 명시적으로 실행합니다.

```bash
# 1) Postgres 만 백그라운드로 기동
docker compose up -d --build db

# 2) Qoo10 스파이더 (개별 실행)
docker compose --profile qoo10 up --build scrapy_category
docker compose --profile qoo10 up --build scrapy_plp-0
docker compose --profile qoo10 up --build scrapy_plp-1
docker compose --profile qoo10 up --build scrapy_plp-2
docker compose --profile qoo10 up --build scrapy_sdp
docker compose --profile qoo10 up --build scrapy_qoo10_shop

# 3) Rakuten 카테고리 수집
docker compose --profile rakuten up --build scrapy_rakuten_category

# 4) Rakuten PLP(일간 랭킹) + Seller info 수집
docker compose --profile rakuten-plp up --build scrapy_rakuten_plp

# 5) Rakuten Rate Limit 측정 (별도 프로파일 — 다른 수집과 동시 기동되지 않음)
docker compose --profile rakuten-rate-limit up --build scrapy_rakuten_rate_limit
```

> `--profile` 미지정 시 스파이더 서비스는 정의만 되어 있고 기동되지 않습니다.

### 전체 자동화 (수집 → CSV → 메일)

`./run_qoo10.sh` 한 번으로 Qoo10 체인 전체를 돌리고, 통합 조회 결과를 CSV로 뽑아 메일로 보냅니다.

```bash
./run_qoo10.sh              # 전체 실행 후 메일 발송
./run_qoo10.sh --dry-run    # 메일 없이 CSV 까지만 (설정 확인용)
```

순서: `category` → `plp`(JP 3병렬 → KR 3병렬) → `sdp` → `shop` → `scripts/report_qoo10.py`.
중간에 하나라도 실패하면 즉시 중단되고 메일은 나가지 않습니다.

메일 설정은 레포 루트 `.env` (gitignore 됨):

```bash
GMAIL_USER=you@gmail.com
GMAIL_APP_PASSWORD=xxxxxxxxxxxxxxxx   # Google 계정 → 보안 → 앱 비밀번호 (일반 비번 아님)
MAIL_TO=a@example.com,b@example.com
DATABASE_URL=postgresql://scrapyuser:scrapypass@localhost:5432/scrapydb  # 생략 시 이 값
```

CSV는 `qoo10_report_YYYY-MM-DD.csv` 로 저장되며 `utf-8-sig` 로 써서 Excel에서 바로 열립니다
(아래 pgAdmin 인코딩 수동 작업 불필요).

### 로컬 실행 (Scrapy CLI)
```bash
# Qoo10
scrapy crawl qoo10_category_spider
scrapy crawl qoo10_plp_spider                          # process_id=0, region=JP
scrapy crawl qoo10_plp_spider -a process_id=1 -a region=KR
scrapy crawl qoo10_sdp_spider
scrapy crawl qoo10_shop_spider

# Rakuten
scrapy crawl rakuten_category
scrapy crawl rakuten_plp
scrapy crawl rakuten_rate_limit
```

---

## 데이터베이스 테이블

PostgreSQL 기준. 신규 환경에서는 아래 SQL을 모두 실행해 테이블을 생성합니다.

### Qoo10

#### `qoo10_categories`
```sql
CREATE TABLE qoo10_categories (
    id              SERIAL PRIMARY KEY,
    gathered_at     DATE,
    year_date       DATE,
    category1_code  VARCHAR,
    category1_name  VARCHAR,
    category2_code  VARCHAR,
    category2_name  VARCHAR,
    category3_code  VARCHAR,
    category3_name  VARCHAR,
    url             TEXT
);
```

#### `qoo10_plp`
```sql
CREATE TABLE qoo10_plp (
    id              SERIAL PRIMARY KEY,
    gathered_at     DATE,
    year_date       DATE,
    category1_code  VARCHAR,
    category2_code  VARCHAR,
    category3_code  VARCHAR,
    seller          VARCHAR,
    region          VARCHAR,
    plp_url         TEXT
);
```

#### `qoo10_sdp`
```sql
CREATE TABLE qoo10_sdp (
    id              SERIAL PRIMARY KEY,
    gathered_at     DATE,
    year_date       DATE,
    company         VARCHAR,
    address         TEXT,
    mail            VARCHAR,
    contact         VARCHAR,
    region          VARCHAR,
    url             TEXT,
    is_official     BOOL              -- 공식점포 여부 (shop top 페이지의 .official 또는 .item 안 '公式')
);
```

**기존 테이블 마이그레이션** (`is_official` 컬럼 추가)
```sql
ALTER TABLE qoo10_sdp ADD COLUMN IF NOT EXISTS is_official BOOLEAN;
```

#### `qoo10_shop`
```sql
CREATE TABLE qoo10_shop (
    id            SERIAL PRIMARY KEY,
    gathered_at   DATE,
    year_date     DATE,
    seller        VARCHAR,
    shop_url      TEXT,
    follower_cnt  INTEGER          -- 수집 실패 시 NULL
);
```

`qoo10_plp` 최신 `year_date` 의 distinct seller 를 입력으로, 각 셀러의
shop top 페이지에서 follower 수를 수집해 한 행씩 저장합니다.

### `qoo10_sdp` 재수집 (523 차단 대응)

Qoo10 은 과부하/차단 시 Akamai 에러 페이지를 **HTTP 200 으로** 내려줍니다.

```html
<div class="section_error_full"><strong>エラーが発生しました</strong> ... 523 Error</div>
```

상태코드가 200이라 Scrapy 재시도가 걸리지 않고, 셀렉터가 아무것도 못 찾은
빈 item 이 그대로 저장돼 **`company` 가 NULL 인 행**이 쌓입니다. 2026-06-13 배치는
80%, 2026-09-06 배치는 63% 가 이렇게 유실됐습니다.

대응은 세 가지입니다.

1. `middlewares/qoo10_block_middleware.py` — 본문에 `523 Error` / `section_error_full`
   이 있으면 200이어도 재시도로 전환, 재시도 소진 시 `IgnoreRequest` 로 버립니다.
2. 스파이더의 `custom_settings` 튜닝 — `DOWNLOAD_DELAY=1.0`,
   `CONCURRENT_REQUESTS_PER_DOMAIN=2`, AUTOTHROTTLE 활성화.
   **이 3개가 튜닝 노브입니다.** 여전히 막히면 delay 를 올리고 PER_DOMAIN 을 내리세요.
3. `parse()` 에서 `.slr_info` 가 없으면 item 을 emit 하지 않습니다 (빈 행 방지).

이미 NULL 로 저장된 행은 재수집 모드로 메웁니다.

```bash
scrapy crawl qoo10_sdp_spider                    # 전체 수집 (mode=all)
scrapy crawl qoo10_sdp_spider -a mode=missing    # 실패분만 재수집
```

`mode=missing` 대상:
- 최신 `qoo10_sdp` 배치에서 `company IS NULL` 인 셀러
- 최신 `qoo10_plp` 에는 있는데 `qoo10_sdp` 행 자체가 없는 셀러

재수집 행은 새 날짜가 아니라 **대상 배치의 `year_date` 로 저장**되고 (배치가 갈라지면
통합 조회의 `MAX(year_date)` 가 깨지므로), 크롤 종료 시 같은 seller 의 낡은 NULL 행을
삭제합니다. 따라서 몇 번을 돌려도 중복이 생기지 않습니다.

`./run_qoo10.sh` 는 sdp 수집 직후 이 재수집 패스를 한 번 자동으로 실행합니다.

### Rakuten

#### `rakuten_categories`
`scrapy_app/items/rakuten_category_item.py` 의 `RakutenCategoryItem` 포맷에 대응합니다. `qoo10_categories` 와 동일한 3-레벨 평면 구조입니다.

```sql
CREATE TABLE rakuten_categories (
    id              SERIAL PRIMARY KEY,
    gathered_at     DATE,
    year_date       DATE,
    root_code       VARCHAR,            -- 수집 시작 root (예: 100939, 100987)
    root_name       VARCHAR,            -- root 카테고리명 (예: '화장품', '건강기능식품')
    category1_code  VARCHAR,
    category1_name  VARCHAR,
    category2_code  VARCHAR,
    category2_name  VARCHAR,
    category3_code  VARCHAR,             -- leaf 가 없는 카테고리 트리에서는 NULL
    category3_name  VARCHAR,
    url             TEXT
);

-- 동일 일자 중복 수집 방지가 필요하다면 (NULL 허용):
CREATE UNIQUE INDEX rakuten_categories_uniq
    ON rakuten_categories (year_date, root_code, category1_code, category2_code, category3_code)
    NULLS NOT DISTINCT;
```

**기존 테이블 마이그레이션** (`root_code` / `root_name` 컬럼 추가)
```sql
ALTER TABLE rakuten_categories ADD COLUMN IF NOT EXISTS root_code VARCHAR;
ALTER TABLE rakuten_categories ADD COLUMN IF NOT EXISTS root_name VARCHAR;
-- 기존 데이터가 모두 화장품 root 였다면:
UPDATE rakuten_categories
   SET root_code = '100939', root_name = '화장품'
 WHERE root_code IS NULL;
```

#### `rakuten_plp`
`scrapy_app/items/rakuten_plp_item.py` 의 `RakutenPLPItem` 포맷에 대응합니다. PLP 랭킹 데이터(상품/별점/리뷰/seller)와 seller 회사정보(parse_company_info 결과)가 한 행에 평탄화돼 들어갑니다.

```sql
CREATE TABLE rakuten_plp (
    id              SERIAL PRIMARY KEY,
    gathered_at     DATE,
    year_date       DATE,
    period          VARCHAR,             -- 'daily' | 'weekly'
    category3_code  VARCHAR,
    ranking         INTEGER,
    product_name    TEXT,
    product_price   VARCHAR,
    rank_point      NUMERIC(2,1),
    review_count    INTEGER,
    seller_id       VARCHAR,           -- URL slug (info.html 의 path)
    seller_name     VARCHAR,           -- rnkRanking_shop 의 표시 텍스트
    company         TEXT,
    postal_code     VARCHAR,
    address         TEXT,
    phone           VARCHAR,
    fax             VARCHAR,
    email           VARCHAR,
    representative   VARCHAR,
    store_manager    VARCHAR,
    security_manager VARCHAR,
    plp_url          TEXT,
    sdp_url          TEXT
);

-- (옵션) 동일 일자/주기/카테고리/순위 중복 방지가 필요하다면:
CREATE UNIQUE INDEX rakuten_plp_uniq
    ON rakuten_plp (year_date, period, category3_code, ranking, seller_id);
```

**기존 테이블 마이그레이션** (`period` 컬럼 추가 + 기존 데이터 모두 `daily` 로 채움)
```sql
ALTER TABLE rakuten_plp ADD COLUMN IF NOT EXISTS period VARCHAR;
UPDATE rakuten_plp SET period = 'daily' WHERE period IS NULL;
-- 이후 NULL 방지를 원하면:
ALTER TABLE rakuten_plp ALTER COLUMN period SET NOT NULL;
ALTER TABLE rakuten_plp ALTER COLUMN period SET DEFAULT 'daily';
```

**`seller` → `seller_id` 리네임 + `seller_name` 추가 마이그레이션**
```sql
-- 1) 기존 seller 컬럼을 seller_id 로 리네임
ALTER TABLE rakuten_plp RENAME COLUMN seller TO seller_id;
-- 2) seller_name 컬럼 신규 추가
ALTER TABLE rakuten_plp ADD COLUMN IF NOT EXISTS seller_name VARCHAR;
```


---

## 스파이더 개요

| 스파이더 | 역할 | 출력 |
|---|---|---|
| `qoo10_category_spider` | Qoo10 ビューティー・コスメ 카테고리 트리 | DB: `qoo10_categories` |
| `qoo10_plp_spider` | Qoo10 PLP(상품 목록) 수집 | DB: `qoo10_plp` |
| `qoo10_sdp_spider` | Qoo10 SDP(판매자 상세) 수집 | DB: `qoo10_sdp` |
| `qoo10_shop_spider` | Qoo10 shop top 페이지 follower 수 수집 | DB: `qoo10_shop` |
| `rakuten_category` | Rakuten 화장품 카테고리 트리 (3 레벨) | DB: `rakuten_categories`, `rakuten_categories.csv/json` |
| `rakuten_plp` | Rakuten 일간 랭킹 PLP + seller 회사정보 보강 (페이지네이션 자동 추적) | DB: `rakuten_plp`, `rakuten_plp.csv/json` |
| `rakuten_rate_limit` | Rakuten Rate Limit 측정 (Decodo 프록시) | `rakuten_results.csv`, `rakuten_rate_limit_report.json` |

### Rakuten 프록시
Rakuten 스파이더는 Decodo 유료 프록시(`gate.decodo.com:10001`)를 `RakutenProxyMiddleware` 를 통해 사용합니다. 자격증명은 `scrapy_app/spiders/rakuten_rate_limit_spider.py` 상단 상수에 정의되어 있습니다.

### `rakuten_category` 옵션
```bash
scrapy crawl rakuten_category -a root_code=100939
```
- `root_code` (default `100939`, 화장품): 시작 카테고리 코드. 이 코드의 하위가 category1 이 됩니다.
- 트리는 root → category1 → category2 → category3 순으로 고정 3 레벨 탐색하며, leaf(category3) 단위로 한 행씩 emit 합니다.

### `rakuten_plp` 흐름
`rakuten_categories` 의 가장 최근 `year_date` 의 distinct `category3_code` 들을 입력으로 사용 → 카테고리 페이지 + 페이지네이션 전체 순회 → 각 ranking entry 의 seller 의 `info.html` 까지 따라가서 회사정보 병합 후 한 행으로 저장.

- 사전 조건: `rakuten_category` 가 한 번 돌아 `rakuten_categories` 가 채워져 있어야 함
- 같은 seller 가 반복 등장하면 in-memory 캐시 + pending 큐로 SDP 요청 1회만 발생 (중복 요청 방지)
- 페이지네이션: `.pager .pageDisp.current + a` 의 href 로 다음 페이지 따라감

### `rakuten_plp` 옵션
```bash
scrapy crawl rakuten_plp                              # period=daily, DB 의 모든 카테고리
scrapy crawl rakuten_plp -a period=weekly             # 주간 랭킹
scrapy crawl rakuten_plp -a categories=204202         # 단일 카테고리만 (테스트)
scrapy crawl rakuten_plp -a categories=204202,210450 -a period=weekly
```
- `period`: `daily` | `weekly` (default `daily`). URL `https://ranking.rakuten.co.jp/{period}/{code}/` 의 path 구성
- `categories`: 콤마구분 `category3_code` 강제 지정. 지정 시 DB 조회 스킵

### 통합 조회 쿼리
#### Qoo10
```sql
WITH sdp AS (                                                                                            
      SELECT                                                                                             
          s.*,                                                                                           
          split_part(                                                                                      
              regexp_replace(s.url, '/$', ''),
              '/',                                                                                         
              regexp_count(regexp_replace(s.url, '/$', ''), '/') + 1
          ) AS seller,                                                                                     
          'https://www.qoo10.jp/shop/'
              || split_part(                                                                               
                     regexp_replace(s.url, '/$', ''),       
                     '/',                                                                                
                     regexp_count(regexp_replace(s.url, '/$', ''), '/') + 1                                
                 )
              || '/' AS shop_url                                                                           
        FROM qoo10_sdp s                                    
       WHERE s.year_date = (SELECT MAX(year_date) FROM qoo10_sdp)                                        
  ),                                                                                                       
  shop AS (
      SELECT DISTINCT ON (seller)                                                                          
             seller, follower_cnt                           
        FROM qoo10_shop                                                                                    
       WHERE year_date = (SELECT MAX(year_date) FROM qoo10_shop)
       ORDER BY seller, follower_cnt DESC NULLS LAST                                                       
  )                                                                                                        
  SELECT sdp.*,                                                                                          
         shop.follower_cnt                                                                                 
    FROM sdp                                                
    LEFT JOIN shop ON shop.seller = sdp.seller                                                           
   ORDER BY shop.follower_cnt DESC NULLS LAST;  
```

#### Rakuten
```sql
SELECT                                                                                                    
      -- PLP 식별                                                                                         
      plp.id,                                                                                               
      plp.year_date,
      plp.gathered_at,                                                                                      
      plp.period,                                                                                                                      
                                                                                                          
      -- 카테고리 트리 (rakuten_categories)
      cat.root_code,
      cat.root_name,                                                                                        
      cat.category1_code,
      cat.category1_name,                                                                                   
      cat.category2_code,                                   
      cat.category2_name,                                                                                 
      cat.category3_name,
      cat.url           AS category_url,
      cat.gathered_at   AS category_gathered_at,                                                            
   
      -- 상품                 
      plp.ranking,
      plp.product_name,                                     
      plp.product_price,                                                                                    
      plp.rank_point,
      plp.review_count,                                                                                     
                                                            
      -- 판매자                                                                                           
      plp.seller_id,
      plp.seller_name,

      -- 회사 정보 (SDP)                                                                                    
      plp.company,
      plp.postal_code,                                                                                      
      plp.address,                                          
      plp.phone,                                                                                          
      plp.fax,
      plp.email,
      plp.representative,
      plp.store_manager,                                                                                    
      plp.security_manager,
                                                                                                            
      -- URL                                                
      plp.plp_url,                                                                                        
      plp.sdp_url
  FROM rakuten_plp AS plp
  LEFT JOIN rakuten_categories AS cat
      ON plp.category3_code = cat.category3_code;     
```

---

## CSV 인코딩 (pgAdmin Export)

pgAdmin에서 Export Data 시 Encoding을 **UTF-8**로 지정합니다. Excel에서 깨짐을 방지하려면:

**Windows Excel**
1. 데이터 탭 → 텍스트/CSV 가져오기
2. 파일 원본을 `65001: Unicode (UTF-8)`로 지정
3. 불러오기

**Mac Excel**
- 데이터 → 외부 데이터 가져오기 → 텍스트 파일 → 인코딩을 UTF-8로 지정

**간단한 우회**
- CSV를 메모장(또는 텍스트 에디터)으로 열기 → 다른 이름으로 저장 시 인코딩을 UTF-8로 선택 → 다시 Excel에서 열기
