# ERP AI Analyst

An automated sales and inventory analyst for ERP data. Every Monday it reloads the data, works out **what changed, why it
changed and what to do about it**, updates a Power BI dashboard and e-mails a short report to management. Nobody has to
prepare it.

> All data in this repository is synthetic: a generated wholesaler with 300 customers, 400 products, 4 regions and two
> years of invoices, with known events planted in it so the analyst can be graded.

![Weekly report e-mail](docs/screenshots/weekly_email.png)

## The problem

Most ERP reporting stops at "revenue is down 11%". The questions a manager actually asks come next: *Is it price or
volume? Which customers? Will we run out of something before the next delivery?* Answering them by hand means exports,
pivot tables and a few hours every week, so it usually doesn't happen.

## What it does

| Layer | What it answers | How |
|---|---|---|
| Data warehouse | One clean source of truth | ETL from ERP tables into a SQL Server star schema, with data quality checks (negative quantities, duplicate invoices, orphan rows, missing prices) |
| "Why" engine | Why revenue changed | Price-volume-mix split of last week vs the 4-week average; the customers, products and regions behind the change; regular customers who stopped buying |
| Forecast | What runs out, and when | LightGBM demand forecast for 8 weeks per product; stock ÷ forecast = run-out date, compared with the supplier lead time |
| Anomalies | What is unusual right now | z-score rules + IsolationForest on customers, products, categories and regions |
| AI commentary | What it means, in three sentences | Claude writes the summary and three actions from the computed figures only; a **number gate** rejects any text with a number that was not computed |
| Dashboard | The same story, interactive | Power BI with 4 pages, built as text files (PBIP: TMDL + PBIR) and kept in git |
| Automation | Nobody has to press a button | n8n calls a FastAPI service every Monday (full report) and Tuesday to Saturday (critical alerts only) and sends the mail |

**Read-only by design:** the analyst never writes to the ERP; it does not place orders or contact customers. Its only
outputs are analysis tables, the dashboard and an internal e-mail.

## Architecture

![Architecture](docs/architecture.png)

## Measured results

All on the synthetic demo data (seed 42). Settings were tuned on seeds 1-4 and frozen before seed 42 was scored.
Details and the other seeds: [eval/results.md](eval/results.md), run times: [eval/run_times.md](eval/run_times.md).

| What | Result |
|---|---|
| Demand forecast, weekly error (WAPE), last 24 weeks | **36.6%** vs 46.8% for "same week last year" (22% lower) and 39.2% for the 4-week average |
| Planted events found by anomaly detection | **6 of 6** (churned customer, 3 stock-outs, campaign spike, regional drop) |
| Alert precision | 43%: 14 alerts, 8 of them real movements that were not planted events (large orders, seasonal turns) |
| Products flagged as running out within 10 days | 4 of the 4 planted ones |
| Planted data errors caught by the ETL checks | **10 of 10**, no false findings (negative quantities, missing prices, orphan rows, duplicate invoices) |
| Dashboard measures checked against SQL | 31 of 31 match ([eval/powerbi_measure_check.md](eval/powerbi_measure_check.md)) |
| Weekly run, end to end (reload, forecast, anomalies, why, Claude, e-mail) | **72 s** median of 3 runs (68-100 s); about 70% of it is the ETL reload |
| Daily alert run | **61 s** median of 3 runs (57-70 s) |

Honest limits:
- Synthetic data with the same kinds of events in every seed; real data will be harder.
- No detector looks at prices; the planted price increase shows up in the price-volume-mix split, not as an alert.
- Forecast error per product is high for slow sellers (weekly MAPE 102%); the report uses totals and WAPE.
- Daily alerts repeat every day while a problem lasts.
- Run time depends on free memory: on the same PC, weekly runs took 137-222 s while other programs had filled the memory.
- The time a person needs to prepare the same report was not measured, so no time saving is claimed.

## How the AI is kept honest

1. Python computes every figure and passes Claude a JSON of facts.
2. Claude (`claude-sonnet-5-5` by default) writes at most 3 sentences and 3 actions, as structured output.
3. The number gate extracts every number from the text, with its unit, and checks it against the facts. A customer
   placed in the wrong region is rejected too.
4. On a mismatch it retries once; if that fails too, or the API is not available, the report goes out with a
   figures-only text and the reason is logged.

