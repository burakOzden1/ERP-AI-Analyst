"""Tests for the synthetic data generator (no database needed)."""

from datetime import date

import pandas as pd
import pytest

from analyst.generate_data import (
    CHURN_CUSTOMER_NAME,
    PRICE_INCREASE,
    PRICE_INCREASE_GROUP,
    GeneratedData,
    GeneratorConfig,
    generate,
    last_full_week_end,
)

SMALL = GeneratorConfig(seed=7, end_date=date(2026, 11, 22), weeks=60, n_customers=60, n_products=60, n_reps=8)


@pytest.fixture(scope="module")
def data() -> GeneratedData:
    return generate(SMALL)


def _posted_sales(data: GeneratedData) -> pd.DataFrame:
    t = data.tables
    return t["SALES_INVOICE_LINE"].merge(t["SALES_INVOICE_HEADER"].query("status == 'Posted'"), on="invoice_id")


def test_last_full_week_end() -> None:
    assert last_full_week_end(date(2026, 11, 26)) == date(2026, 11, 22)  # Thursday
    assert last_full_week_end(date(2026, 11, 22)) == date(2026, 11, 15)  # Sunday: week not finished yet


def test_same_seed_gives_identical_data(data: GeneratedData) -> None:
    again = generate(SMALL)
    for name, table in data.tables.items():
        pd.testing.assert_frame_equal(table, again.tables[name], obj=name)
    pd.testing.assert_frame_equal(data.events, again.events)


def test_all_event_types_are_planted(data: GeneratedData) -> None:
    counts = data.events["event_type"].value_counts().to_dict()
    assert counts == {
        "customer_churn": 1, "price_increase": 1, "stock_out": 3, "campaign_spike": 1, "region_drop": 1,
        "stock_risk": 4, "dq_negative_quantity": 3, "dq_missing_price": 3, "dq_orphan_record": 2, "dq_duplicate_invoice": 2,
    }


def test_data_quality_errors_are_present(data: GeneratedData) -> None:
    lines, header = data.tables["SALES_INVOICE_LINE"], data.tables["SALES_INVOICE_HEADER"]
    products = data.tables["PRODUCTS"]
    assert (lines["quantity"] < 0).sum() == 3
    assert lines["unit_price"].isna().sum() == 3
    assert (~lines["product_id"].isin(products["product_id"])).sum() == 2
    assert header["invoice_no"].duplicated().sum() == 2


def test_churned_customer_stops_buying(data: GeneratedData) -> None:
    customers = data.tables["CUSTOMERS"]
    abc_id = customers.loc[customers["customer_name"] == CHURN_CUSTOMER_NAME, "customer_id"].item()
    sales = _posted_sales(data)
    abc = sales[sales["customer_id"] == abc_id]
    assert len(abc) > 0
    assert abc["invoice_date"].max() < pd.Timestamp(data.plan.churn_start)


def test_price_increase_applied(data: GeneratedData) -> None:
    t = data.tables
    group_ids = t["PRODUCTS"].query("product_group == @PRICE_INCREASE_GROUP")["product_id"]
    prices = t["PRODUCT_PRICE_HISTORY"]
    at_increase = prices[prices["product_id"].isin(group_ids) & (prices["valid_from"] == pd.Timestamp(data.plan.price_increase_date))]
    assert len(at_increase) == len(group_ids)
    previous = prices[prices["product_id"].isin(group_ids) & (prices["valid_to"] == at_increase["valid_from"].iloc[0] - pd.Timedelta(days=1))]
    ratio = at_increase.set_index("product_id")["list_price"] / previous.set_index("product_id")["list_price"]
    assert ratio.between(1 + PRICE_INCREASE - 0.01, 1 + PRICE_INCREASE + 0.01).all()


def test_stock_never_negative_and_stockouts_happen(data: GeneratedData) -> None:
    moves = data.tables["STOCK_MOVEMENTS"]
    daily = moves.groupby(["product_id", "movement_date"])["quantity"].sum().groupby(level=0).cumsum()
    assert (daily >= 0).all()

    stockouts = data.events.query("event_type == 'stock_out'")
    skus = data.tables["PRODUCTS"].set_index("sku")["product_id"]
    for _, ev in stockouts.iterrows():
        balance = daily.loc[skus[ev["entity_key"]]]
        window = balance[(balance.index >= pd.Timestamp(data.plan.stockout_block_start))
                         & (balance.index <= pd.Timestamp(data.plan.stockout_block_end))]
        assert (window == 0).any(), ev["entity_key"]


def test_sales_match_stock_movements(data: GeneratedData) -> None:
    """Shipped quantity on clean posted lines equals the SALE stock movements."""
    t = data.tables
    header = t["SALES_INVOICE_HEADER"]
    copies = header.loc[header["invoice_no"].duplicated(keep="first"), "invoice_id"]
    sales = _posted_sales(data)
    original = sales[~sales["invoice_id"].isin(copies)]
    original = original[(original["quantity"] > 0) & original["product_id"].isin(t["PRODUCTS"]["product_id"])]
    shipped = original["quantity"].sum()
    moved = -t["STOCK_MOVEMENTS"].query("movement_type == 'SALE'")["quantity"].sum()
    planted_negative = data.events.query("event_type in ['dq_negative_quantity', 'dq_orphan_record']")
    # lines with planted errors are excluded above, so the difference is exactly their quantity
    affected = t["SALES_INVOICE_LINE"].set_index("invoice_line_id").loc[planted_negative["entity_key"].astype(int), "quantity"].abs().sum()
    assert moved - shipped == affected


def test_rejects_invalid_config() -> None:
    with pytest.raises(ValueError):
        generate(GeneratorConfig(end_date=date(2026, 11, 21)))  # Saturday
    with pytest.raises(ValueError):
        generate(GeneratorConfig(end_date=date(2026, 11, 22), weeks=20))
