"""E-mails, the pipeline's alert rules, partial weeks and the HTTP service. No database, no API call."""

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from analyst import api, pipeline
from analyst.etl import transform
from analyst.forecast import HORIZON, stock_outlook
from analyst.generate_data import GeneratorConfig, generate
from analyst.history import from_tables
from analyst.narrator import narrate
from analyst.pipeline import RunResult, StepError, critical_items
from analyst.report_email import Email, alerts_email, weekly_email

N8N = Path(__file__).resolve().parents[1] / "n8n"
FACTS = {
    "period": {"week_start": "2026-11-16", "label": "16 Nov to 22 Nov 2026", "baseline": "average of the prior 4 weeks", "baseline_weeks": 4},
    "revenue": {"last_week_usd": 125274, "baseline_usd": 140690, "change_usd": -15416, "change_pct": -11.0,
                "change_vs_prior_week_pct": -1.7, "change_vs_same_week_last_year_pct": None,
                "gross_margin_pct": 30.0, "gross_margin_change_pts": 0.1},
    "why": {"price_effect_usd": -64, "volume_effect_usd": -14980, "mix_effect_usd": -372, "main_effect": "volume",
            "main_effect_share_of_change_pct": 97.2},
    **{group: {"largest_declines": [{"name": name, "last_week_usd": 100, "baseline_usd": 300, "change_usd": -200, "region": "West",
                                     "share_of_all_declines_pct": 100.0}], "largest_gains": []}
       for group, name in (("customers", "Smith & <b>Sons</b>"), ("products", "Green Tea"), ("regions", "West"))},
    "lapsed_customers": [{"name": "ABC Ltd.", "region": "North", "weeks_without_purchase_weeks": 6, "avg_weekly_revenue_before_usd": 16815}],
    "stock_risk": {"cover_threshold_days": 10, "products_at_risk": 1, "products_at_risk_with_cover_below_lead_time": 1,
                   "products": [{"name": "Green Tea", "sku": "GT-1", "stock_units": 60, "avg_daily_sales_units": 10.0,
                                 "cover_days": 6.0, "lead_time_days": 14}]},
}
OUTLOOK = pd.DataFrame({
    "sku": ["GT-1", "CO-1", "JU-1"], "product_name": ["Green Tea", "Cola", "Juice"], "stock_units": [60, 80, 900],
    "days_to_stockout": [6.0, 8.0, None], "stockout_date": pd.to_datetime(["2026-11-28", "2026-11-30", None]),
    "lead_time_days": [14.0, 5.0, 9.0], "is_at_risk": [True, True, False], "order_now": [True, False, False],
})
ANOMALIES = pd.DataFrame({
    "level": ["customer", "region", "product"], "entity_name": ["ABC Ltd.", "East", "Cola"],
    "direction": ["drop", "spike", "drop"], "is_open": [True, True, False], "measure": ["units", "orders", "units"],
    "actual": [0.0, 311.0, 5.0], "expected": [13826.0, 218.0, 90.0], "impact_usd": [-57062.0, 42488.0, -900.0],
})
AUDIT = {"data_through": pd.Timestamp("2026-11-22"), "source_lines": 1000, "excluded_lines": 24, "issue_count": 10}


@pytest.fixture()
def weekly() -> Email:
    return weekly_email(FACTS, narrate(FACTS, None), OUTLOOK, ANOMALIES, AUDIT)


# ---------------------------------------------------------------- e-mails

def test_weekly_email_shows_the_calculated_figures(weekly) -> None:
    assert weekly.subject == "Weekly sales report: revenue down 11.0%, 1 product at stock risk (16 Nov to 22 Nov 2026)"
    for expected in ("$125,274", "−11.0%", "−$14,980", "ABC Ltd.", "6 weeks", "28 Nov 2026", "Order now", "data through 22 Nov 2026"):
        assert expected in weekly.html
    assert "n/a" in weekly.html  # no figure for last year: say so instead of failing


def test_names_are_escaped(weekly) -> None:
    assert "<b>Sons</b>" not in weekly.html
    assert "Smith &amp; &lt;b&gt;Sons&lt;/b&gt;" in weekly.html


def test_standard_text_is_marked(weekly) -> None:
    assert "no checked AI commentary" in weekly.html


# ---------------------------------------------------------------- alerts

def test_only_late_orders_and_open_drops_are_critical() -> None:
    stock, drops = critical_items(OUTLOOK, ANOMALIES)
    assert list(stock["sku"]) == ["GT-1"]
    assert list(drops["entity_name"]) == ["ABC Ltd."]
    email = alerts_email(stock, drops, AUDIT["data_through"])
    assert email.subject == "Daily alert: 2 items to act on"
    assert "East" not in email.html


