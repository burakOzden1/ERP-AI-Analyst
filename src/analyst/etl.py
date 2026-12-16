"""ETL: ERP source tables (erp.*) -> star schema (dw.*), with data-quality checks.

The ERP schema is only read. Bad records are never silently fixed: each one is written to
dw.DQ_ISSUES together with what was done about it.

    check               action
    duplicate_invoice   later copies excluded, the first entry is kept
    negative_quantity   line excluded
    missing_price       line excluded
    orphan_record       sale kept under the "Unknown" member (excluded if it has no invoice header)

Usage:
    uv run python -m analyst.etl
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import Connection, Engine, text

from analyst.config import get_engine

UNKNOWN_KEY = -1
FORECAST_WEEKS = 8  # the calendar must also cover the demand forecast
EXCLUDED, KEPT_UNKNOWN = "Excluded", "Kept as Unknown"
SEVERITY = {"duplicate_invoice": "High", "negative_quantity": "High", "missing_price": "High", "orphan_record": "Medium"}

# Source table -> its date columns
SOURCE_TABLES = {
    "REGIONS": [],
    "SALES_REPS": [],
    "CUSTOMERS": ["created_date"],
    "PRODUCTS": ["launch_date", "discontinued_date"],
    "PRODUCT_PRICE_HISTORY": ["valid_from", "valid_to"],
    "SALES_INVOICE_HEADER": ["invoice_date", "created_at"],
    "SALES_INVOICE_LINE": [],
    "STOCK_MOVEMENTS": ["movement_date"],
}
# Parents before children, so foreign keys hold during the load.
LOAD_ORDER = ("DIM_DATE", "DIM_REGION", "DIM_CUSTOMER", "DIM_PRODUCT", "FACT_SALES", "FACT_STOCK_DAILY", "DQ_ISSUES", "ETL_RUN")


class ReconciliationError(RuntimeError):
    """Loaded totals do not add up to the source totals."""


@dataclass
class CleanSales:
    lines: pd.DataFrame
    issues: pd.DataFrame
    source_lines: int
    cancelled_lines: int
    excluded_lines: int


# ---------------------------------------------------------------- data quality


def _issues(rows: pd.DataFrame, issue_type: str, table: str, key: str, description: pd.Series | str, action: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "issue_type": issue_type,
            "severity": SEVERITY[issue_type],
            "source_table": table,
            "record_key": rows[key].astype(str),
            "invoice_no": rows["invoice_no"] if "invoice_no" in rows else None,
            "issue_date": rows["invoice_date"] if "invoice_date" in rows else pd.NaT,
            "description": description,
            "action_taken": action,
            "amount_at_risk": rows["amount_at_risk"] if "amount_at_risk" in rows else np.nan,
        },
        index=rows.index,
    )


def _value_on_date(rows: pd.DataFrame, prices: pd.DataFrame, date_col: str, value: str) -> pd.Series:
    """Look up the list_price or standard_cost valid on each row's date (NaN when there is none)."""
    left = rows[["product_id", date_col]].rename(columns={date_col: "on_date"})
    left["on_date"] = left["on_date"].astype("datetime64[ns]")
    left["_row"] = np.arange(len(left))
    right = prices[["product_id", "valid_from", value]].copy()
    right["valid_from"] = right["valid_from"].astype("datetime64[ns]")
    merged = pd.merge_asof(
        left.sort_values("on_date"), right.sort_values("valid_from"),
        left_on="on_date", right_on="valid_from", by="product_id",
    )
    return pd.Series(merged.sort_values("_row")[value].to_numpy(), index=rows.index)


