"""Forecast, stock outlook, anomaly detection and their grading. No database needed."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from analyst.anomalies import find_anomalies, merge_alerts, to_table
from analyst.etl import transform
from analyst.evaluate import grade, grade_data_quality, precision_recall
from analyst.forecast import HORIZON, accuracy, demand_matrix, features_at, make_forecast, stock_outlook
from analyst.generate_data import GeneratorConfig, generate
from analyst.history import History, from_tables


@pytest.fixture(scope="module")
def generated():
    data = generate(GeneratorConfig(seed=11, n_customers=80, n_products=80, n_reps=8))
    tables = transform(data.tables)
    return from_tables(tables), data.events, grade_data_quality(tables["DQ_ISSUES"], data.events)


@pytest.fixture(scope="module")
def history(generated) -> History:
    return generated[0]


# ---------------------------------------------------------------- forecast

def test_features_never_look_into_the_future(history) -> None:
    demand = demand_matrix(history)
    origin = history.last_week - 10
    changed = demand.copy()
    changed.loc[origin + 1 :] = 9999.0
    pd.testing.assert_frame_equal(features_at(demand, history, origin), features_at(changed, history, origin))


def test_forecast_covers_the_horizon_and_is_positive(history) -> None:
    f = make_forecast(history)
    assert sorted(f["horizon"].unique()) == list(range(1, HORIZON + 1))
    assert f["week_index"].min() == history.last_week + 1
    assert (f["forecast"] > 0).all() and f.notna().all().all()
    assert not f.duplicated(["product_key", "week_index"]).any()


def test_weeks_without_stock_are_not_read_as_low_demand(history) -> None:
    out = history.stock[history.stock["is_stockout"]].groupby(["week_index", "product_key"]).size()
    week, product = out[out >= 6].index[0]
    assert np.isnan(demand_matrix(history).loc[week, product])


def test_accuracy_on_known_numbers() -> None:
    r = pd.DataFrame({"product_key": 1, "week_index": [11, 12], "horizon": [1, 2], "actual": [10.0, 20.0],
                      "forecast": [12.0, 16.0], "last_year": [10.0, 20.0], "recent_average": [0.0, 0.0]})
    a = accuracy(r)
    assert a.loc["LightGBM forecast", "weekly_wape"] == pytest.approx(6 / 30)
    assert a.loc["LightGBM forecast", "weekly_mape"] == pytest.approx(0.2)
    assert a.loc["LightGBM forecast", "total_wape"] == pytest.approx(2 / 30)
    assert a.loc["Same week last year", "weekly_wape"] == 0


def test_stock_outlook_skips_sundays(history) -> None:
    product = history.products["product_key"].iloc[0]
    last_key = history.stock["date_key"].max()
    forecast = pd.DataFrame({"product_key": product, "horizon": range(1, HORIZON + 1), "forecast": 60.0})  # 10 a day

    def days(units: int) -> float:
        stock = pd.DataFrame({"date_key": [last_key], "product_key": [product], "closing_qty": [units]})
        return stock_outlook(replace(history, stock=stock), forecast)["days_to_stockout"].iloc[0]

    assert days(0) == 0
    assert days(60) == 6  # Monday to Saturday
    assert days(61) == 8  # Sunday sells nothing, so the last unit goes on Monday
    assert np.isnan(days(10_000))


# ---------------------------------------------------------------- anomalies

def test_planted_churn_and_campaign_are_found(generated) -> None:
    history, events, _ = generated
    graded, caught = grade(find_anomalies(history), events, history)
    found = caught.groupby("event_type")["caught"].all()
    assert found["customer_churn"] and found["campaign_spike"]
    assert precision_recall(graded, caught)["hits"] >= 2


def test_table_has_names_and_open_flag(history) -> None:
    table = to_table(find_anomalies(history), history)
    churn = table[(table["entity_name"] == "ABC Ltd.") & (table["direction"] == "drop")].iloc[0]
    assert churn["is_open"] and churn["impact_usd"] < 0
    assert table.notna().all().all()


def test_neighbouring_weeks_become_one_alert() -> None:
    flags = pd.DataFrame({"level": "region", "entity": 1, "direction": "drop", "window": 1, "week_index": [5, 6, 20],
                          "z": [-4.0, -6.0, -5.0], "units": 1.0, "expected_units": 2.0, "impact_usd": -1.0, "detector": "rule"})
    alerts = merge_alerts(flags)
    assert alerts[["first_week", "last_week", "z"]].to_numpy().tolist() == [[5, 6, -6.0], [20, 20, -5.0]]
    assert merge_alerts(flags.iloc[:0]).empty


def test_every_planted_data_error_is_found_and_nothing_else(generated) -> None:
    dq = generated[2]
    assert dq["planted"] > 0
    assert dq["caught"] == dq["planted"]
    assert dq["extra"] == 0
