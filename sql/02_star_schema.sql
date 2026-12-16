/*
    02_star_schema.sql
    Star schema for analysis (schema "dw"). Loaded by: uv run python -m analyst.etl
    Re-runnable: drops and recreates every table.

    Key -1 in DIM_CUSTOMER, DIM_PRODUCT and DIM_REGION is the "Unknown" member. Sales that
    point to a missing master record keep their revenue and are attached to it.
*/

IF SCHEMA_ID('dw') IS NULL EXEC('CREATE SCHEMA dw');
GO

DROP TABLE IF EXISTS dw.FACT_SALES;
DROP TABLE IF EXISTS dw.FACT_STOCK_DAILY;
DROP TABLE IF EXISTS dw.DQ_ISSUES;
DROP TABLE IF EXISTS dw.ETL_RUN;
DROP TABLE IF EXISTS dw.AI_INSIGHTS;
DROP TABLE IF EXISTS dw.FORECAST_WEEKLY;
DROP TABLE IF EXISTS dw.STOCK_OUTLOOK;
DROP TABLE IF EXISTS dw.ANOMALIES;
DROP TABLE IF EXISTS dw.DIM_DATE;
DROP TABLE IF EXISTS dw.DIM_CUSTOMER;
DROP TABLE IF EXISTS dw.DIM_PRODUCT;
DROP TABLE IF EXISTS dw.DIM_REGION;
GO

/* ---------- Dimensions ---------- */

CREATE TABLE dw.DIM_DATE (
    date_key         INT          NOT NULL CONSTRAINT PK_DIM_DATE PRIMARY KEY,   -- yyyymmdd
    full_date        DATE         NOT NULL CONSTRAINT UQ_DIM_DATE_full_date UNIQUE,
    calendar_year    INT          NOT NULL,
    quarter_no       INT          NOT NULL,
    month_no         INT          NOT NULL,
    month_name       VARCHAR(10)  NOT NULL,
    year_month       CHAR(7)      NOT NULL,      -- yyyy-mm
    iso_year         INT          NOT NULL,
    iso_week         INT          NOT NULL,
    week_start_date  DATE         NOT NULL,      -- Monday
    week_index       INT          NOT NULL,      -- consecutive week number, for "previous week" logic
    day_of_week_no   INT          NOT NULL,      -- 1 = Monday
    day_name         VARCHAR(10)  NOT NULL,
    is_weekend       BIT          NOT NULL
);

CREATE TABLE dw.DIM_REGION (
    region_key       INT           NOT NULL CONSTRAINT PK_DIM_REGION PRIMARY KEY,
    region_code      VARCHAR(10)   NOT NULL,
    region_name      NVARCHAR(50)  NOT NULL
);

CREATE TABLE dw.DIM_CUSTOMER (
    customer_key       INT           NOT NULL CONSTRAINT PK_DIM_CUSTOMER PRIMARY KEY,
    customer_code      VARCHAR(10)   NOT NULL,
    customer_name      NVARCHAR(200) NOT NULL,
    segment            VARCHAR(20)   NOT NULL,
    city               NVARCHAR(100) NOT NULL,
    sales_rep_name     NVARCHAR(100) NOT NULL,
    payment_terms_days INT           NULL,
    created_date       DATE          NULL
);

CREATE TABLE dw.DIM_PRODUCT (
    product_key        INT           NOT NULL CONSTRAINT PK_DIM_PRODUCT PRIMARY KEY,
    sku                VARCHAR(20)   NOT NULL,
    product_name       NVARCHAR(200) NOT NULL,
    category           NVARCHAR(50)  NOT NULL,
    product_group      NVARCHAR(50)  NOT NULL,
    unit_of_measure    VARCHAR(10)   NULL,
    launch_date        DATE          NULL,
    discontinued_date  DATE          NULL,
    reorder_point      INT           NULL,
    lead_time_days     INT           NULL,
    is_active          BIT           NOT NULL
);

/* ---------- Facts ---------- */

-- Grain: one clean, posted invoice line.
CREATE TABLE dw.FACT_SALES (
    invoice_line_id  INT            NOT NULL CONSTRAINT PK_FACT_SALES PRIMARY KEY,
    date_key         INT            NOT NULL CONSTRAINT FK_FACT_SALES_date     REFERENCES dw.DIM_DATE (date_key),
    customer_key     INT            NOT NULL CONSTRAINT FK_FACT_SALES_customer REFERENCES dw.DIM_CUSTOMER (customer_key),
    product_key      INT            NOT NULL CONSTRAINT FK_FACT_SALES_product  REFERENCES dw.DIM_PRODUCT (product_key),
    region_key       INT            NOT NULL CONSTRAINT FK_FACT_SALES_region   REFERENCES dw.DIM_REGION (region_key),
    invoice_no       VARCHAR(20)    NOT NULL,
    quantity         INT            NOT NULL CONSTRAINT CK_FACT_SALES_quantity CHECK (quantity > 0),
    gross_amount     DECIMAL(18, 2) NOT NULL,    -- quantity x list price
    discount_amount  DECIMAL(18, 2) NOT NULL,
    net_amount       DECIMAL(18, 2) NOT NULL,
    cost_amount      DECIMAL(18, 2) NOT NULL
);
CREATE INDEX IX_FACT_SALES_date ON dw.FACT_SALES (date_key)
    INCLUDE (customer_key, product_key, region_key, quantity, net_amount, cost_amount);

