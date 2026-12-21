# Run times

Reproduce with `uv run python -m analyst.benchmark`. Seconds per step, measured on one PC; the same code runs when n8n calls the API.

- Measured on 2026-12-21: Windows 11, 22 logical CPUs (Intel64 Family 6 Model 170 Stepping 4, GenuineIntel), SQL Server 2022 on the same PC.
- Data: seed 42, about 148,000 invoice lines and 276,000 daily stock rows reloaded by the ETL on every run.
- Weekly commentary written by: claude-sonnet-5-5.

Steps: `etl` reloads the star schema and runs the data checks, `forecast` trains the model and the stock outlook, `anomalies` scans every customer, product, category and region, `why` builds the price-volume-mix summary, `commentary` asks Claude and runs the number gate, `email` builds the HTML.

### Weekly report

| Run | etl | forecast | anomalies | why | commentary | email | Total |
|---|---|---|---|---|---|---|---|
| 1 | 73.4 | 11.3 | 7.3 | 3.2 | 5.0 | 0.0 | **100.2** |
| 2 | 53.6 | 7.3 | 5.5 | 2.9 | 3.2 | 0.0 | **72.5** |
| 3 | 47.8 | 7.0 | 5.9 | 3.5 | 3.7 | 0.0 | **67.9** |

Median total **72 s**, range 68-100 s.

### Daily alerts

| Run | etl | forecast | anomalies | email | Total |
|---|---|---|---|---|---|
| 1 | 54.3 | 9.0 | 6.7 | 0.0 | **70.0** |
| 2 | 42.3 | 6.7 | 7.8 | 0.0 | **56.8** |
| 3 | 47.3 | 7.2 | 6.1 | 0.0 | **60.6** |

Median total **61 s**, range 57-70 s.

Not included: n8n's own overhead and Gmail delivery (not measured).
No time was measured for preparing the same report by hand, so no comparison is claimed.
