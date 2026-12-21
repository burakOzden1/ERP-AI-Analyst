# Measured results

Reproduce with `uv run python -m analyst.evaluate` (no database needed). All data is synthetic.
Settings were chosen on seeds 1-4 and frozen before the demo data (seed 42) was scored.

## Demand forecast

Backtest on the last 24 weeks: 3 forecasts of 8 weeks, each made only with the data known at that time. Weeks in which a product was mostly out of stock are not scored.

| Method | Weekly WAPE | Weekly MAPE | 8-week total WAPE | 8-week total MAPE | Bias |
|---|---|---|---|---|---|
| LightGBM forecast | 36.6% | 102.2% | 20.7% | 83.7% | +7.0% |
| Same week last year | 46.8% | 135.8% | 23.8% | 83.2% | +0.4% |
| Average of last 4 weeks | 39.2% | 107.0% | 26.5% | 105.6% | +3.8% |

Weekly WAPE is 22% lower than the same-week-last-year reference and 7% lower than the 4-week average.

WAPE = total absolute error / total units. MAPE averages the percentage error of every product, so it is dominated by products that sell a few units a week (1 sold instead of 3 forecast is a 200% error). Read WAPE for planning.

## Anomaly detection

- Caught **6 of 6** planted events (recall 100%).
- 14 alerts in the 74-week scan: 6 hits, 0 side effects of a planted event, 8 others. Precision 43%.
- "Others" count as false alarms, although the numbers did move: random large orders and seasonal turns.

| Planted event | Entity | Caught |
|---|---|---|
| customer_churn | ABC Ltd. | yes |
| stock_out | Padilla Instant Coffee Max | yes |
| stock_out | Bowen Liquid Detergent Family Pack | yes |
| stock_out | James Kitchen Spray Classic | yes |
| campaign_spike | Snacks | yes |
| region_drop | West | yes |

Not measured here: the planted price increase (no detector looks at prices), and data errors, which the ETL checks catch separately.

## Stock-out risk

Products that run out within 10 days according to the forecast: 4 flagged; 4 of the 4 planted ones are among them.

## Data quality checks

The ETL checks found **10 of 10** planted data errors (negative quantities, missing prices, orphan rows, duplicate invoices), with 0 findings that match no planted error.

## Run time

Measured separately because it needs the database: [run_times.md](run_times.md).

## Same settings on other data sets

| Seed | Role | Weekly WAPE (model / last year) | Events caught | Alerts | Precision | Stock risks caught | Data errors caught |
|---|---|---|---|---|---|---|---|
| 42 | final test | 36.6% / 46.8% | 6 / 6 | 14 | 43% | 4 / 4 | 10 / 10 |
| 1 | tuning | 39.5% / 49.9% | 6 / 6 | 16 | 38% | 4 / 4 | 10 / 10 |
| 2 | tuning | 41.9% / 52.3% | 5 / 6 | 19 | 26% | 4 / 4 | 10 / 10 |
| 3 | tuning | 39.6% / 49.2% | 6 / 6 | 12 | 50% | 4 / 4 | 10 / 10 |
| 4 | tuning | 38.5% / 48.3% | 5 / 6 | 13 | 38% | 4 / 4 | 10 / 10 |

## Limits

- The data is synthetic and every seed plants the same kinds of events at similar times, so real data will be harder.
- Six events are a small exam: one miss would move recall by 17 points.
