# Power BI measure check (A3-b)

Run on 2026-12-16 with `uv run python -m analyst.verify_powerbi`.
Each DAX measure was evaluated by the Power BI Desktop engine and compared with an
independent SQL + pandas calculation on the same warehouse (seed 42).

**31 / 31 checks match.**

| Check | SQL | Power BI (DAX) | Match |
|---|---|---|---|
| Report Week Label | Week of 16 Nov to 22 Nov 2026 | Week of 16 Nov to 22 Nov 2026 | yes |
| Revenue Last Week | $125,274.03 | $125,274.03 | yes |
| Revenue Prior Week | $127,442.38 | $127,442.38 | yes |
| Revenue 4-Week Avg | $140,689.96 | $140,689.95 | yes |
| Revenue Same Week LY | $162,826.77 | $162,826.77 | yes |
| Revenue vs Prior Week % | -1.70% | -1.70% | yes |
| Revenue vs 4-Week Avg % | -10.96% | -10.96% | yes |
| Revenue vs Last Year % | -23.06% | -23.06% | yes |
| Margin % Last Week | 30.01% | 30.01% | yes |
| Margin Change vs 4-Week Avg (pts) | -0.06 pts | -0.06 pts | yes |
| Revenue (all time) | $13,702,200.66 | $13,702,200.66 | yes |
| Revenue Change vs 4-Week Avg | -$15,415.93 | -$15,415.92 | yes |
| PVM Price Effect | -$63.65 | -$63.65 | yes |
| PVM Volume Effect | -$14,979.95 | -$14,979.95 | yes |
| PVM Mix Effect | -$372.33 | -$372.33 | yes |
| Stock Units | 188,407 | 188,407 | yes |
| Stock Value | $585,384.27 | $585,384.27 | yes |
| Days of Cover (all products) | 43.94 | 43.94 | yes |
| Products at Stock Risk | 5 | 5 | yes |
| Products Out of Stock | 0 | 0 | yes |
| Stock Turnover (annual) | 9.17x | 9.17x | yes |
| Data Quality Issues | 10 | 10 | yes |
| Amount at Risk | $2,662.65 | $2,662.65 | yes |
| Loaded Lines | 147,840 | 147,840 | yes |
| Excluded Lines | 24 | 24 | yes |
| Data Through Label | Data through 22 Nov 2026 | Data through 22 Nov 2026 | yes |
| Revenue change, East | -$5,924.92 | -$5,924.92 | yes |
| Revenue change, North | $3,317.14 | $3,317.14 | yes |
| Revenue change, South | -$3,699.96 | -$3,699.96 | yes |
| Revenue change, West | -$9,108.18 | -$9,108.18 | yes |
| Products under 10 days of cover | BEV-00070, HHD-00119, HHD-00149, OFS-00181, PCR-00125 | BEV-00070, HHD-00119, HHD-00149, OFS-00181, PCR-00125 | yes |
