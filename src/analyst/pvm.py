"""The "why" engine: explains last week's revenue change with plain arithmetic, no AI.

Last week is compared with the average of the prior 4 weeks. The change is split into
price, volume and mix effects, then traced to the customers, products and regions behind it.
The result is one JSON-ready dict of facts: the only source of numbers for the AI text.

Key suffixes state the unit (the number gate in `narrator` relies on them):
    _usd, _pct, _pts, _days, _weeks, _units; anything else numeric is a count.

Usage:
    uv run python -m analyst.pvm            # readable summary
    uv run python -m analyst.pvm --json     # the facts sent to the narrator
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass

import pandas as pd
from sqlalchemy import Connection, text

from analyst.config import get_engine

BASELINE_WEEKS = 4
TOP_N = 3
RISK_COVER_DAYS = 10
SALES_RATE_DAYS = 28
# A lapsed customer bought in most of the 12 weeks up to the last purchase, then stopped.
LAPSED_MIN_WEEKS = 3
REGULAR_WINDOW_WEEKS = 12
REGULAR_MIN_ACTIVE_WEEKS = 8
CUSTOMER_HISTORY_WEEKS = 26

# The report week is the last complete one: if the data stops before Saturday, the week before.
REPORT_WEEK = """
SELECT sale.week_index - CASE WHEN stock.week_index = sale.week_index AND stock.day_of_week_no < 6 THEN 1 ELSE 0 END
FROM dw.DIM_DATE AS sale CROSS JOIN dw.DIM_DATE AS stock
WHERE sale.date_key = (SELECT MAX(date_key) FROM dw.FACT_SALES)
  AND stock.date_key = (SELECT MAX(date_key) FROM dw.FACT_STOCK_DAILY)
"""
WEEKLY = """
SELECT d.week_index, MIN(d.week_start_date) AS week_start,
       SUM(f.net_amount) AS revenue, SUM(f.cost_amount) AS cost
FROM dw.FACT_SALES AS f JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key
WHERE d.week_index BETWEEN :wk - 52 AND :wk
GROUP BY d.week_index
"""
# q1/r1 = last week, q0/r0 = the prior 4 weeks summed
SPLIT = """
SELECT {key} AS entity_key, {name} AS name,
       SUM(CASE WHEN d.week_index = :wk THEN f.quantity ELSE 0 END)   AS q1,
       SUM(CASE WHEN d.week_index = :wk THEN f.net_amount ELSE 0 END) AS r1,
       SUM(CASE WHEN d.week_index < :wk THEN f.quantity ELSE 0 END)   AS q0,
       SUM(CASE WHEN d.week_index < :wk THEN f.net_amount ELSE 0 END) AS r0
FROM dw.FACT_SALES AS f
JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key
JOIN {dim} AS x ON {key} = {fact_key}
WHERE d.week_index BETWEEN :wk - {weeks} AND :wk
GROUP BY {key}, {name}
"""
CUSTOMER_WEEKS = """
SELECT c.customer_key, c.customer_name AS name, d.week_index, SUM(f.net_amount) AS revenue
FROM dw.FACT_SALES AS f
JOIN dw.DIM_DATE AS d ON d.date_key = f.date_key
JOIN dw.DIM_CUSTOMER AS c ON c.customer_key = f.customer_key
WHERE d.week_index BETWEEN :wk - :history AND :wk AND c.customer_key > 0
GROUP BY c.customer_key, c.customer_name, d.week_index
"""
# In this data every customer buys from one region.
CUSTOMER_REGION = """
SELECT f.customer_key, MIN(r.region_name) AS region
FROM dw.FACT_SALES AS f JOIN dw.DIM_REGION AS r ON r.region_key = f.region_key
GROUP BY f.customer_key
"""
STOCK = """
SELECT p.sku, p.product_name AS name, p.lead_time_days,
       SUM(CASE WHEN s.date_key = m.last_key THEN s.closing_qty ELSE 0 END) AS units,
       SUM(s.sold_qty) AS sold
