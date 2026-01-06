# Readme
## Pre-requirements
- Docker
- Docker Desktop
- Python 3.11+

## Execution
```commandline
docker compose up --build
```

## Table Setup
### Create PLP Table Query
```sql
CREATE TABLE scraped_data (
    id SERIAL PRIMARY KEY,
    gathered_at TIMESTAMP,              -- 수집 시각 (문자열 대신 TIMESTAMP 권장)
    year_date DATE,                     -- YYYY-MM-DD 형식 날짜
    category1_code VARCHAR(50),         -- 카테고리 코드 1
    category2_code VARCHAR(50),         -- 카테고리 코드 2
    category3_code VARCHAR(50),         -- 카테고리 코드 3
    seller VARCHAR(255),                -- 판매자 이름
    plp_url TEXT                        -- 상품 리스트 페이지 URL
);
```