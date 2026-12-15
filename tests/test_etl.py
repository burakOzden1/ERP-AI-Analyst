"""ETL tests on generated data (no database needed)."""

from datetime import date

import pandas as pd
import pytest

from analyst.etl import UNKNOWN_KEY, ReconciliationError, clean_sales, reconcile, transform
from analyst.generate_data import GeneratedData, GeneratorConfig, generate


@pytest.fixture(scope="module")
def data() -> GeneratedData:
    return generate(GeneratorConfig(seed=7, end_date=date(2026, 11, 22), weeks=60, n_customers=60, n_products=60, n_reps=8))


@pytest.fixture(scope="module")
def dw(data: GeneratedData) -> dict[str, pd.DataFrame]:
    return transform(data.tables)


def test_finds_exactly_the_planted_errors(data: GeneratedData, dw: dict[str, pd.DataFrame]) -> None:
    planted = data.events[data.events["event_type"].str.startswith("dq_")]
    expected = set(zip(planted["event_type"].str.removeprefix("dq_"), planted["entity_key"].astype(str)))
    issues = dw["DQ_ISSUES"]
    key = issues["record_key"].where(issues["issue_type"] != "duplicate_invoice", issues["invoice_no"])
    assert set(zip(issues["issue_type"], key)) == expected
    assert len(issues) == len(expected)


def test_first_copy_of_a_duplicate_is_kept(dw: dict[str, pd.DataFrame]) -> None:
    issues = dw["DQ_ISSUES"].query("issue_type == 'duplicate_invoice'")
    assert issues["invoice_no"].isin(dw["FACT_SALES"]["invoice_no"]).all()
    assert (issues["amount_at_risk"] > 0).all()


def test_missing_price_amount_is_estimated(dw: dict[str, pd.DataFrame]) -> None:
    issues = dw["DQ_ISSUES"].query("issue_type == 'missing_price'")
    assert (issues["amount_at_risk"] > 0).all()


def test_orphan_revenue_is_kept_under_unknown(dw: dict[str, pd.DataFrame]) -> None:
    orphans = dw["FACT_SALES"].query("product_key == @UNKNOWN_KEY")
    assert len(orphans) == 2
    planted = dw["DQ_ISSUES"].query("issue_type == 'orphan_record'")["amount_at_risk"].sum()
    assert orphans["net_amount"].sum() == pytest.approx(planted)


def test_cancelled_invoices_are_not_loaded(data: GeneratedData, dw: dict[str, pd.DataFrame]) -> None:
    cancelled = data.tables["SALES_INVOICE_HEADER"].query("status == 'Cancelled'")["invoice_no"]
    assert len(cancelled) > 0
    assert not dw["FACT_SALES"]["invoice_no"].isin(cancelled).any()


def test_every_fact_key_exists_in_its_dimension(dw: dict[str, pd.DataFrame]) -> None:
    for fact, key, dim in (
        ("FACT_SALES", "date_key", "DIM_DATE"), ("FACT_SALES", "customer_key", "DIM_CUSTOMER"),
        ("FACT_SALES", "product_key", "DIM_PRODUCT"), ("FACT_SALES", "region_key", "DIM_REGION"),
        ("FACT_STOCK_DAILY", "date_key", "DIM_DATE"), ("FACT_STOCK_DAILY", "product_key", "DIM_PRODUCT"),
    ):
        assert dw[fact][key].isin(dw[dim][key]).all(), (fact, key)


def test_daily_stock_rolls_forward(dw: dict[str, pd.DataFrame]) -> None:
    stock = dw["FACT_STOCK_DAILY"].sort_values(["product_key", "date_key"])
    opening = stock.groupby("product_key")["closing_qty"].shift(fill_value=0)
    assert (opening + stock["received_qty"] - stock["sold_qty"] + stock["adjusted_qty"] == stock["closing_qty"]).all()
    assert (stock["closing_qty"] >= 0).all()
    assert stock["closing_value"].notna().all()
    assert not stock.duplicated(["product_key", "date_key"]).any()


def test_planted_stockouts_are_flagged(data: GeneratedData, dw: dict[str, pd.DataFrame]) -> None:
    skus = data.events.query("event_type == 'stock_out'")["entity_key"]
    keys = data.tables["PRODUCTS"].set_index("sku").loc[skus, "product_id"]
    flagged = dw["FACT_STOCK_DAILY"].query("is_stockout")["product_key"].unique()
    assert set(keys).issubset(flagged)


def test_calendar_covers_whole_years_without_gaps(dw: dict[str, pd.DataFrame]) -> None:
    d = dw["DIM_DATE"]
    assert (d["full_date"].diff().dropna() == pd.Timedelta(days=1)).all()
    first, last = d["full_date"].iloc[0], d["full_date"].iloc[-1]
    assert (first.month, first.day, last.month, last.day) == (1, 1, 12, 31)
    assert d.groupby("week_start_date")["week_index"].nunique().eq(1).all()


def test_clean_source_has_no_issues(data: GeneratedData) -> None:
    src = dict(data.tables)
    issues = clean_sales(src).issues
    bad_lines = issues.query("source_table == 'SALES_INVOICE_LINE'")["record_key"].astype(int)
    bad_headers = issues.query("source_table == 'SALES_INVOICE_HEADER'")["record_key"].astype(int)
    lines, header = src["SALES_INVOICE_LINE"], src["SALES_INVOICE_HEADER"]
    src["SALES_INVOICE_LINE"] = lines[~lines["invoice_line_id"].isin(bad_lines) & ~lines["invoice_id"].isin(bad_headers)]
    src["SALES_INVOICE_HEADER"] = header[~header["invoice_id"].isin(bad_headers)]
    assert transform(src)["DQ_ISSUES"].empty


def test_line_without_header_is_excluded(data: GeneratedData) -> None:
    src = dict(data.tables)
    stray = src["SALES_INVOICE_LINE"].iloc[[0]].assign(invoice_line_id=9_999_999, invoice_id=9_999_999)
    src["SALES_INVOICE_LINE"] = pd.concat([src["SALES_INVOICE_LINE"], stray], ignore_index=True)
    out = transform(src)
    assert 9_999_999 not in out["FACT_SALES"]["invoice_line_id"].to_numpy()
    assert "9999999" in out["DQ_ISSUES"]["record_key"].to_numpy()


def test_reconciliation_detects_lost_revenue(data: GeneratedData, dw: dict[str, pd.DataFrame]) -> None:
    broken = dict(dw)
    broken["FACT_SALES"] = dw["FACT_SALES"].assign(net_amount=lambda f: f["net_amount"] * 0.99)
    with pytest.raises(ReconciliationError):
        reconcile(data.tables, clean_sales(data.tables), broken)