Tests: [tests/test_narrator.py](tests/test_narrator.py).

## Screenshots

| Executive summary | Sales breakdown (PVM) |
|---|---|
| ![Page 1](docs/screenshots/pbi_1_summary.png) | ![Page 2](docs/screenshots/pbi_2_breakdown.png) |
| **Stock risk** | **Data quality** |
| ![Page 3](docs/screenshots/pbi_3_stock.png) | ![Page 4](docs/screenshots/pbi_4_quality.png) |

## Setup

### Option A: Docker (recommended)

Needs only [Docker Desktop](https://www.docker.com/products/docker-desktop/) (with at least 4 GB of memory for it) and,
for the dashboard, Power BI Desktop.

```powershell
git clone <this repository>
cd ERP-AI-Analyst
.\scripts\docker-up.ps1
```

The script creates `.env` from [.env.example](.env.example) with a random SQL Server password, builds and starts three
containers and waits until the service answers. The first start downloads about 6 GB of images, builds the service
and loads the demo data; on the development PC, with the images already downloaded, a start from empty volumes took
208 s. Later starts take seconds.

| Container | What | On this computer |
|---|---|---|
| `db` | SQL Server 2022 Developer, data in a Docker volume | `localhost,1433` (user `sa`, password in `.env`) |
| `app` | the analyst service; loads the demo data on its first start | http://127.0.0.1:8000 |
| `n8n` | the schedule; both workflows are imported on its first start | http://localhost:5678 |

Add your own `ANTHROPIC_API_KEY` to `.env` for the AI commentary, then `docker compose up -d` (without it the report
uses the figures-only text). If a port is already in use, change `DB_HOST_PORT`, `API_HOST_PORT` or `N8N_HOST_PORT`
in `.env`.

```powershell
docker compose exec app python -m analyst.pipeline weekly --out /tmp/report.html   # a full weekly run by hand
docker compose cp app:/tmp/report.html .                                         # ...and copy the e-mail out
docker compose exec app pytest -q                                                    # tests
docker compose logs -f app                                                           # service log
docker compose stop                                                                  # stop; start again with: docker compose start
docker compose down -v                                                               # remove everything, data and n8n login included
```

### Option B: installed on Windows

Prerequisites: SQL Server 2022 (Developer or Express), ODBC Driver 18, `sqlcmd`, [uv](https://docs.astral.sh/uv/),
Power BI Desktop for the dashboard, Node 24 + n8n for the schedule.

```powershell
git clone <this repository>
cd ERP-AI-Analyst
.\scripts\bootstrap.ps1          # dependencies, database, schemas, synthetic data, ETL, forecast, anomalies
```

`bootstrap.ps1` creates `.env` from [.env.example](.env.example). Add your own `ANTHROPIC_API_KEY` there for the AI
commentary; without it the report uses the figures-only text.

Run it by hand:

```powershell
uv run python -m analyst.pipeline weekly --out report.html   # full weekly run, writes the e-mail to a file
uv run python -m analyst.pipeline daily --out alerts.html    # critical alerts only
uv run python -m analyst.evaluate                            # rebuild eval/results.md (no database needed)
uv run pytest -q                                             # tests
```

### Dashboard and e-mail (both options)

- Dashboard: open `powerbi/ERPAnalyst.pbip` and press Refresh; see [powerbi/CHECKLIST.md](powerbi/CHECKLIST.md).
- Schedule and Gmail: see [n8n/README.md](n8n/README.md).

## Repository

```
sql/            source schema (erp), star schema (dw), Power BI views (pbi)
src/analyst/    generate_data · etl · pvm · forecast · anomalies · narrator · number_gate · report_email · pipeline · api
powerbi/        PBIP project: semantic model (TMDL) and report (PBIR) as text
n8n/            weekly and daily workflows
eval/           planted events, measured results, run times
tests/          pytest
docs/           architecture, demo script
docker/         container start scripts (docker-compose.yml and Dockerfile are in the root)
```

## Tech

Python 3.12 · pandas · SQLAlchemy/pyodbc · SQL Server 2022 · LightGBM · scikit-learn · Anthropic Claude API ·
FastAPI · n8n · Power BI (PBIP, TMDL, PBIR, DAX) · pytest · uv

The dashboard files, like the code, were written with an AI coding agent and are version-controlled: every change to
the model and the report is a reviewable commit.
