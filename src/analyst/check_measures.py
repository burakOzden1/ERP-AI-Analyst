"""Expected values of the Power BI measures, computed independently from SQL.

Stage A3-b: every DAX measure of the model is re-implemented here from the `dw` tables.
`analyst.verify_powerbi` runs the DAX side against the model open in Power BI Desktop
and compares the two; a mismatch means one of them is wrong.

SQL only returns small aggregates (one row per week, product, region or day), so the
check stays light on memory; the arithmetic is done here in Python.

Usage:
    uv run python -m analyst.check_measures
"""

from __future__ import annotations

from dataclasses import dataclass, field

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
# Last week (q1, r1) and the prior 4 weeks summed (q0, r0) per product / region.
PERIOD_SPLIT = """
SELECT {key} AS k,
       SUM(CASE WHEN d.week_index = :wk THEN f.quantity END)   AS q1,
       SUM(CASE WHEN d.week_index = :wk THEN f.net_amount END) AS r1,
       SUM(CASE WHEN d.week_index < :wk THEN f.quantity END)   AS q0,
       SUM(CASE WHEN d.week_index < :wk THEN f.net_amount END) AS r0
FROM dw.FACT_SALES AS f
JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key
{join}
WHERE d.week_index BETWEEN :wk - 4 AND :wk
GROUP BY {key}
"""
LAST_STOCK_DAY = "SELECT MAX(date_key) FROM dw.FACT_STOCK_DAILY"
STOCK_BY_PRODUCT = """
SELECT s.product_key, p.sku,
       SUM(CASE WHEN s.date_key = :last_key THEN s.closing_qty END)       AS units,
       SUM(CASE WHEN s.date_key = :last_key THEN s.closing_value END)     AS value,
       SUM(s.sold_qty)                                                    AS sold_28d,
       MAX(CASE WHEN s.date_key = :last_key THEN CAST(s.is_stockout AS INT) ELSE 0 END) AS out_of_stock
FROM dw.FACT_STOCK_DAILY AS s
JOIN dw.DIM_PRODUCT AS p ON p.product_key = s.product_key
WHERE s.date_key >= :from_key AND s.date_key <= :last_key
GROUP BY s.product_key, p.sku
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
       (SELECT MAX(data_through) FROM dw.ETL_RUN)     AS data_through,
       (SELECT SUM(loaded_lines) FROM dw.ETL_RUN)     AS loaded_lines,
       (SELECT SUM(excluded_lines) FROM dw.ETL_RUN)   AS excluded_lines
"""

RISK_COVER_DAYS = 10


@dataclass(frozen=True)
class Check:
    """One scalar measure: its DAX expression and the value SQL says it should return."""

    name: str
    dax: str
    expected: float | str
    fmt: str = "{:,.2f}"

    def show(self, value: float | str | None) -> str:
        if value is None:
            return "(blank)"
        return value if isinstance(value, str) else self.fmt.format(value).replace("$-", "-$")


@dataclass
class Expected:
    scalars: list[Check]
    region_change: dict[str, float] = field(default_factory=dict)  # Region -> revenue change vs 4-week avg
    stock_risk_skus: set[str] = field(default_factory=set)  # SKUs under RISK_COVER_DAYS of cover


def _key(day: pd.Timestamp) -> int:
    return day.year * 10000 + day.month * 100 + day.day


def price_volume_mix(split: pd.DataFrame) -> tuple[float, float, float]:
    """Split last week's revenue change vs the 4-week average into price, volume and mix.

    `split` has one row per product: q1/r1 for last week, q0/r0 summed over the prior 4 weeks.
    Price  = sum over products sold in both periods of (P1 - P0) * Q1
    Volume = (total Q1 - total Q0) * average base price
    Mix    = the rest, including new and lost products, so the three always add up.
    """
    df = split.fillna(0.0).astype({"q1": float, "r1": float, "q0": float, "r0": float})
    q0, r0 = df["q0"] / 4, df["r0"] / 4
    both = (df["q1"] > 0) & (q0 > 0)
    price = float((((df["r1"] / df["q1"]) - (r0 / q0)) * df["q1"])[both].sum())
    volume = float((df["q1"].sum() - q0.sum()) * (r0.sum() / q0.sum()))
    mix = float(df["r1"].sum() - r0.sum()) - price - volume
    return price, volume, mix


