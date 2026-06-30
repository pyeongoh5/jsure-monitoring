# Qoo10 Shop Follower 수집기 설계

## 목적
Qoo10 셀러의 shop top 페이지(`https://www.qoo10.jp/shop/{seller}/`)에 노출되는
**フォロワー(follower) 수**를 일별로 수집/저장한다.

## 입력 소스
`qoo10_plp` 의 가장 최근 `year_date` distinct seller.

```sql
SELECT DISTINCT seller
  FROM qoo10_plp
 WHERE year_date = (SELECT MAX(year_date) FROM qoo10_plp);
```

## 파싱 규칙
대상 마크업:
```html
<span class="flw_num">フォロワー<em>40,276</em></span>
```

- CSS selector: `span.flw_num em::text`
- 추출 후 비-숫자(콤마/공백 등) 제거 → `int` 변환
- `<em>` 미존재, 응답 실패, 변환 실패 시 → `follower_cnt = NULL` (스킵하지 않고 저장)

## 컴포넌트

### Spider — `scrapy_app/spiders/qoo10_shop_spider.py`
- name: `qoo10_shop_spider`
- start: DB 조회로 (seller) 목록 확보 → 각 seller 에 대해
  `https://www.qoo10.jp/shop/{seller}/` 요청
- 일반 Scrapy 요청 (Playwright/프록시 미사용)
- HTTP 4xx/5xx 도 콜백에서 처리(`errback` or `handle_httpstatus_list`)해서
  `follower_cnt=NULL` 로 1행 emit
- 1 seller = 1 item

### Item — `scrapy_app/items/qoo10_shop_item.py`
`Qoo10ShopItem` 필드:
- `gathered_at` : DATE
- `year_date`   : DATE
- `seller`      : VARCHAR
- `shop_url`    : TEXT
- `follower_cnt`: INTEGER | NULL

### Pipeline — `scrapy_app/pipelines/qoo10_shop_pipeline.py`
- 기존 `qoo10_*_pipeline.py` 패턴(psycopg2, batch insert) 그대로
- `qoo10_shop` 테이블에 INSERT
- `settings.py` 의 `ITEM_PIPELINES` 에 추가 등록

### 테이블
```sql
CREATE TABLE qoo10_shop (
    id            SERIAL PRIMARY KEY,
    gathered_at   DATE,
    year_date     DATE,
    seller        VARCHAR,
    shop_url      TEXT,
    follower_cnt  INTEGER
);
```

## 실행

### 로컬
```bash
scrapy crawl qoo10_shop_spider
```

### Docker
`docker-compose.yml` 에 `qoo10` 프로파일로 `scrapy_qoo10_shop` 서비스 추가.

```bash
docker compose --profile qoo10 up --build scrapy_qoo10_shop
```

## README 변경
1. "데이터베이스 테이블 / Qoo10" 섹션에 `qoo10_shop` CREATE TABLE SQL 추가
2. 스파이더 개요 표에 `qoo10_shop_spider` 한 줄 추가
   ( 역할: Qoo10 shop top follower 수집 / 출력: DB `qoo10_shop` )
3. "로컬 실행" / "Docker Compose" 예시에 명령 추가

## 에러 처리 요약
| 상황 | 처리 |
|---|---|
| HTTP 4xx/5xx | follower_cnt = NULL 로 1행 저장 |
| `<em>` 미존재 | follower_cnt = NULL |
| 콤마/공백 포함 숫자 | 비숫자 제거 후 int |
| 변환 실패 | follower_cnt = NULL |

## 범위 외 (YAGNI)
- region 컬럼 저장 안 함
- `-a sellers=` 옵션 미지원
- Playwright / 프록시 미사용
- 중복 방지용 UNIQUE INDEX 미정의 (일별 추이가 목적이므로 동일일자 중복은 추후 필요 시 추가)
