"""Expected values of the Power BI measures, computed independently from SQL.

Stage A3-b: open the report in Power BI Desktop and compare each card with this list
(or run the same measures through the Power BI Modeling MCP). This module re-implements
each DAX measure of the model; a mismatch means one of the two is wrong.

SQL only returns small aggregates (one row per week, product or day), so the check
stays light on memory; the arithmetic is done here in Python.

Usage:
    uv run python -m analyst.check_measures
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import text

from analyst.config import get_engine

WEEKLY_SALES = """
SELECT d.week_index, MIN(d.week_start_date) AS week_start,
       SUM(f.net_amount) AS revenue, SUM(f.cost_amount) AS cost
FROM dw.FACT_SALES AS f
JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key
GROUP BY d.week_index
"""
LAST_SALE_WEEK = """
SELECT d.week_index FROM dw.DIM_DATE AS d
WHERE d.date_key = (SELECT MAX(date_key) FROM dw.FACT_SALES)
"""
LAST_STOCK_DAY = "SELECT MAX(date_key) FROM dw.FACT_STOCK_DAILY"
STOCK_BY_PRODUCT = """
SELECT product_key,
       SUM(CASE WHEN date_key = :last_key THEN closing_qty END)       AS units,
       SUM(sold_qty)                                                  AS sold_28d,
       MAX(CASE WHEN date_key = :last_key THEN CAST(is_stockout AS INT) ELSE 0 END) AS out_of_stock
FROM dw.FACT_STOCK_DAILY
WHERE date_key >= :from_key AND date_key <= :last_key
GROUP BY product_key
"""
STOCK_VALUE_BY_DAY = """
SELECT date_key, SUM(closing_value) AS value
FROM dw.FACT_STOCK_DAILY
WHERE date_key >= :from_key AND date_key <= :last_key
GROUP BY date_key
"""
COGS_PERIOD = "SELECT SUM(cost_amount) FROM dw.FACT_SALES WHERE date_key >= :from_key AND date_key <= :last_key"
OTHER = """
SELECT (SELECT COUNT(*) FROM dw.DQ_ISSUES)           AS dq_issues,
       (SELECT SUM(amount_at_risk) FROM dw.DQ_ISSUES) AS dq_amount_at_risk,
       (SELECT SUM(net_amount) FROM dw.FACT_SALES)    AS revenue_all_time,
       (SELECT MAX(data_through) FROM dw.ETL_RUN)     AS data_through
"""


def _key(day: pd.Timestamp) -> int:
    return day.year * 10000 + day.month * 100 + day.day


def _pct(new: float, old: float) -> str:
    return f"{(new - old) / old:+.1%}"


def expected_values() -> list[tuple[str, str]]:
    with get_engine().connect() as conn:
        weekly = pd.read_sql(text(WEEKLY_SALES), conn).set_index("week_index").sort_index()
        wk = conn.execute(text(LAST_SALE_WEEK)).scalar_one()
        last_key = conn.execute(text(LAST_STOCK_DAY)).scalar_one()
        last_day = pd.Timestamp(str(last_key))
        # DATESINPERIOD(LastDay, -28, DAY) and (-365, DAY): windows that end on, and include, LastDay
        from_28, from_365 = _key(last_day - pd.Timedelta(days=27)), _key(last_day - pd.Timedelta(days=364))
        stock = pd.read_sql(text(STOCK_BY_PRODUCT), conn, params={"last_key": last_key, "from_key": from_28})
        value_by_day = pd.read_sql(text(STOCK_VALUE_BY_DAY), conn, params={"last_key": last_key, "from_key": from_365})
        cogs = float(conn.execute(text(COGS_PERIOD), {"last_key": last_key, "from_key": from_365}).scalar_one())
        other = conn.execute(text(OTHER)).mappings().one()

    weekly["profit"] = weekly["revenue"] - weekly["cost"]
    lw, pw, ly = (float(weekly.at[w, "revenue"]) for w in (wk, wk - 1, wk - 52))
    prior4 = weekly.loc[wk - 4 : wk - 1]
    avg4 = float(prior4["revenue"].sum()) / 4
    margin_lw = float(weekly.at[wk, "profit"] / weekly.at[wk, "revenue"])
    margin_4w = float(prior4["profit"].sum() / prior4["revenue"].sum())

    stock["daily"] = stock["sold_28d"] / 28
    cover = stock["units"] / stock["daily"].where(stock["daily"] > 0)
    at_risk = int(((stock["units"] > 0) & (cover < 10)).sum())
    turnover = cogs / float(value_by_day["value"].mean())
    through = pd.Timestamp(other["data_through"])

    return [
        ("Report Week Label", f"week starting {weekly.at[wk, 'week_start']:%Y-%m-%d}"),
        ("Revenue Last Week", f"${lw:,.0f}"),
        ("Revenue Prior Week", f"${pw:,.0f}"),
        ("Revenue 4-Week Avg", f"${avg4:,.0f}"),
        ("Revenue Same Week LY", f"${ly:,.0f}"),
        ("Revenue vs Prior Week %", _pct(lw, pw)),
        ("Revenue vs 4-Week Avg %", _pct(lw, avg4)),
        ("Revenue vs Last Year %", _pct(lw, ly)),
        ("Margin % Last Week", f"{margin_lw:.1%}"),
        ("Margin Change vs 4-Week Avg (pts)", f"{(margin_lw - margin_4w) * 100:+.1f} pts"),
        ("Revenue (all time)", f"${float(other['revenue_all_time']):,.0f}"),
        ("Stock Units", f"{int(stock['units'].sum()):,}"),
        ("Days of Cover (all products)", f"{stock['units'].sum() / stock['daily'].sum():,.1f}"),
        ("Products at Stock Risk", str(at_risk)),
        ("Products Out of Stock", str(int(stock["out_of_stock"].sum()))),
        ("Stock Turnover (annual)", f"{turnover:.1f}x"),
        ("Data Quality Issues", str(int(other["dq_issues"]))),
        ("Amount at Risk", f"${float(other['dq_amount_at_risk']):,.2f}"),
        ("Data Through Label", f"Data through {through.day} {through:%b %Y}"),
    ]


def main() -> int:
    rows = expected_values()
    width = max(len(name) for name, _ in rows)
    print("Expected values for the Power BI measures (computed from SQL):")
    for name, value in rows:
        print(f"  {name:<{width}}  {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