def expected_values() -> Expected:
    with get_engine().connect() as conn:
        weekly = pd.read_sql(text(WEEKLY_SALES), conn).set_index("week_index").sort_index()
        wk = int(conn.execute(text(LAST_SALE_WEEK)).scalar_one())
        by_product = pd.read_sql(text(PERIOD_SPLIT.format(key="f.product_key", join="")), conn, params={"wk": wk})
        by_region = pd.read_sql(
            text(PERIOD_SPLIT.format(key="r.region_name", join="JOIN dw.DIM_REGION AS r ON r.region_key = f.region_key")),
            conn, params={"wk": wk},
        )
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
    price, volume, mix = price_volume_mix(by_product)

    stock["daily"] = stock["sold_28d"] / 28
    cover = stock["units"] / stock["daily"].where(stock["daily"] > 0)
    under = cover < RISK_COVER_DAYS
    turnover = cogs / float(value_by_day["value"].mean())
    through = pd.Timestamp(other["data_through"])
    week_start = pd.Timestamp(weekly.at[wk, "week_start"])
    week_end = week_start + pd.Timedelta(days=6)

    money, pct, count = "${:,.2f}", "{:+.2%}", "{:,.0f}"
    scalars = [
        Check("Report Week Label", "[Report Week Label]",
              f"Week of {week_start.day} {week_start:%b} to {week_end.day} {week_end:%b %Y}"),
        Check("Revenue Last Week", "[Revenue Last Week]", lw, money),
        Check("Revenue Prior Week", "[Revenue Prior Week]", pw, money),
        Check("Revenue 4-Week Avg", "[Revenue 4-Week Avg]", avg4, money),
        Check("Revenue Same Week LY", "[Revenue Same Week LY]", ly, money),
        Check("Revenue vs Prior Week %", "[Revenue vs Prior Week %]", (lw - pw) / pw, pct),
        Check("Revenue vs 4-Week Avg %", "[Revenue vs 4-Week Avg %]", (lw - avg4) / avg4, pct),
        Check("Revenue vs Last Year %", "[Revenue vs Last Year %]", (lw - ly) / ly, pct),
        Check("Margin % Last Week", "[Margin % Last Week]", margin_lw, "{:.2%}"),
        Check("Margin Change vs 4-Week Avg (pts)", "[Margin Change vs 4-Week Avg (pts)]",
              (margin_lw - margin_4w) * 100, "{:+.2f} pts"),
        Check("Revenue (all time)", "[Revenue]", float(other["revenue_all_time"]), money),
        Check("Revenue Change vs 4-Week Avg", "[Revenue Change vs 4-Week Avg]", lw - avg4, money),
        Check("PVM Price Effect", "[PVM Price Effect]", price, money),
        Check("PVM Volume Effect", "[PVM Volume Effect]", volume, money),
        Check("PVM Mix Effect", "[PVM Mix Effect]", mix, money),
        Check("PVM Bridge (total)", "[PVM Bridge]", lw - avg4, money),
        Check("Stock Units", "[Stock Units]", float(stock["units"].sum()), count),
        Check("Stock Value", "[Stock Value]", float(stock["value"].sum()), money),
        Check("Days of Cover (all products)", "[Days of Cover]", float(stock["units"].sum() / stock["daily"].sum()), "{:,.2f}"),
        Check("Products at Stock Risk", "[Products at Stock Risk]", float((under & (stock["units"] > 0)).sum()), count),
        Check("Products Out of Stock", "[Products Out of Stock]", float(stock["out_of_stock"].sum()), count),
        Check("Stock Turnover (annual)", "[Stock Turnover (annual)]", turnover, "{:.2f}x"),
        Check("Data Quality Issues", "[Data Quality Issues]", float(other["dq_issues"]), count),
        Check("Amount at Risk", "[Amount at Risk]", float(other["dq_amount_at_risk"]), money),
        Check("Loaded Lines", "[Loaded Lines]", float(other["loaded_lines"]), count),
        Check("Excluded Lines", "[Excluded Lines]", float(other["excluded_lines"]), count),
        Check("Data Through Label", "[Data Through Label]", f"Data through {through.day} {through:%b %Y}"),
    ]
    region = by_region.fillna(0.0)
    region_change = {str(k): float(r1) - float(r0) / 4 for k, r1, r0 in zip(region["k"], region["r1"], region["r0"])}
    return Expected(scalars, region_change, set(stock.loc[under, "sku"]))


def main() -> int:
    exp = expected_values()
    width = max(len(c.name) for c in exp.scalars)
    print("Expected values for the Power BI measures (computed from SQL):")
    for c in exp.scalars:
        print(f"  {c.name:<{width}}  {c.show(c.expected)}")
    print("\nRevenue change vs 4-week average by region:")
    for name, value in sorted(exp.region_change.items(), key=lambda kv: kv[1]):
        print(f"  {name:<{width}}  {f'${value:,.2f}'.replace('$-', '-$')}")
    print(f"\nProducts under {RISK_COVER_DAYS} days of cover: {', '.join(sorted(exp.stock_risk_skus))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
