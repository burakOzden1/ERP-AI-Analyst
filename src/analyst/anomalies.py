"""Weekly anomaly detection on customers, products, categories and regions.

Every series is compared with its own average of the 12 weeks before, over 1 week (sudden
changes) and 3 weeks (lasting ones). What the rest of the company did in the same weeks is
taken out first, so a public holiday does not flag everybody. Two detectors then judge it:

- Rule: a robust z-score, the gap divided by how much that entity normally varies.
- IsolationForest: an unsupervised model that scores how unusual the whole pattern is.

A very large z-score is enough by itself; a smaller one needs the model to agree.
Neighbouring weeks of one entity are merged into a single alert.

Usage:
    uv run python -m analyst.anomalies             # find, print and save to dw
    uv run python -m analyst.anomalies --dry-run
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sqlalchemy import Engine, text

from analyst.config import get_engine
from analyst.history import History, from_db, weekly

BASE_WEEKS = 12
SPREAD_WEEKS = 52
WARMUP_WEEKS = 30  # an entity needs this much history before it can be judged
LASTING_WEEKS = 3
FEATURES = ["z", "gap", "spread", "log_level", "active_share"]


@dataclass(frozen=True)
class Level:
    name: str
    key: str
    windows: tuple[int, ...]
    min_impact_usd: float  # smaller gaps are not worth a manager's time
    min_spread: float  # floor for the normal variation, so quiet series are not oversensitive
    measure: str = "quantity"


# Single weeks of one customer or product are mostly chance (an order placed a few days later),
# so those levels only look at lasting changes. Regions are judged on the number of orders:
# their units swing with a handful of key accounts.
LEVELS = (
    Level("customer", "customer_key", (LASTING_WEEKS,), 3000, 0.10),
    Level("product", "product_key", (LASTING_WEEKS,), 2000, 0.10),
    Level("category", "category", (1, LASTING_WEEKS), 5000, 0.04),
    Level("region", "region_key", (1, LASTING_WEEKS), 5000, 0.04, measure="orders"),
)


MODEL_SHARE = 0.02  # share of weeks the IsolationForest may call unusual


@dataclass(frozen=True)
class Thresholds:
    z_alone: float
    z_with_model: float


# With hundreds of customers and products some large gaps appear by chance every week, so they
# need stronger evidence than the handful of regions and categories. Chosen on seeds 1-4, not on
# the demo data (see `evaluate`).
THRESHOLDS = {"customer": Thresholds(5.0, 4.0), "product": Thresholds(5.0, 4.0),
              "category": Thresholds(4.5, 3.0), "region": Thresholds(4.5, 3.0)}


def weekly_scores(history: History, level: Level, window: int) -> pd.DataFrame:
    """One row per entity and week: how far the last `window` weeks are from normal."""
    if level.key == "category":
        sales = history.sales.merge(history.products[["product_key", "category"]], on="product_key")
        history = replace(history, sales=sales)
    units = weekly(history, level.key, level.measure)  # for regions: orders
    revenue = weekly(history, level.key, "net_amount")
    if -1 in units.columns:  # the "Unknown" member
        units, revenue = units.drop(columns=-1), revenue.drop(columns=-1)

    def ratio(m: pd.DataFrame) -> pd.DataFrame:
        now = m.rolling(window).mean()
        return now / m.rolling(BASE_WEEKS).mean().shift(window)

    others = units.rsub(units.sum(axis=1), axis=0)
    expected = units.rolling(BASE_WEEKS).mean().shift(window) * ratio(others)
    # Square roots even out the noise of small and large series; -1 means "nothing sold".
    gap = np.sqrt(units.rolling(window).mean() / expected.where(expected > 0)) - 1
    center = gap.rolling(SPREAD_WEEKS, min_periods=BASE_WEEKS).median().shift(window)
    spread = (gap - center).abs().rolling(SPREAD_WEEKS, min_periods=BASE_WEEKS).median().shift(window) * 1.4826
    spread = spread.clip(lower=level.min_spread)
    price = (revenue.rolling(BASE_WEEKS).sum() / units.rolling(BASE_WEEKS).sum()).shift(window)
    frames = {
        "z": (gap - center) / spread, "gap": gap, "spread": spread, "units": units.rolling(window).sum(),
        "expected_units": expected * window, "impact_usd": (units.rolling(window).sum() - expected * window) * price,
        "active_share": (units > 0).rolling(BASE_WEEKS).mean().shift(window),
        "log_level": np.log1p(expected),
    }
    out = pd.DataFrame({k: f.stack() for k, f in frames.items()}).dropna()
    out = out.rename_axis(["week_index", "entity"]).reset_index()
    out.insert(0, "window", window)
    out.insert(0, "level", level.name)
    return out[out["week_index"] >= history.first_week + WARMUP_WEEKS]


def score_all(history: History) -> pd.DataFrame:
    """Scores of every level and window, with the IsolationForest rank (0 = most unusual)."""
    parts = []
    for level in LEVELS:
        for window in level.windows:
            s = weekly_scores(history, level, window)
            model = IsolationForest(n_estimators=200, random_state=0).fit(s[FEATURES])
            s["model_rank"] = pd.Series(model.score_samples(s[FEATURES]), index=s.index).rank(pct=True)
            s["big_enough"] = s["impact_usd"].abs() >= level.min_impact_usd
            parts.append(s)
    return pd.concat(parts, ignore_index=True)


def detect(scores: pd.DataFrame, thresholds: dict[str, Thresholds] = THRESHOLDS) -> pd.DataFrame:
    """Apply both detectors and keep the flagged weeks."""
    z = scores["z"].abs()
    rule = z >= scores["level"].map({k: t.z_alone for k, t in thresholds.items()})
    both = (z >= scores["level"].map({k: t.z_with_model for k, t in thresholds.items()})) & (scores["model_rank"] <= MODEL_SHARE)
    # A customer who buys more than usual is good news, not something to chase.
    relevant = scores["big_enough"] & ~((scores["level"] == "customer") & (scores["z"] > 0))
    out = scores[(rule | both) & relevant].copy()
    out["direction"] = np.where(out["z"] < 0, "drop", "spike")
    out["detector"] = np.select([rule[out.index] & both[out.index], rule[out.index]], ["rule + model", "rule"], "model-assisted")
    return out


def merge_alerts(flags: pd.DataFrame) -> pd.DataFrame:
    """One alert per entity, direction and run of neighbouring weeks."""
    rows = []
    for (level, entity, direction), g in flags.groupby(["level", "entity", "direction"]):
        g = g.sort_values("week_index")
        run = (g["week_index"].diff() > 2).cumsum()
        for _, r in g.groupby(run):
            worst = r.loc[r["z"].abs().idxmax()]
            rows.append({
                "level": level, "entity": entity, "direction": direction,
                # A 3-week window that ends in week w already covers w-2.
                "first_week": int((r["week_index"] - r["window"] + 1).min()), "last_week": int(r["week_index"].max()),
                "z": float(worst["z"]), "units": float(worst["units"]), "expected_units": float(worst["expected_units"]),
                "impact_usd": float(worst["impact_usd"]), "detector": worst["detector"],
            })
    return pd.DataFrame(rows, columns=["level", "entity", "direction", "first_week", "last_week", "z", "units",
                                       "expected_units", "impact_usd", "detector"])


def find_anomalies(history: History) -> pd.DataFrame:
    return merge_alerts(detect(score_all(history)))


def to_table(alerts: pd.DataFrame, history: History) -> pd.DataFrame:
    """Alerts with names and dates, newest and largest first (dw.ANOMALIES)."""
    names = {
        "customer": history.customers.set_index("customer_key")["customer_name"],
        "product": history.products.set_index("product_key")["product_name"],
        "region": history.regions.set_index("region_key")["region_name"],
    }
    measure = {level.name: "orders" if level.measure == "orders" else "units" for level in LEVELS}
    start = history.weeks["week_start"]
    out = pd.DataFrame({
        "level": alerts["level"],
        "entity_name": [names[a.level].loc[a.entity] if a.level in names else a.entity for a in alerts.itertuples()],
        "direction": alerts["direction"],
        "first_week_start": alerts["first_week"].map(start),
        "last_week_start": alerts["last_week"].map(start),
        "is_open": alerts["last_week"] == history.last_week,
        "measure": alerts["level"].map(measure),
        "actual": alerts["units"].round(1), "expected": alerts["expected_units"].round(1),
        "impact_usd": alerts["impact_usd"].round(2), "z_score": alerts["z"].round(2), "detector": alerts["detector"],
    })
    out = out.sort_values(["last_week_start", "impact_usd"], ascending=[False, True], key=lambda c: -c.abs() if c.name == "impact_usd" else c)
    out.insert(0, "anomaly_id", np.arange(1, len(out) + 1))
    return out.reset_index(drop=True)


def save(table: pd.DataFrame, engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM dw.ANOMALIES"))
        table.to_sql("ANOMALIES", conn, schema="dw", if_exists="append", index=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Find unusual weeks in the last year.")
    parser.add_argument("--dry-run", action="store_true", help="print only, save nothing")
    args = parser.parse_args()
    engine = get_engine()
    with engine.connect() as conn:
        history = from_db(conn)
    table = to_table(find_anomalies(history), history)
    for a in table.itertuples():
        print(f"  {a.first_week_start:%Y-%m-%d}..{a.last_week_start:%Y-%m-%d} {'OPEN' if a.is_open else '    '} "
              f"{a.level:<9}{a.entity_name:<36}{a.direction:<6} {a.actual:>8,.0f} vs {a.expected:>8,.0f} {a.measure:<7}"
              f"{a.impact_usd:>10,.0f} USD  {a.detector}")
    if not args.dry_run:
        save(table, engine)
        print(f"Saved {len(table)} anomalies to dw.ANOMALIES.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