def clean_sales(src: dict[str, pd.DataFrame]) -> CleanSales:
    """Run the data-quality checks and return the invoice lines that may be loaded."""
    header, lines = src["SALES_INVOICE_HEADER"], src["SALES_INVOICE_LINE"]
    found: list[pd.DataFrame] = []

    sales = lines.merge(header, on="invoice_id", how="left", validate="many_to_one")
    cancelled = sales["status"] == "Cancelled"  # a business rule, not a data error
    n_source, n_cancelled = len(sales), int(cancelled.sum())
    sales = sales[~cancelled].copy()
    n_not_cancelled = len(sales)

    sales["amount_at_risk"] = sales["net_amount"].abs()
    no_header = sales["status"].isna()
    found.append(_issues(sales[no_header], "orphan_record", "SALES_INVOICE_LINE", "invoice_line_id",
                         "invoice header does not exist", EXCLUDED))
    sales = sales[~no_header].copy()

    # A line without an amount still costs the business: estimate it from the price list.
    list_price = _value_on_date(sales, src["PRODUCT_PRICE_HISTORY"], "invoice_date", "list_price")
    estimate = sales["quantity"] * list_price * (1 - sales["discount_pct"] / 100)
    sales["amount_at_risk"] = sales["amount_at_risk"].fillna(estimate.abs()).round(2)

    posted = header[header["status"] == "Posted"].sort_values(["created_at", "invoice_id"])
    copies = posted[posted.duplicated("invoice_no", keep="first")].copy()
    is_copy = sales["invoice_id"].isin(copies["invoice_id"])
    copies["amount_at_risk"] = copies["invoice_id"].map(sales[is_copy].groupby("invoice_id")["amount_at_risk"].sum())
    found.append(_issues(copies, "duplicate_invoice", "SALES_INVOICE_HEADER", "invoice_id",
                         "invoice number " + copies["invoice_no"] + " was entered more than once", EXCLUDED))
    sales = sales[~is_copy]

    negative = sales["quantity"] <= 0
    bad = sales[negative]
    found.append(_issues(bad, "negative_quantity", "SALES_INVOICE_LINE", "invoice_line_id",
                         "quantity is " + bad["quantity"].astype(str), EXCLUDED))
    no_price = sales["unit_price"].isna() | sales["net_amount"].isna()
    found.append(_issues(sales[no_price], "missing_price", "SALES_INVOICE_LINE", "invoice_line_id",
                         "price is empty; amount at risk estimated from price list", EXCLUDED))
    sales = sales[~negative & ~no_price].copy()

    for column, master, label in (("product_id", "PRODUCTS", "product"), ("customer_id", "CUSTOMERS", "customer")):
        orphan = ~sales[column].isin(src[master][column])
        bad = sales[orphan]
        found.append(_issues(bad, "orphan_record", "SALES_INVOICE_LINE", "invoice_line_id",
                             f"{label} " + bad[column].astype(str) + f" does not exist in {master}", KEPT_UNKNOWN))
        sales.loc[orphan, column] = UNKNOWN_KEY

    moves = src["STOCK_MOVEMENTS"]
    bad = moves[~moves["product_id"].isin(src["PRODUCTS"]["product_id"])].rename(columns={"movement_date": "invoice_date"})
    found.append(_issues(bad, "orphan_record", "STOCK_MOVEMENTS", "movement_id",
                         "product " + bad["product_id"].astype(str) + " does not exist in PRODUCTS", EXCLUDED))

    non_empty = [f for f in found if len(f)]
    issues = pd.concat(non_empty, ignore_index=True) if non_empty else found[0].reset_index(drop=True)
    issues.insert(0, "issue_id", np.arange(1, len(issues) + 1))
    return CleanSales(sales, issues, n_source, n_cancelled, n_not_cancelled - len(sales))


# ---------------------------------------------------------------- dimensions


def date_key(dates: pd.Series) -> pd.Series:
    """Date -> integer key yyyymmdd."""
    return dates.dt.year * 10000 + dates.dt.month * 100 + dates.dt.day


def build_dim_date(first: pd.Timestamp, last: pd.Timestamp) -> pd.DataFrame:
    """Calendar covering whole years, as Power BI time intelligence expects."""
    d = pd.Series(pd.date_range(f"{first.year}-01-01", f"{last.year}-12-31", freq="D"))
    iso = d.dt.isocalendar()
    week_start = d - pd.to_timedelta(d.dt.day_of_week, unit="D")
    return pd.DataFrame(
        {
            "date_key": date_key(d),
            "full_date": d,
            "calendar_year": d.dt.year,
            "quarter_no": d.dt.quarter,
            "month_no": d.dt.month,
            "month_name": d.dt.month_name(),
            "year_month": d.dt.strftime("%Y-%m"),
            "iso_year": iso["year"].astype(int),
            "iso_week": iso["week"].astype(int),
            "week_start_date": week_start,
            "week_index": (week_start - week_start.iloc[0]).dt.days // 7 + 1,
            "day_of_week_no": d.dt.day_of_week + 1,
            "day_name": d.dt.day_name(),
            "is_weekend": d.dt.day_of_week >= 5,
        }
    )


def _with_unknown(dim: pd.DataFrame, **values) -> pd.DataFrame:
    """Put the "Unknown" member on top of a dimension."""
    unknown = pd.DataFrame([values]).reindex(columns=dim.columns).astype(object)
    return pd.concat([unknown, dim.astype(object)], ignore_index=True)


