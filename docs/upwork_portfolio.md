# Upwork texts

Drafts for the portfolio entry and a Project Catalog offer. Numbers come from `eval/results.md` and `eval/run_times.md`;
update them if those files change.

## Portfolio entry

**Title:** AI Sales & Inventory Analyst: ERP data to Power BI and a weekly AI report

**Description:**
An automated analyst that reads ERP sales and stock data every week, loads a SQL Server star schema and a Power BI
dashboard, and e-mails management a short report: what changed, why (price, volume and mix effects; customers, products
and regions behind it) and what to do. A LightGBM forecast flags products about to run out, anomaly detection found all
6 planted events in the test data, and Claude writes the commentary only from figures Python computed, with a check that
blocks any number it did not get. Built on synthetic data; runs on schedule with n8n.

**Skills:** Power BI · DAX · SQL Server · Python · ETL · Data Warehousing · Demand Forecasting · Anomaly Detection ·
LightGBM · Claude API · LLM · n8n · FastAPI · Business Intelligence · Inventory Management

## Project Catalog offer (draft)

**Title:** I will turn your ERP sales and stock data into a Power BI dashboard with an automated weekly AI report

**Summary:**
You get a dashboard and a Monday e-mail that explain your numbers instead of just showing them: revenue change split
into price, volume and mix; the customers, products and regions behind it; stock that will run out before the next
delivery. The analysis is read-only: nothing is written to your ERP. AI text is checked against the computed figures.

| | Starter | Standard | Advanced |
|---|---|---|---|
| What you get | Star schema + Power BI dashboard (sales, margin, stock) | Starter + weekly "why" analysis (price-volume-mix, top movers, lapsed customers) + e-mailed report | Standard + demand forecast, stock-out risk, anomaly alerts and AI-written commentary with number check |
| Data sources | 1 ERP database or export | 1 | up to 2 |
| Dashboard pages | 2 | 3 | 4 |
| Automation | – | Weekly schedule (n8n) | Weekly report + daily alerts (n8n) |
| Revisions | 1 | 2 | 3 |
| Price / delivery | set before publishing | | |

**Requirements from the buyer:**
- Read-only access to the ERP database, or a sample export (sales invoices with lines, customers, products, daily or
  monthly stock).
- Who receives the report and on which day.
- For AI commentary: the buyer's own Anthropic API key.

**FAQ (draft):**
- *Do you change data in my ERP?* No. The work only reads from it.
- *Can the AI invent numbers?* Every number is computed in Python. The AI writes sentences, and each number in them is
  compared with the computed values; if one does not match, the report is sent with figures only.
- *Which ERPs?* Any system whose data can be read over SQL or exported to files; the column mapping is done in the ETL.
