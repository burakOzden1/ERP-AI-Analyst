# Power BI — Desktop checklist

The report is written as plain text files (PBIP: TMDL model + PBIR report).
Power BI Desktop is only used to open, refresh and visually check it.

## Before opening

- [ ] SQL Server is running and the star schema is loaded (`scripts/bootstrap.ps1`, or `analyst.etl` then `analyst.forecast`).
- [ ] Expected values printed: `uv run python -m analyst.check_measures` (all pages)

## Open and refresh

1. Open `powerbi/ERPAnalyst.pbip` in Power BI Desktop (2.160 or later).
2. The model ships without cached data, so visuals are empty at first. Click **Home → Refresh**.
3. If prompted for credentials, choose **Windows** → *Use my current credentials* → level `localhost;ERPAnalyst`.
   With the Docker setup choose **Database** instead: user `sa`, password `MSSQL_SA_PASSWORD` from `.env`.
   If `DB_HOST_PORT` is not 1433, set the `SqlServer` parameter to `localhost,<port>` (step 5).
4. If prompted about encryption, accept the unencrypted connection (local dev server only).
5. A different server/database: **Home → Transform data → Edit parameters** (`SqlServer`, `SqlDatabase`).

## Page 1 — Executive Summary

| Visual | Expected (seed 42, data through 22 Nov 2026) |
|---|---|
| Report week label | Week of 16 Nov to 22 Nov 2026 |
| Data through | Data through 22 Nov 2026 |
| Revenue Last Week | $125,274 |
| Revenue vs 4-Week Avg % | −11.0% |
| Revenue vs Last Year % | −23.1% |
| Margin % Last Week | 30.0% |
| Products at Stock Risk | 5 |
| Data Quality Issues | 10 |
| Weekly revenue line | 26 weekly points, the last one at $125,274 |
| AI commentary | This week's text from `python -m analyst.narrator`; starts with "Figures only" if no AI text was used |
| Recommended actions | 3 numbered actions |

- [ ] Page opens with no "Can't display the visual" errors.
- [ ] All 6 KPI cards match the table above (or `check_measures` output if data was regenerated).
- [ ] The AI commentary box wraps long text instead of cutting it off.
- [ ] Model view: 9 relationships, `Date` marked as date table, measures grouped in display folders.

## Page 2 — Sales Breakdown

| Visual | Expected |
|---|---|
| Waterfall | Price −$64 → volume −$14,980 → mix −$372 → total −$15,416 |
| Revenue change by region | West −$9,108 · East −$5,925 · South −$3,700 · North +$3,317 |
| Customer / product tables | Sorted by change, biggest drops on top |

- [ ] Waterfall shows the steps in this order and the total bar equals the revenue change vs the 4-week average.

## Page 3 — Stock Risk

| Visual | Expected |
|---|---|
| Under 10 days of cover | 5 |
| Out of stock | 0 |
| Stock value | $585,384 |
| Days of cover | 43.9 |
| Stock turnover | 9.2x |
| Risk table, "Runs out on" | Parker Shampoo Family Pack and Powers Ink Cartridge Classic 2026-11-28 · Brown Bin Liners Lite 2026-11-30 · Miller Paper Towels Value 2026-12-01 · Rivera Green Tea Value 2026-12-03 |
| Forecast demand line | 8 weekly points after the last sales week, from 32,534 down to 31,464 units |

- [ ] The lead time column is visible without scrolling.
- [ ] Picking a product in the slicer filters the cards and the units-vs-stock line.
- [ ] The forecast line starts where the units-sold line ends.

The cards use the simple rule (stock / average daily sales of the last 28 days). "Runs out on" uses the demand forecast,
so Rivera Green Tea Value is listed although the forecast gives it 11 days.

## Page 4 — Data Quality

| Visual | Expected |
|---|---|
| Issues found | 10 (duplicate invoice 2, missing price 3, negative quantity 3, orphan record 2) |
| Amount at risk | $2,662.65 |
| Lines loaded / excluded | 147,840 / 24 |
| Issue log | 10 rows; action and amount visible without scrolling |

Clicking a row cross-filters the cards; click it again to clear the selection.

## Automatic check (A3-b)

With the report open and refreshed in Desktop:

```powershell
uv run python -m analyst.verify_powerbi
```

Runs every measure as a DAX query in Desktop's engine, compares it with the SQL calculation
and writes `eval/powerbi_measure_check.md`. Exit code 1 if anything differs.

## Added by hand

_None yet._ Any visual that does not open in Desktop is simplified or listed here.

## Locale

Number and month formats follow the Desktop language (a Turkish UI shows `-11,0%` and `Kas 2026`).
For English portfolio screenshots set **Options → Global → Regional settings** to English (United States).
Cards and the chart axis use no display units, so values never get a locale-specific suffix like `B`.

## Saving

Desktop may rewrite some files on save (formatting, extra default properties).
Review `git diff` before committing; `.pbi/cache.abf` and `localSettings.json` are git-ignored.