def build_dimensions(src: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    region = src["REGIONS"].rename(columns={"region_id": "region_key"})[["region_key", "region_code", "region_name"]]

    customer = src["CUSTOMERS"].merge(src["SALES_REPS"][["rep_id", "full_name"]], on="rep_id", how="left")
    customer = customer.rename(columns={"customer_id": "customer_key", "full_name": "sales_rep_name"})
    customer["sales_rep_name"] = customer["sales_rep_name"].fillna("Unknown")
    customer = customer[["customer_key", "customer_code", "customer_name", "segment", "city",
                         "sales_rep_name", "payment_terms_days", "created_date"]]

    product = src["PRODUCTS"].rename(columns={"product_id": "product_key"})
    return {
        "DIM_REGION": _with_unknown(region, region_key=UNKNOWN_KEY, region_code="N/A", region_name="Unknown"),
        "DIM_CUSTOMER": _with_unknown(customer, customer_key=UNKNOWN_KEY, customer_code="N/A", customer_name="Unknown customer",
                                      segment="Unknown", city="Unknown", sales_rep_name="Unknown"),
        "DIM_PRODUCT": _with_unknown(product, product_key=UNKNOWN_KEY, sku="N/A", product_name="Unknown product",
                                     category="Unknown", product_group="Unknown", is_active=False),
    }


# ---------------------------------------------------------------- facts


def build_fact_sales(sales: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    region_of = customers.set_index("customer_id")["region_id"]
    gross = (sales["quantity"] * sales["unit_price"]).round(2)
    return pd.DataFrame(
        {
            "invoice_line_id": sales["invoice_line_id"],
            "date_key": date_key(sales["invoice_date"]),
            "customer_key": sales["customer_id"].astype(int),
            "product_key": sales["product_id"].astype(int),
            "region_key": sales["customer_id"].map(region_of).fillna(UNKNOWN_KEY).astype(int),
            "invoice_no": sales["invoice_no"],
            "quantity": sales["quantity"],
            "gross_amount": gross,
            "discount_amount": (gross - sales["net_amount"]).round(2),
            "net_amount": sales["net_amount"],
            "cost_amount": (sales["quantity"] * sales["unit_cost"]).round(2),
        }
    )


def build_fact_stock_daily(src: dict[str, pd.DataFrame], last_day: pd.Timestamp) -> pd.DataFrame:
    """Turn stock movements into a closing balance for every product and day."""
    products = src["PRODUCTS"]
    moves = src["STOCK_MOVEMENTS"]
    moves = moves[moves["product_id"].isin(products["product_id"])]
    quantities = ["received_qty", "sold_qty", "adjusted_qty"]
    bucket = moves["movement_type"].map(
        {"OPENING": "received_qty", "RECEIPT": "received_qty", "RETURN": "received_qty",
         "SALE": "sold_qty", "ADJUSTMENT": "adjusted_qty"}
    ).rename("bucket")
    daily = moves.groupby(["product_id", "movement_date", bucket])["quantity"].sum().unstack(fill_value=0)
    daily = daily.reindex(columns=quantities, fill_value=0).reset_index()

    first_move = moves.groupby("product_id")["movement_date"].min()
    grid = pd.concat(
        [pd.DataFrame({"product_id": p, "movement_date": pd.date_range(start, last_day, freq="D")}) for p, start in first_move.items()],
        ignore_index=True,
    )
    fact = grid.merge(daily, on=["product_id", "movement_date"], how="left")
    fact[quantities] = fact[quantities].fillna(0).astype(int)
    fact["closing_qty"] = fact[quantities].sum(axis=1).groupby(fact["product_id"]).cumsum()
    fact["sold_qty"] = -fact["sold_qty"]  # stored as a positive number

    cost = _value_on_date(fact, src["PRODUCT_PRICE_HISTORY"], "movement_date", "standard_cost")
    fact["closing_value"] = (fact["closing_qty"] * cost).round(2)
    discontinued = fact["product_id"].map(products.set_index("product_id")["discontinued_date"])
    still_sold = discontinued.isna() | (fact["movement_date"] < discontinued)
    fact["is_stockout"] = (fact["closing_qty"] <= 0) & still_sold
    fact.insert(0, "date_key", date_key(fact["movement_date"]))
    return fact.rename(columns={"product_id": "product_key"}).drop(columns="movement_date")


# ---------------------------------------------------------------- pipeline


def reconcile(src: dict[str, pd.DataFrame], clean: CleanSales, tables: dict[str, pd.DataFrame]) -> None:
    """Prove that nothing was lost: source = loaded + excluded, for lines, revenue and stock."""
    loaded = tables["FACT_SALES"]
    if clean.source_lines != len(loaded) + clean.cancelled_lines + clean.excluded_lines:
        raise ReconciliationError("invoice line counts do not add up")

    lines, header = src["SALES_INVOICE_LINE"], src["SALES_INVOICE_HEADER"]
    cancelled_ids = header.loc[header["status"] == "Cancelled", "invoice_id"]
    source = lines[~lines["invoice_id"].isin(cancelled_ids)]
    excluded_net = source.loc[~source["invoice_line_id"].isin(loaded["invoice_line_id"]), "net_amount"].sum()
    if abs(source["net_amount"].sum() - excluded_net - loaded["net_amount"].sum()) > 0.01:
        raise ReconciliationError("revenue does not add up")

    stock = tables["FACT_STOCK_DAILY"]
    closing = stock[stock["date_key"] == stock["date_key"].max()].set_index("product_key")["closing_qty"]
    moved = src["STOCK_MOVEMENTS"].groupby("product_id")["quantity"].sum()
    if not (closing == moved.reindex(closing.index)).all():
        raise ReconciliationError("closing stock does not match the stock movements")


def transform(src: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Build every dw table in memory (no I/O)."""
    clean = clean_sales(src)
    invoice_dates, move_dates = src["SALES_INVOICE_HEADER"]["invoice_date"], src["STOCK_MOVEMENTS"]["movement_date"]
    first, last = min(invoice_dates.min(), move_dates.min()), max(invoice_dates.max(), move_dates.max())
    if last.day_of_week == 5:  # nothing is sold on Sundays: a Saturday closes the week
        last += pd.Timedelta(days=1)

    tables = {"DIM_DATE": build_dim_date(first, last + pd.Timedelta(weeks=FORECAST_WEEKS)), **build_dimensions(src)}
    tables["FACT_SALES"] = build_fact_sales(clean.lines, src["CUSTOMERS"])
    tables["FACT_STOCK_DAILY"] = build_fact_stock_daily(src, last)
    tables["DQ_ISSUES"] = clean.issues
    tables["ETL_RUN"] = pd.DataFrame(
        [
            {
                "loaded_at": datetime.now().replace(microsecond=0),
                "data_through": last,
                "source_lines": clean.source_lines,
                "cancelled_lines": clean.cancelled_lines,
                "excluded_lines": clean.excluded_lines,
                "loaded_lines": len(clean.lines),
                "issue_count": len(clean.issues),
                "loaded_net_amount": round(float(clean.lines["net_amount"].sum()), 2),
            }
        ]
    )
    reconcile(src, clean, tables)
    return tables


def extract(engine: Engine) -> dict[str, pd.DataFrame]:
    """Read the ERP tables (read-only)."""
    with engine.connect() as conn:
        return {
            name: pd.read_sql(text(f"SELECT * FROM erp.{name}"), conn, parse_dates=dates or None)
            for name, dates in SOURCE_TABLES.items()
        }


def load(tables: dict[str, pd.DataFrame], conn: Connection) -> None:
    for name in reversed(LOAD_ORDER):
        conn.execute(text(f"DELETE FROM dw.{name}"))
    for name in LOAD_ORDER:
        tables[name].to_sql(name, conn, schema="dw", if_exists="append", index=False, chunksize=20_000)


def run(engine: Engine | None = None) -> dict[str, pd.DataFrame]:
    """Full reload in one transaction: readers never see a half-loaded warehouse."""
    engine = engine or get_engine()
    tables = transform(extract(engine))
    with engine.begin() as conn:
        load(tables, conn)
    return tables


def main() -> int:
    t0 = time.perf_counter()
    tables = run()
    audit = tables["ETL_RUN"].iloc[0]
    for name in LOAD_ORDER:
        print(f"  dw.{name:<18} {len(tables[name]):>9,} rows")
    print(f"Invoice lines: {audit.source_lines:,} source = {audit.loaded_lines:,} loaded "
          f"+ {audit.cancelled_lines:,} cancelled + {audit.excluded_lines:,} excluded by data-quality checks")
    print(f"Net revenue loaded: {audit.loaded_net_amount:,.2f} USD (data through {audit.data_through:%Y-%m-%d})")
    print("Data-quality issues:")
    for (issue, action), n in tables["DQ_ISSUES"].groupby(["issue_type", "action_taken"]).size().items():
        print(f"  {issue:<20} {n:>3}  {action}")
    print(f"ETL finished in {time.perf_counter() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
