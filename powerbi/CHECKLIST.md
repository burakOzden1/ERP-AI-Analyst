# Power BI — Desktop checklist

The report is written as plain text files (PBIP: TMDL model + PBIR report).
Power BI Desktop is only used to open, refresh and visually check it.

## Before opening

- [ ] SQL Server is running and the star schema is loaded (`scripts/bootstrap.ps1` or `uv run python -m analyst.etl`).
- [ ] Expected values printed: `uv run python -m analyst.check_measures`

## Open and refresh

1. Open `powerbi/ERPAnalyst.pbip` in Power BI Desktop (2.160 or later).
2. The model ships without cached data, so visuals are empty at first. Click **Home → Refresh**.
3. If prompted for credentials, choose **Windows** → *Use my current credentials* → level `localhost;ERPAnalyst`.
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
| AI commentary | Placeholder text until the first weekly run (stage A4) |

- [ ] Page opens with no "Can't display the visual" errors.
- [ ] All 6 KPI cards match the table above (or `check_measures` output if data was regenerated).
- [ ] The AI commentary box wraps long text instead of cutting it off.
- [ ] Model view: 6 relationships, `Date` marked as date table, measures grouped in display folders.

## Added by hand

_None yet._ Any visual that does not open in Desktop is simplified or listed here.

## Locale

Number and month formats follow the Desktop language (a Turkish UI shows `-11,0%` and `Kas 2026`).
For English portfolio screenshots set **Options → Global → Regional settings** to English (United States).
Cards and the chart axis use no display units, so values never get a locale-specific suffix like `B`.

## Saving

Desktop may rewrite some files on save (formatting, extra default properties).
Review `git diff` before committing; `.pbi/cache.abf` and `localSettings.json` are git-ignored.