-- Grain: one product per day, from its first stock movement to the end of the data.
CREATE TABLE dw.FACT_STOCK_DAILY (
    date_key        INT            NOT NULL CONSTRAINT FK_FACT_STOCK_DAILY_date    REFERENCES dw.DIM_DATE (date_key),
    product_key     INT            NOT NULL CONSTRAINT FK_FACT_STOCK_DAILY_product REFERENCES dw.DIM_PRODUCT (product_key),
    received_qty    INT            NOT NULL,     -- opening balance + receipts + returns
    sold_qty        INT            NOT NULL,
    adjusted_qty    INT            NOT NULL,     -- signed
    closing_qty     INT            NOT NULL,
    closing_value   DECIMAL(18, 2) NOT NULL,     -- closing_qty x standard cost on that day
    is_stockout     BIT            NOT NULL,     -- product still on sale, nothing left at day end
    CONSTRAINT PK_FACT_STOCK_DAILY PRIMARY KEY (date_key, product_key)
);

/* ---------- Data quality and load audit ---------- */

CREATE TABLE dw.DQ_ISSUES (
    issue_id       INT            NOT NULL CONSTRAINT PK_DQ_ISSUES PRIMARY KEY,
    issue_type     VARCHAR(30)    NOT NULL,
    severity       VARCHAR(10)    NOT NULL,
    source_table   VARCHAR(50)    NOT NULL,
    record_key     VARCHAR(50)    NOT NULL,      -- key of the bad record in source_table
    invoice_no     VARCHAR(20)    NULL,
    issue_date     DATE           NULL,          -- business date of the bad record
    description    NVARCHAR(300)  NOT NULL,
    action_taken   VARCHAR(30)    NOT NULL,      -- Excluded / Kept as Unknown
    amount_at_risk DECIMAL(18, 2) NULL           -- absolute revenue affected; estimated when the price is missing
);

-- One row: the latest successful load.
CREATE TABLE dw.ETL_RUN (
    loaded_at          DATETIME2(0)   NOT NULL,
    data_through       DATE           NOT NULL,
    source_lines       INT            NOT NULL,
    cancelled_lines    INT            NOT NULL,
    excluded_lines     INT            NOT NULL,
    loaded_lines       INT            NOT NULL,
    issue_count        INT            NOT NULL,
    loaded_net_amount  DECIMAL(18, 2) NOT NULL
);

/* ---------- AI commentary (written by narrator.py in stage A4, read by Power BI) ---------- */

-- One row per weekly run. Every number in the text has passed the number gate.
CREATE TABLE dw.AI_INSIGHTS (
    insight_id       INT            NOT NULL CONSTRAINT PK_AI_INSIGHTS PRIMARY KEY,
    week_start_date  DATE           NOT NULL,
    created_at       DATETIME2(0)   NOT NULL,
    commentary       NVARCHAR(2000) NOT NULL,
    actions          NVARCHAR(2000) NOT NULL,
    model_name       VARCHAR(50)    NOT NULL,
    gate_passed      BIT            NOT NULL
);
GO

/* ---------- ML results (written by forecast.py and anomalies.py in stage A5) ---------- */

-- Grain: one product and future week.
CREATE TABLE dw.FORECAST_WEEKLY (
    product_key      INT            NOT NULL,
    week_start_date  DATE           NOT NULL,
    horizon          INT            NOT NULL,      -- 1 = next week
    forecast_units   DECIMAL(12, 1) NOT NULL,
    last_year_units  DECIMAL(12, 1) NOT NULL,      -- reference: same week last year
    generated_at     DATETIME2(0)   NOT NULL,
    CONSTRAINT PK_FORECAST_WEEKLY PRIMARY KEY (product_key, week_start_date)
);

-- One row per forecast product: when the stock runs out if nothing is delivered.
CREATE TABLE dw.STOCK_OUTLOOK (
    product_key      INT            NOT NULL CONSTRAINT PK_STOCK_OUTLOOK PRIMARY KEY,
    stock_units      INT            NOT NULL,
    days_to_stockout INT            NULL,          -- NULL = lasts longer than the forecast
    stockout_date    DATE           NULL,
    lead_time_days   INT            NULL,
    is_at_risk       BIT            NOT NULL,      -- under 10 days
    order_now        BIT            NOT NULL       -- runs out within the supplier lead time
);

CREATE TABLE dw.ANOMALIES (
    anomaly_id       INT            NOT NULL CONSTRAINT PK_ANOMALIES PRIMARY KEY,
    level            VARCHAR(20)    NOT NULL,      -- customer / product / category / region
    entity_name      NVARCHAR(200)  NOT NULL,
    direction        VARCHAR(10)    NOT NULL,      -- drop / spike
    first_week_start DATE           NOT NULL,
    last_week_start  DATE           NOT NULL,
    is_open          BIT            NOT NULL,      -- still going on in the last week of data
    measure          VARCHAR(10)    NOT NULL,      -- units / orders
    actual           DECIMAL(14, 1) NOT NULL,
    expected         DECIMAL(14, 1) NOT NULL,
    impact_usd       DECIMAL(18, 2) NOT NULL,
    z_score          DECIMAL(10, 2) NOT NULL,
    detector         VARCHAR(20)    NOT NULL       -- rule / rule + model / model-assisted
);
GO
