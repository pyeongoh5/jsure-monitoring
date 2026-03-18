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
CREATE TABLE qoo10_plp (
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

### Create SDP Table Query
```sql
CREATE TABLE qoo10_sdp (
    id SERIAL PRIMARY KEY,
    gathered_at TIMESTAMP,              -- 수집 시각 (문자열 대신 TIMESTAMP 권장)
    year_date DATE,                     -- YYYY-MM-DD 형식 날짜
    url TEXT,                           -- URL
    company VARCHAR(255),               -- 회사 이름
    address TEXT,                       -- 주소
    mail VARCHAR(255),                  -- 메일
    contact VARCHAR(255)                -- 번호
);
```


1. pgAdmin에서 내보낼 때 인코딩 지정
Export Data 창에서 Encoding을 UTF-8로 지정하세요.

이렇게 하면 CSV 파일이 UTF-8로 저장됩니다.

2. Excel에서 UTF-8로 열기
Excel은 기본적으로 더블클릭하면 ANSI로 열리므로, 아래 방법을 쓰면 깨짐을 막을 수 있습니다:

Windows Excel

Excel 실행 → 데이터 탭 → 텍스트/CSV 가져오기 선택

CSV 파일 선택

가져오기 옵션에서 파일 원본(File Origin)을 65001: Unicode (UTF-8)로 지정

불러오기 → 워크시트에 삽입

Mac Excel

데이터 → 외부 데이터 가져오기 → 텍스트 파일 선택

인코딩을 UTF-8로 지정 후 불러오기

3. 메모장으로 변환 후 열기 (간단한 방법)
CSV 파일을 메모장으로 열기 → 다른 이름으로 저장 → 인코딩을 ANSI 또는 UTF-8로 선택 후 저장

Excel에서 다시 열면 정상 표시됩니다.