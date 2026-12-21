"""Measures the ML layer: forecast error, and how many planted events were caught.

Settings were chosen on data sets generated with seeds 1-4. The demo data (seed 42) is the
final exam: it was scored once the settings were frozen. Data sets are generated in memory,
so no database is needed and anybody can reproduce eval/results.md.

Usage:
    uv run python -m analyst.evaluate
"""

from __future__ import annotations

import gc
from pathlib import Path

import pandas as pd

from analyst.anomalies import WARMUP_WEEKS, find_anomalies, to_table
from analyst.etl import transform
from analyst.forecast import BACKTEST_ORIGINS, HORIZON, accuracy, backtest, make_forecast, stock_outlook
from analyst.generate_data import GeneratorConfig, generate
from analyst.history import History, from_tables
from analyst.pvm import RISK_COVER_DAYS

DEMO_SEED = 42
DEV_SEEDS = (1, 2, 3, 4)
REPORT_FILE = Path(__file__).resolve().parents[2] / "eval" / "results.md"

# planted event -> direction the detector should report
DETECTABLE = {"customer_churn": "drop", "stock_out": "drop", "campaign_spike": "spike", "region_drop": "drop"}
AFTERMATH_WEEKS = 15  # 12-week baseline + 3-week window: how long an event distorts the comparison


def entity_keys(history: History) -> dict[str, dict]:
    """Business code -> warehouse key, per level."""
    return {
        "customer": dict(zip(history.customers["customer_code"], history.customers["customer_key"])),
        "product": dict(zip(history.products["sku"], history.products["product_key"])),
        "region": dict(zip(history.regions["region_code"], history.regions["region_key"])),
        "category": {c: c for c in history.products["category"].unique()},
    }


def with_weeks(events: pd.DataFrame, history: History) -> pd.DataFrame:
    """Planted events the detector is responsible for, with their first and last week."""
    ev = events[events["event_type"].isin(DETECTABLE)].copy()
    starts = history.weeks["week_start"]
    week_of = lambda d: int(starts[starts <= pd.Timestamp(d)].index.max())  # noqa: E731
    ev["first_week"], ev["last_week"] = ev["start_date"].map(week_of), ev["end_date"].map(week_of)
    keys = entity_keys(history)
    ev["entity"] = [keys[t][k] for t, k in zip(ev["entity_type"], ev["entity_key"])]
    return ev


