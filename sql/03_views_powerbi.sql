/*
    03_views_powerbi.sql
    The only objects Power BI reads (schema "pbi"). Views keep the report stable
    when the underlying tables change.
*/

IF SCHEMA_ID('pbi') IS NULL EXEC('CREATE SCHEMA pbi');
GO

CREATE OR ALTER VIEW pbi.V_DATE AS
SELECT full_date, calendar_year, quarter_no, month_no, month_name, year_month, iso_year, iso_week,
       week_start_date, week_index, day_of_week_no, day_name, is_weekend
FROM dw.DIM_DATE;
GO

CREATE OR ALTER VIEW pbi.V_REGION AS
SELECT region_key, region_code, region_name
FROM dw.DIM_REGION;
GO

CREATE OR ALTER VIEW pbi.V_CUSTOMER AS
SELECT customer_key, customer_code, customer_name, segment, city, sales_rep_name, payment_terms_days, created_date
FROM dw.DIM_CUSTOMER;
GO

CREATE OR ALTER VIEW pbi.V_PRODUCT AS
SELECT product_key, sku, product_name, category, product_group, unit_of_measure,
       launch_date, discontinued_date, reorder_point, lead_time_days, is_active
FROM dw.DIM_PRODUCT;
GO

CREATE OR ALTER VIEW pbi.V_SALES AS
SELECT d.full_date AS sales_date, f.customer_key, f.product_key, f.region_key, f.invoice_no,
       f.quantity, f.gross_amount, f.discount_amount, f.net_amount, f.cost_amount
FROM dw.FACT_SALES AS f
JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key;
GO

CREATE OR ALTER VIEW pbi.V_STOCK_DAILY AS
SELECT d.full_date AS stock_date, f.product_key, f.received_qty, f.sold_qty, f.adjusted_qty,
       f.closing_qty, f.closing_value, f.is_stockout
FROM dw.FACT_STOCK_DAILY AS f
JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key;
GO

CREATE OR ALTER VIEW pbi.V_DQ_ISSUES AS
SELECT issue_id, issue_type, severity, source_table, record_key, invoice_no, issue_date,
       description, action_taken, amount_at_risk
FROM dw.DQ_ISSUES;
GO

CREATE OR ALTER VIEW pbi.V_ETL_RUN AS
SELECT loaded_at, data_through, source_lines, cancelled_lines, excluded_lines, loaded_lines, issue_count, loaded_net_amount
FROM dw.ETL_RUN;
GO

CREATE OR ALTER VIEW pbi.V_AI_INSIGHTS AS
SELECT insight_id, week_start_date, created_at, commentary, actions, model_name, gate_passed
FROM dw.AI_INSIGHTS
WHERE gate_passed = 1;
GO

CREATE OR ALTER VIEW pbi.V_FORECAST AS
SELECT product_key, week_start_date, forecast_units, last_year_units
FROM dw.FORECAST_WEEKLY;
GO

CREATE OR ALTER VIEW pbi.V_STOCK_OUTLOOK AS
SELECT product_key, days_to_stockout, stockout_date, is_at_risk, order_now
FROM dw.STOCK_OUTLOOK;
GO
