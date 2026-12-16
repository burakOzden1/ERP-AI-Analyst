"""Sales and stock history in memory: the shared input of the forecast and the anomaly checks.

It can be read from the warehouse or taken straight from the ETL output, so the same code
runs on the demo database and on data sets generated with other seeds (see `evaluate`).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from sqlalchemy import Connection, text

LAST_SELLING_DAY = 6  # Saturday

QUERIES = {
    "sales": "SELECT date_key, customer_key, product_key, region_key, invoice_no, quantity, net_amount FROM dw.FACT_SALES",
    "stock": "SELECT date_key, product_key, sold_qty, closing_qty, is_stockout FROM dw.FACT_STOCK_DAILY",
    "dates": "SELECT date_key, full_date, week_start_date, week_index, month_no FROM dw.DIM_DATE",
    "products": "SELECT product_key, sku, product_name, category, product_group, launch_date, discontinued_date, "
                "lead_time_days FROM dw.DIM_PRODUCT WHERE product_key > 0",
    "customers": "SELECT customer_key, customer_code, customer_name FROM dw.DIM_CUSTOMER WHERE customer_key > 0",
    "regions": "SELECT region_key, region_code, region_name FROM dw.DIM_REGION WHERE region_key > 0",
}


@dataclass(frozen=True)
class History:
    sales: pd.DataFrame  # one row per invoice line of the complete weeks, with week_index and orders
    stock: pd.DataFrame  # one row per product and day, with week_index
    weeks: pd.DataFrame  # index week_index: week_start, month
    products: pd.DataFrame
    customers: pd.DataFrame
    regions: pd.DataFrame

    @property
    def last_week(self) -> int:
        return int(self.sales["week_index"].max())

    @property
    def first_week(self) -> int:
        return int(self.sales["week_index"].min())


def _build(frames: dict[str, pd.DataFrame]) -> History:
    dates = frames["dates"]
    week_of = dates.set_index("date_key")["week_index"]
    weeks = dates.groupby("week_index").agg(week_start=("week_start_date", "min"), month=("month_no", "first"))
    weeks["week_start"] = pd.to_datetime(weeks["week_start"])
    products = frames["products"].copy()
    for col in ("launch_date", "discontinued_date"):
        products[col] = pd.to_datetime(products[col])
    sales = frames["sales"].astype({"net_amount": float}).assign(
        week_index=lambda d: d["date_key"].map(week_of),
        orders=lambda d: (~d["invoice_no"].duplicated()).astype(int),  # 1 on the first line of each invoice
    ).drop(columns="invoice_no")
    # A week that is still running would look like a sudden drop everywhere: leave it out.
    last_key = frames["stock"]["date_key"].max()
    if pd.Timestamp(str(last_key)).isoweekday() < LAST_SELLING_DAY:
        sales = sales[sales["week_index"] < week_of[last_key]]
    return History(
        sales=sales,
        stock=frames["stock"].astype({"is_stockout": bool}).assign(week_index=lambda d: d["date_key"].map(week_of)),
        weeks=weeks, products=products, customers=frames["customers"], regions=frames["regions"],
    )


def from_db(conn: Connection) -> History:
    return _build({name: pd.read_sql(text(sql), conn) for name, sql in QUERIES.items()})


def from_tables(tables: dict[str, pd.DataFrame]) -> History:
    """Same thing from the output of `etl.transform`."""
    names = {"sales": "FACT_SALES", "stock": "FACT_STOCK_DAILY", "dates": "DIM_DATE",
             "products": "DIM_PRODUCT", "customers": "DIM_CUSTOMER", "regions": "DIM_REGION"}
    frames = {}
    for name, table in names.items():
        columns = [c.strip() for c in QUERIES[name].split("SELECT", 1)[1].split("FROM", 1)[0].split(",")]
        df = tables[table][columns]
        key = {"products": "product_key", "customers": "customer_key", "regions": "region_key"}.get(name)
        frames[name] = df[df[key] > 0].reset_index(drop=True) if key else df
    return _build(frames)


def weekly(history: History, key: str, value: str = "quantity", source: str = "sales") -> pd.DataFrame:
    """Matrix week x entity (rows = every week of the history, missing = 0)."""
    frame = getattr(history, source)
    table = frame.pivot_table(index="week_index", columns=key, values=value, aggfunc="sum", fill_value=0)
    return table.reindex(range(history.first_week, history.last_week + 1), fill_value=0).astype(float)
