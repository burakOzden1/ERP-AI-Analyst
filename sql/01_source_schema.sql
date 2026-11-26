/*
    01_source_schema.sql
    ERP-like source tables (schema "erp") for a fictional FMCG wholesale distributor.
    All data is synthetic and is loaded by: uv run python -m analyst.generate_data

    Re-runnable: drops and recreates every source table.
    Invoice tables deliberately have no foreign keys, like many real ERP systems;
    the data-quality checks in the ETL stage must catch orphan records.
*/

IF SCHEMA_ID('erp') IS NULL EXEC('CREATE SCHEMA erp');
GO

DROP TABLE IF EXISTS erp.STOCK_MOVEMENTS;
DROP TABLE IF EXISTS erp.SALES_INVOICE_LINE;
DROP TABLE IF EXISTS erp.SALES_INVOICE_HEADER;
DROP TABLE IF EXISTS erp.PRODUCT_PRICE_HISTORY;
DROP TABLE IF EXISTS erp.CUSTOMERS;
DROP TABLE IF EXISTS erp.SALES_REPS;
DROP TABLE IF EXISTS erp.PRODUCTS;
DROP TABLE IF EXISTS erp.REGIONS;
GO

/* ---------- Master data ---------- */

CREATE TABLE erp.REGIONS (
    region_id      INT           NOT NULL CONSTRAINT PK_REGIONS PRIMARY KEY,
    region_code    VARCHAR(10)   NOT NULL CONSTRAINT UQ_REGIONS_code UNIQUE,
    region_name    NVARCHAR(50)  NOT NULL
);

CREATE TABLE erp.SALES_REPS (
    rep_id         INT           NOT NULL CONSTRAINT PK_SALES_REPS PRIMARY KEY,
    rep_code       VARCHAR(10)   NOT NULL CONSTRAINT UQ_SALES_REPS_code UNIQUE,
    full_name      NVARCHAR(100) NOT NULL,
    region_id      INT           NOT NULL CONSTRAINT FK_SALES_REPS_region REFERENCES erp.REGIONS (region_id),
    hire_date      DATE          NOT NULL,
    is_active      BIT           NOT NULL
);

CREATE TABLE erp.CUSTOMERS (
    customer_id        INT           NOT NULL CONSTRAINT PK_CUSTOMERS PRIMARY KEY,
    customer_code      VARCHAR(10)   NOT NULL CONSTRAINT UQ_CUSTOMERS_code UNIQUE,
    customer_name      NVARCHAR(200) NOT NULL,
    segment            VARCHAR(20)   NOT NULL
        CONSTRAINT CK_CUSTOMERS_segment CHECK (segment IN ('Key Account', 'Wholesale', 'Retail')),
    region_id          INT           NOT NULL CONSTRAINT FK_CUSTOMERS_region REFERENCES erp.REGIONS (region_id),
    rep_id             INT           NOT NULL CONSTRAINT FK_CUSTOMERS_rep REFERENCES erp.SALES_REPS (rep_id),
    city               NVARCHAR(100) NOT NULL,
    payment_terms_days INT           NOT NULL,
    created_date       DATE          NOT NULL,
    is_active          BIT           NOT NULL
);

CREATE TABLE erp.PRODUCTS (
    product_id         INT           NOT NULL CONSTRAINT PK_PRODUCTS PRIMARY KEY,
    sku                VARCHAR(20)   NOT NULL CONSTRAINT UQ_PRODUCTS_sku UNIQUE,
    product_name       NVARCHAR(200) NOT NULL,
    category           NVARCHAR(50)  NOT NULL,
    product_group      NVARCHAR(50)  NOT NULL,
    unit_of_measure    VARCHAR(10)   NOT NULL,
    launch_date        DATE          NOT NULL,
    discontinued_date  DATE          NULL,
    reorder_point      INT           NOT NULL,
    lead_time_days     INT           NOT NULL,
    is_active          BIT           NOT NULL
);

CREATE TABLE erp.PRODUCT_PRICE_HISTORY (
    product_id     INT            NOT NULL CONSTRAINT FK_PRICE_HISTORY_product REFERENCES erp.PRODUCTS (product_id),
    valid_from     DATE           NOT NULL,
    valid_to       DATE           NULL,          -- NULL = current price
    list_price     DECIMAL(18, 4) NOT NULL,
    standard_cost  DECIMAL(18, 4) NOT NULL,
    CONSTRAINT PK_PRODUCT_PRICE_HISTORY PRIMARY KEY (product_id, valid_from)
);

/* ---------- Transactions (no foreign keys on purpose) ---------- */

CREATE TABLE erp.SALES_INVOICE_HEADER (
    invoice_id     INT           NOT NULL CONSTRAINT PK_SALES_INVOICE_HEADER PRIMARY KEY,
    invoice_no     VARCHAR(20)   NOT NULL,       -- not unique on purpose: duplicates are a DQ check
    invoice_date   DATE          NOT NULL,
    customer_id    INT           NOT NULL,
    rep_id         INT           NOT NULL,
    currency_code  CHAR(3)       NOT NULL CONSTRAINT DF_SALES_INVOICE_HEADER_currency DEFAULT ('USD'),
    status         VARCHAR(10)   NOT NULL
        CONSTRAINT CK_SALES_INVOICE_HEADER_status CHECK (status IN ('Posted', 'Cancelled')),
    created_at     DATETIME2(0)  NOT NULL
);
CREATE INDEX IX_SALES_INVOICE_HEADER_date ON erp.SALES_INVOICE_HEADER (invoice_date) INCLUDE (customer_id, status);

CREATE TABLE erp.SALES_INVOICE_LINE (
    invoice_line_id INT            NOT NULL CONSTRAINT PK_SALES_INVOICE_LINE PRIMARY KEY,
    invoice_id      INT            NOT NULL,
    line_no         INT            NOT NULL,
    product_id      INT            NOT NULL,
    quantity        INT            NOT NULL,      -- no CHECK on purpose: negative quantity is a DQ check
    unit_price      DECIMAL(18, 4) NULL,          -- NULL allowed on purpose: missing price is a DQ check
    discount_pct    DECIMAL(5, 2)  NOT NULL CONSTRAINT DF_SALES_INVOICE_LINE_discount DEFAULT (0),
    net_amount      DECIMAL(18, 2) NULL,
    unit_cost       DECIMAL(18, 4) NULL
);
CREATE INDEX IX_SALES_INVOICE_LINE_invoice ON erp.SALES_INVOICE_LINE (invoice_id);
CREATE INDEX IX_SALES_INVOICE_LINE_product ON erp.SALES_INVOICE_LINE (product_id);

CREATE TABLE erp.STOCK_MOVEMENTS (
    movement_id    BIGINT        NOT NULL CONSTRAINT PK_STOCK_MOVEMENTS PRIMARY KEY,
    movement_date  DATE          NOT NULL,
    product_id     INT           NOT NULL,
    movement_type  VARCHAR(12)   NOT NULL
        CONSTRAINT CK_STOCK_MOVEMENTS_type CHECK (movement_type IN ('OPENING', 'RECEIPT', 'SALE', 'RETURN', 'ADJUSTMENT')),
    quantity       INT           NOT NULL        -- signed: + into stock, - out of stock
);
CREATE INDEX IX_STOCK_MOVEMENTS_product_date ON erp.STOCK_MOVEMENTS (product_id, movement_date);
GO