FROM dw.FACT_STOCK_DAILY AS s
CROSS JOIN (SELECT MAX(date_key) AS last_key FROM dw.FACT_STOCK_DAILY) AS m
JOIN dw.DIM_DATE AS d ON d.date_key = s.date_key
JOIN dw.DIM_DATE AS e ON e.date_key = m.last_key
JOIN dw.DIM_PRODUCT AS p ON p.product_key = s.product_key
WHERE d.full_date > DATEADD(DAY, -:days, e.full_date)
GROUP BY p.sku, p.product_name, p.lead_time_days
"""


@dataclass(frozen=True)
class WeekData:
    """Small aggregates the facts are computed from."""

    week_index: int
    weekly: pd.DataFrame  # index week_index: week_start, revenue, cost
    products: pd.DataFrame  # name, q1, r1, q0, r0
    customers: pd.DataFrame  # same, plus region
    regions: pd.DataFrame
    customer_weeks: pd.DataFrame  # customer_key, name, region, week_index, revenue
    stock: pd.DataFrame  # sku, name, lead_time_days, units, sold


def load_week_data(conn: Connection) -> WeekData:
    wk = int(conn.execute(text(REPORT_WEEK)).scalar_one())

    def split(dim: str, key: str, name: str) -> pd.DataFrame:
        sql = SPLIT.format(dim=f"dw.{dim}", key=f"x.{key}", name=f"x.{name}", fact_key=f"f.{key}", weeks=BASELINE_WEEKS)
        df = pd.read_sql(text(sql), conn, params={"wk": wk})
        return df.astype({c: float for c in ("q1", "r1", "q0", "r0")})

    region = pd.read_sql(text(CUSTOMER_REGION), conn)
    return WeekData(
        week_index=wk,
        weekly=pd.read_sql(text(WEEKLY), conn, params={"wk": wk})
        .astype({"revenue": float, "cost": float}).set_index("week_index").sort_index(),
        products=split("DIM_PRODUCT", "product_key", "product_name"),
        customers=split("DIM_CUSTOMER", "customer_key", "customer_name")
        .merge(region, left_on="entity_key", right_on="customer_key", how="left"),
        regions=split("DIM_REGION", "region_key", "region_name"),
        customer_weeks=pd.read_sql(text(CUSTOMER_WEEKS), conn, params={"wk": wk, "history": CUSTOMER_HISTORY_WEEKS})
        .astype({"revenue": float}).merge(region, on="customer_key", how="left"),
        stock=pd.read_sql(text(STOCK), conn, params={"days": SALES_RATE_DAYS}),
    )


def price_volume_mix(split: pd.DataFrame) -> tuple[float, float, float]:
    """Split last week's revenue change vs the 4-week average into price, volume and mix.

    `split` has one row per product: q1/r1 for last week, q0/r0 summed over the prior 4 weeks.
    Price  = sum over products sold in both periods of (P1 - P0) * Q1
    Volume = (total Q1 - total Q0) * average base price
    Mix    = the rest, including new and lost products, so the three always add up.
    """
    df = split[["q1", "r1", "q0", "r0"]].astype(float).fillna(0.0)
    q0, r0 = df["q0"] / BASELINE_WEEKS, df["r0"] / BASELINE_WEEKS
    both = (df["q1"] > 0) & (q0 > 0)
    price = float((((df["r1"] / df["q1"]) - (r0 / q0)) * df["q1"])[both].sum())
    volume = float((df["q1"].sum() - q0.sum()) * (r0.sum() / q0.sum()))
    mix = float(df["r1"].sum() - r0.sum()) - price - volume
    return price, volume, mix


def _usd(value: float) -> int:
    return int(round(value))


def _pct(new: float, old: float) -> float | None:
    return round((new - old) / old * 100, 1) if old else None


def drivers(split: pd.DataFrame, top: int = TOP_N) -> dict:
    """The largest declines and gains, and how concentrated the declines are.

    Shares are of all declines added up (not of the net change), so they never exceed 100%.
    """
    df = split.assign(base=split["r0"] / BASELINE_WEEKS)
    df["change"] = df["r1"] - df["base"]
    falls = df[df["change"] < 0].sort_values(["change", "name"])
    rises = df[df["change"] > 0].sort_values(["change", "name"], ascending=[False, True])
    total_fall = float(falls["change"].sum())

    def row(r) -> dict:
        out = {"name": r.name_, "last_week_usd": _usd(r.r1), "baseline_usd": _usd(r.base), "change_usd": _usd(r.change)}
        if "region" in split.columns:
            out["region"] = r.region
        if r.change < 0:
            out["share_of_all_declines_pct"] = round(r.change / total_fall * 100, 1)
        return out

    def rows(frame: pd.DataFrame) -> list[dict]:
        return [row(r) for r in frame.head(top).rename(columns={"name": "name_"}).itertuples()]

    return {
        "largest_declines": rows(falls),
        "largest_gains": rows(rises),
        "listed_declines_count": min(top, len(falls)),
        "listed_declines_share_of_all_declines_pct":
            round(float(falls["change"].head(top).sum()) / total_fall * 100, 1) if total_fall else None,
    }


def lapsed_customers(customer_weeks: pd.DataFrame, week_index: int, top: int = TOP_N) -> list[dict]:
    """Regular buyers with no purchase for LAPSED_MIN_WEEKS or more, largest first.

    The 4-week comparison cannot see them: once they are gone, their baseline is zero too.
    """
    found = []
    for (_, name, region), g in customer_weeks.groupby(["customer_key", "name", "region"]):
        last = int(g["week_index"].max())
        window = g[g["week_index"] > last - REGULAR_WINDOW_WEEKS]
        if week_index - last >= LAPSED_MIN_WEEKS and len(window) >= REGULAR_MIN_ACTIVE_WEEKS:
            found.append({
                "name": name,
                "region": region,
                "weeks_without_purchase_weeks": week_index - last,
                "avg_weekly_revenue_before_usd": _usd(window["revenue"].sum() / REGULAR_WINDOW_WEEKS),
            })
    return sorted(found, key=lambda c: -c["avg_weekly_revenue_before_usd"])[:top]


def stock_risk(stock: pd.DataFrame) -> dict:
    """Products whose stock lasts under RISK_COVER_DAYS at the recent sales rate."""
    df = stock.assign(daily=stock["sold"].astype(float) / SALES_RATE_DAYS)
    df = df[df["daily"] > 0]
    df = df.assign(cover=df["units"].astype(float) / df["daily"])
    risk = df[df["cover"] < RISK_COVER_DAYS].sort_values("cover")
    lead_time = risk["lead_time_days"].astype(float)
    return {
        "cover_threshold_days": RISK_COVER_DAYS,
        "products_at_risk": len(risk),
        "products_at_risk_with_cover_below_lead_time": int((risk["cover"] < lead_time).sum()),
        "products": [
            {
                "name": r.name_, "sku": r.sku, "stock_units": int(r.units),
                "avg_daily_sales_units": round(float(r.daily), 1), "cover_days": round(float(r.cover), 1),
                "lead_time_days": None if pd.isna(r.lead_time_days) else int(r.lead_time_days),
            }
            for r in risk.rename(columns={"name": "name_"}).itertuples()
        ],
    }


def build_facts(data: WeekData) -> dict:
    """Every figure the weekly report may use, rounded the way it should be shown."""
    wk, weekly = data.week_index, data.weekly
    last, prior = weekly.loc[wk], weekly.loc[wk - BASELINE_WEEKS : wk - 1]
    revenue, baseline = float(last["revenue"]), float(prior["revenue"].sum()) / BASELINE_WEEKS
    change = revenue - baseline
    margin = (revenue - float(last["cost"])) / revenue * 100
    margin_before = float((prior["revenue"] - prior["cost"]).sum() / prior["revenue"].sum()) * 100
    start = pd.Timestamp(last["week_start"])
    end = start + pd.Timedelta(days=6)

    effects = dict(zip(("price", "volume", "mix"), price_volume_mix(data.products)))
    main = max(effects, key=lambda k: effects[k] * (1 if change >= 0 else -1))

    def revenue_of(week: int) -> float:
        return float(weekly["revenue"].get(week, 0.0))

    return {
        "period": {
            "week_start": f"{start:%Y-%m-%d}",
            "label": f"{start.day} {start:%b} to {end.day} {end:%b %Y}",
            "baseline": f"average of the prior {BASELINE_WEEKS} weeks",
            "baseline_weeks": BASELINE_WEEKS,
        },
        "revenue": {
            "last_week_usd": _usd(revenue),
            "baseline_usd": _usd(baseline),
            "change_usd": _usd(change),
            "change_pct": _pct(revenue, baseline),
            "change_vs_prior_week_pct": _pct(revenue, revenue_of(wk - 1)),
            "change_vs_same_week_last_year_pct": _pct(revenue, revenue_of(wk - 52)),
            "gross_margin_pct": round(margin, 1),
            "gross_margin_change_pts": round(margin - margin_before, 1),
        },
        "why": {
            "price_effect_usd": _usd(effects["price"]),
            "volume_effect_usd": _usd(effects["volume"]),
            "mix_effect_usd": _usd(effects["mix"]),
            "main_effect": main,
            "main_effect_share_of_change_pct": round(effects[main] / change * 100, 1) if change else None,
        },
        "customers": drivers(data.customers),
        "products": drivers(data.products),
        "regions": drivers(data.regions),
        "lapsed_customers": lapsed_customers(data.customer_weeks, wk),
        "stock_risk": stock_risk(data.stock),
    }


def load_facts() -> dict:
    with get_engine().connect() as conn:
        return build_facts(load_week_data(conn))


def money(value: float) -> str:
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def print_facts(f: dict) -> None:
    r, w = f["revenue"], f["why"]
    print(f"Week of {f['period']['label']} vs {f['period']['baseline']}")
    print(f"  Revenue {money(r['last_week_usd'])} vs {money(r['baseline_usd'])}: "
          f"{money(r['change_usd'])} ({r['change_pct']:+.1f}%)")
    print(f"  Price {money(w['price_effect_usd'])} | volume {money(w['volume_effect_usd'])} | mix {money(w['mix_effect_usd'])}")
    for title in ("customers", "products", "regions"):
        print(f"\nLargest declines, {title} "
              f"(listed: {f[title]['listed_declines_share_of_all_declines_pct']}% of all declines)")
        for d in f[title]["largest_declines"]:
            print(f"  {d['name']:<36} {money(d['change_usd']):>10}  {d['share_of_all_declines_pct']:>5}%")
    print("\nLapsed customers")
    for c in f["lapsed_customers"]:
        print(f"  {c['name']:<36} {c['weeks_without_purchase_weeks']} weeks, "
              f"was {money(c['avg_weekly_revenue_before_usd'])} a week")
    print(f"\nStock under {f['stock_risk']['cover_threshold_days']} days of cover")
    for p in f["stock_risk"]["products"]:
        print(f"  {p['name']:<36} {p['cover_days']:>5} days  (lead time {p['lead_time_days']} days)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Explain last week's revenue change.")
    parser.add_argument("--json", action="store_true", help="print the facts as JSON")
    facts = load_facts()
    if parser.parse_args().json:
        print(json.dumps(facts, indent=2, ensure_ascii=False))
    else:
        print_facts(facts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