def grade(alerts: pd.DataFrame, events: pd.DataFrame, history: History) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Label alerts (hit / side effect / other) and mark which events were caught.

    hit          the planted entity, in the planted weeks, in the right direction
    side effect  the same event seen elsewhere: a product inside the promoted category, or the
                 entity returning to normal while the event still distorts its 12-week baseline
    other        everything else; counted as a false alarm although the data did move
    """
    ev = with_weeks(events, history)
    category = history.products.set_index("product_key")["category"]
    labels, caught = [], set()
    for a in alerts.itertuples():
        label = "other"
        for e in ev.itertuples():
            same = a.level == e.entity_type and a.entity == e.entity
            overlap = a.first_week <= e.last_week and a.last_week >= e.first_week
            if same and overlap and a.direction == DETECTABLE[e.event_type]:
                label = "hit"
                caught.add(e.Index)
                break
            aftermath = same and e.last_week < a.last_week <= e.last_week + AFTERMATH_WEEKS
            inside = (e.entity_type == "category" and a.level == "product" and overlap
                      and category.get(a.entity) == e.entity)
            if aftermath or inside:
                label = "side effect"
        labels.append(label)
    return alerts.assign(label=labels), ev.assign(caught=ev.index.isin(caught))


def precision_recall(graded: pd.DataFrame, events: pd.DataFrame) -> dict[str, float]:
    hits, side = (int((graded["label"] == x).sum()) for x in ("hit", "side effect"))
    return {
        "alerts": len(graded), "hits": hits, "side_effects": side, "other": len(graded) - hits - side,
        "events": len(events), "caught": int(events["caught"].sum()),
        "precision": hits / len(graded) if len(graded) else 0.0,
        "precision_with_side_effects": (hits + side) / len(graded) if len(graded) else 0.0,
        "recall": float(events["caught"].mean()),
    }


def grade_stock_risk(outlook: pd.DataFrame, events: pd.DataFrame, history: History) -> dict[str, int]:
    planted = {entity_keys(history)["product"][k] for k in events.loc[events["event_type"] == "stock_risk", "entity_key"]}
    flagged = set(outlook.loc[outlook["is_at_risk"], "product_key"])
    return {"planted": len(planted), "flagged": len(flagged), "caught": len(planted & flagged)}


def grade_data_quality(issues: pd.DataFrame, events: pd.DataFrame) -> dict[str, int]:
    """Planted data errors found by the ETL checks, and findings that match no planted error."""
    planted = events[events["event_type"].str.startswith("dq_")]
    want = {(t.removeprefix("dq_"), str(k)) for t, k in zip(planted["event_type"], planted["entity_key"])}
    key = issues["invoice_no"].where(issues["issue_type"] == "duplicate_invoice", issues["record_key"]).astype(str)
    found = set(zip(issues["issue_type"], key))
    return {"planted": len(want), "caught": len(want & found), "extra": len(found - want)}


def run_seed(seed: int) -> dict:
    data = generate(GeneratorConfig(seed=seed))
    tables = transform(data.tables)
    history = from_tables(tables)
    dq = grade_data_quality(tables["DQ_ISSUES"], data.events)
    del tables
    events = data.events
    del data
    gc.collect()
    alerts, caught = grade(find_anomalies(history), events, history)
    outlook = stock_outlook(history, make_forecast(history))
    return {
        "seed": seed, "accuracy": accuracy(backtest(history)), "anomalies": precision_recall(alerts, caught),
        "events": caught, "alerts": to_table(alerts, history), "labels": alerts["label"].value_counts().to_dict(),
        "stock_risk": grade_stock_risk(outlook, events, history), "data_quality": dq,
        "scan_weeks": history.last_week - history.first_week - WARMUP_WEEKS + 1,
    }


def _accuracy_table(a: pd.DataFrame) -> list[str]:
    lines = ["| Method | Weekly WAPE | Weekly MAPE | 8-week total WAPE | 8-week total MAPE | Bias |", "|---|---|---|---|---|---|"]
    for name, r in a.iterrows():
        lines.append(f"| {name} | {r.weekly_wape:.1%} | {r.weekly_mape:.1%} | {r.total_wape:.1%} | {r.total_mape:.1%} | {r.bias:+.1%} |")
    return lines


def write_report(demo: dict, dev: list[dict]) -> None:
    a, ref = demo["anomalies"], demo["accuracy"]
    model, last_year = ref.loc["LightGBM forecast"], ref.loc["Same week last year"]
    recent = ref.loc["Average of last 4 weeks"]
    runs = [demo, *dev]
    lines = [
        "# Measured results",
        "",
        "Reproduce with `uv run python -m analyst.evaluate` (no database needed). All data is synthetic.",
        "Settings were chosen on seeds 1-4 and frozen before the demo data (seed 42) was scored.",
        "",
        "## Demand forecast",
        "",
        f"Backtest on the last {max(BACKTEST_ORIGINS)} weeks: {len(BACKTEST_ORIGINS)} forecasts of {HORIZON} weeks, each made only with "
        "the data known at that time. Weeks in which a product was mostly out of stock are not scored.",
        "",
        *_accuracy_table(ref),
        "",
        f"Weekly WAPE is {1 - model.weekly_wape / last_year.weekly_wape:.0%} lower than the same-week-last-year reference "
        f"and {1 - model.weekly_wape / recent.weekly_wape:.0%} lower than the 4-week average.",
        "",
        "WAPE = total absolute error / total units. MAPE averages the percentage error of every product, so it is dominated by "
        "products that sell a few units a week (1 sold instead of 3 forecast is a 200% error). Read WAPE for planning.",
        "",
        "## Anomaly detection",
        "",
        f"- Caught **{a['caught']} of {a['events']}** planted events (recall {a['recall']:.0%}).",
        f"- {a['alerts']} alerts in the {demo['scan_weeks']}-week scan: {a['hits']} hits, {a['side_effects']} side effects of a planted event, "
        f"{a['other']} others. Precision {a['precision']:.0%}.",
        "- \"Others\" count as false alarms, although the numbers did move: random large orders and seasonal turns.",
        "",
        "| Planted event | Entity | Caught |",
        "|---|---|---|",
        *[f"| {e.event_type} | {e.entity_name} | {'yes' if e.caught else '**no**'} |" for e in demo["events"].itertuples()],
        "",
        "Not measured here: the planted price increase (no detector looks at prices), and data errors, which the ETL checks "
        "catch separately.",
        "",
        "## Stock-out risk",
        "",
        f"Products that run out within {RISK_COVER_DAYS} days according to the forecast: {demo['stock_risk']['flagged']} flagged; "
        f"{demo['stock_risk']['caught']} of the {demo['stock_risk']['planted']} planted ones are among them.",
        "",
        "## Data quality checks",
        "",
        f"The ETL checks found **{demo['data_quality']['caught']} of {demo['data_quality']['planted']}** planted data errors "
        f"(negative quantities, missing prices, orphan rows, duplicate invoices), with {demo['data_quality']['extra']} findings "
        "that match no planted error.",
        "",
        "## Run time",
        "",
        "Measured separately because it needs the database: [run_times.md](run_times.md).",
        "",
        "## Same settings on other data sets",
        "",
        "| Seed | Role | Weekly WAPE (model / last year) | Events caught | Alerts | Precision | Stock risks caught | Data errors caught |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        acc, an, risk = r["accuracy"], r["anomalies"], r["stock_risk"]
        lines.append(
            f"| {r['seed']} | {'final test' if r['seed'] == DEMO_SEED else 'tuning'} "
            f"| {acc.loc['LightGBM forecast', 'weekly_wape']:.1%} / {acc.loc['Same week last year', 'weekly_wape']:.1%} "
            f"| {an['caught']} / {an['events']} | {an['alerts']} | {an['precision']:.0%} | {risk['caught']} / {risk['planted']} "
            f"| {r['data_quality']['caught']} / {r['data_quality']['planted']} |")
    lines += [
        "",
        "## Limits",
        "",
        "- The data is synthetic and every seed plants the same kinds of events at similar times, so real data will be harder.",
        "- Six events are a small exam: one miss would move recall by 17 points.",
    ]
    REPORT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    runs = {}
    for seed in (*DEV_SEEDS, DEMO_SEED):
        runs[seed] = run_seed(seed)
        print(f"seed {seed}: {runs[seed]['anomalies']}", flush=True)
    write_report(runs[DEMO_SEED], [runs[s] for s in DEV_SEEDS])
    print(f"Report: {REPORT_FILE.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