def test_no_mail_without_alerts() -> None:
    assert alerts_email(OUTLOOK.iloc[:0], ANOMALIES.iloc[:0], AUDIT["data_through"]) is None


# ---------------------------------------------------------------- partial weeks

def test_a_running_week_is_not_read_as_a_drop() -> None:
    source = generate(GeneratorConfig(seed=11, n_customers=80, n_products=80, n_reps=8)).tables
    full = from_tables(transform(source))
    wednesday = full.weeks.loc[full.last_week, "week_start"] + pd.Timedelta(days=2)
    cut = {}
    headers = source["SALES_INVOICE_HEADER"]
    kept = headers[pd.to_datetime(headers["invoice_date"]) <= wednesday]
    for name, table in source.items():
        if name == "SALES_INVOICE_HEADER":
            table = kept
        elif name == "SALES_INVOICE_LINE":
            table = table[table["invoice_id"].isin(kept["invoice_id"]) | ~table["invoice_id"].isin(headers["invoice_id"])]
        elif name == "STOCK_MOVEMENTS":
            table = table[pd.to_datetime(table["movement_date"]) <= wednesday]
        cut[name] = table
    history = from_tables(transform(cut))
    assert history.last_week == full.last_week - 1

    # Stock is Wednesday's, so the run-out date counts from Wednesday.
    product = history.products["product_key"].iloc[0]
    last_key = int(f"{wednesday:%Y%m%d}")
    assert history.stock["date_key"].max() == last_key
    history.stock.loc[(history.stock["date_key"] == last_key) & (history.stock["product_key"] == product), "closing_qty"] = 20
    demand = pd.DataFrame({"product_key": product, "horizon": range(1, HORIZON + 1), "forecast": 60.0})  # 10 a day
    row = stock_outlook(history, demand).iloc[0]
    assert row["days_to_stockout"] == 2 and row["stockout_date"] == wednesday + pd.Timedelta(days=2)


# ---------------------------------------------------------------- service

@pytest.fixture()
def client() -> TestClient:
    return TestClient(api.app)


def test_browser_visitors_get_an_explanation(client) -> None:
    answer = client.get("/")
    assert answer.status_code == 200 and "localhost:5678" in answer.text


def test_weekly_endpoint_returns_the_mail(client, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(api, "run_weekly", lambda use_ai: calls.append(use_ai) or RunResult(Email("S", "<p>x</p>"), {"etl": 1.0}, "m"))
    body = client.post("/run-weekly").json()
    assert (body["send"], body["subject"], body["html"], body["commentary_by"]) == (True, "S", "<p>x</p>", "m")
    client.post("/run-weekly?use_ai=false")
    assert calls == [True, False]


def test_daily_endpoint_says_do_not_send(client, monkeypatch) -> None:
    monkeypatch.setattr(api, "run_daily_alerts", lambda: RunResult(None, {"etl": 1.0}))
    assert client.post("/run-daily-alerts").json()["send"] is False


def test_failure_hides_details_and_frees_the_lock(client, monkeypatch) -> None:
    def broken(engine):
        raise RuntimeError("secret connection string")

    monkeypatch.setattr(pipeline, "etl", SimpleNamespace(run=broken))
    monkeypatch.setattr(pipeline, "get_engine", lambda: None)
    for _ in range(2):  # the second call must not be refused as "in progress"
        answer = client.post("/run-daily-alerts")
        assert answer.status_code == 500
        assert "etl" in answer.json()["detail"] and "secret" not in answer.text


def test_two_runs_cannot_overlap(client) -> None:
    with api._running:
        assert client.post("/run-weekly").status_code == 409


def test_step_error_names_the_step() -> None:
    with pytest.raises(StepError, match="forecast"), pipeline._step("forecast", {}):
        raise ValueError("boom")


# ---------------------------------------------------------------- n8n workflows

@pytest.mark.parametrize("name", ["weekly_report", "daily_alerts"])
def test_workflow_calls_the_api_and_holds_no_address(name) -> None:
    workflow = json.loads((N8N / f"{name}.json").read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in workflow["nodes"]}
    url = nodes["Run analyst"]["parameters"]["url"]
    assert url.removeprefix("http://127.0.0.1:8000") in api.app.openapi()["paths"]
    mails = [n for n in workflow["nodes"] if n["type"].endswith(".gmail")]
    assert len(mails) == 2
    assert all(n["parameters"]["sendTo"] == "REPLACE_WITH_YOUR_TEST_ADDRESS" and "credentials" not in n for n in mails)
    targets = {c["node"] for links in workflow["connections"].values() for out in links["main"] for c in out}
    assert targets | {"Schedule"} == set(nodes)
