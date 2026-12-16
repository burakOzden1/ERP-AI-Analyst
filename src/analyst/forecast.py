"""Demand forecast per product for the next 8 weeks, and the day each product runs out.

One LightGBM model is trained on all products together. For every past week it learns how
the next 8 weeks compared with the product's recent level, using the recent trend, the same
weeks of last year and the time of year. It is compared with two simple references:
the same week last year, and the average of the last 4 weeks.

Weeks in which a product was out of stock show what was available, not what was wanted:
short gaps are scaled up, long ones are left out of training and scoring.

Usage:
    uv run python -m analyst.forecast              # forecast, stock outlook, save to dw
    uv run python -m analyst.forecast --dry-run    # print only
    uv run python -m analyst.forecast --backtest   # accuracy on past weeks
"""

from __future__ import annotations

import argparse
import warnings
from datetime import datetime

import lightgbm as lgb
import numpy as np
import pandas as pd
from sqlalchemy import Engine, text

from analyst.config import get_engine
from analyst.history import History, from_db, weekly
from analyst.pvm import RISK_COVER_DAYS

HORIZON = 8
MIN_HISTORY_WEEKS = 8  # younger products have no reliable level yet
SELLING_DAYS = 6  # nothing is sold on Sundays
MAX_OUT_DAYS = 3  # more stock-out days than this: the week says nothing about demand
BACKTEST_ORIGINS = (24, 16, 8)  # weeks before the end; together they cover the last 24 weeks
FEATURES = ["horizon", "m4_ratio", "m13_ratio", "m26_ratio", "last_ratio", "ly_ratio", "ly_level_ratio",
            "log_level", "volatility", "age", "sin", "cos", "category"]
PARAMS = dict(objective="poisson", learning_rate=0.04, num_leaves=15, min_child_samples=200, subsample=0.8,
              subsample_freq=1, colsample_bytree=0.8, reg_lambda=5.0, n_estimators=250, random_state=0,
              n_jobs=4, verbose=-1)


def demand_matrix(history: History) -> pd.DataFrame:
    """Weekly units per product, corrected for stock-outs (NaN = unknown, or not on sale yet)."""
    units = weekly(history, "product_key").reindex(columns=history.products["product_key"], fill_value=0.0)
    out = history.stock[history.stock["is_stockout"]].groupby(["week_index", "product_key"]).size().unstack()
    out = out.reindex(index=units.index, columns=units.columns).fillna(0).clip(upper=SELLING_DAYS)
    demand = units * SELLING_DAYS / (SELLING_DAYS - out.where(out <= MAX_OUT_DAYS, 0))
    demand = demand.mask(out > MAX_OUT_DAYS)
    # Weeks before the first sale are "not launched", not zero demand.
    return demand.where((units > 0).cumsum() > 0)


def _mean(a: np.ndarray) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns
        return np.nanmean(a, axis=0)


@np.errstate(divide="ignore", invalid="ignore")  # 0/0 ratios become NaN, which the model accepts
def features_at(demand: pd.DataFrame, history: History, origin: int) -> pd.DataFrame:
    """One row per product and horizon, using only what was known at the end of week `origin`."""
    first = int(demand.index[0])
    d = demand.to_numpy()
    o = origin - first

    def window(lo: int, hi: int) -> np.ndarray:
        """Mean over weeks lo..hi (inclusive, relative to the first week); NaN when there are none."""
        lo, hi = max(lo, 0), min(hi, o)
        return _mean(d[lo : hi + 1]) if hi >= lo else np.full(d.shape[1], np.nan)

    level = window(o - 7, o)
    recent = d[max(o - 12, 0) : o + 1]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        volatility = np.nanstd(recent, axis=0) / np.nanmean(recent, axis=0)
    age = (~np.isnan(d[: o + 1])).sum(axis=0)
    ly_level = window(o - 59, o - 52) if o >= 52 else np.full(d.shape[1], np.nan)
    category = pd.Categorical(history.products["category"], categories=sorted(history.products["category"].unique()))
    start = history.weeks["week_start"]
    blocks = []
    for h in range(1, HORIZON + 1):
        day = (start.loc[origin] + pd.Timedelta(weeks=h)).day_of_year
        ly = window(o + h - 53, o + h - 51) if o + h - 53 >= 0 else np.full(d.shape[1], np.nan)
        exact_ly = d[o + h - 52] if o + h - 52 >= 0 else np.full(d.shape[1], np.nan)
        blocks.append(pd.DataFrame({
            "product_key": demand.columns, "week_index": origin + h, "horizon": h, "level": level,
            "m4": window(o - 3, o), "last_year": exact_ly,
            "m4_ratio": window(o - 3, o) / level, "m13_ratio": window(o - 12, o) / level,
            "m26_ratio": window(o - 25, o) / level, "last_ratio": d[o] / level,
            "ly_ratio": ly / ly_level, "ly_level_ratio": ly / level, "log_level": np.log(np.maximum(level, 1e-9)),
            "volatility": volatility, "age": np.minimum(age, 53),
            "sin": np.sin(2 * np.pi * day / 365.25), "cos": np.cos(2 * np.pi * day / 365.25), "category": category,
        }))
    out = pd.concat(blocks, ignore_index=True)
    # Products still selling at the origin, with enough history for a level.
    discontinued = history.products["discontinued_date"].to_numpy()
    week_end = start.loc[origin] + pd.Timedelta(days=6)
    alive = (age >= MIN_HISTORY_WEEKS) & (level > 0) & (pd.isna(discontinued) | (discontinued > np.datetime64(week_end)))
    return out[np.tile(alive, HORIZON)].replace([np.inf, -np.inf], np.nan).reset_index(drop=True)


def training_rows(demand: pd.DataFrame, history: History, last_known: int) -> pd.DataFrame:
    """Every past origin whose target week is already known at `last_known`."""
    first = int(demand.index[0])
    actual = demand.stack().rename("actual").rename_axis(["week_index", "product_key"]).reset_index()
    rows = pd.concat([features_at(demand, history, o) for o in range(first + MIN_HISTORY_WEEKS, last_known)])
    rows = rows[rows["week_index"] <= last_known]
    return rows.merge(actual, on=["week_index", "product_key"]).dropna(subset=["actual"])


def fit(rows: pd.DataFrame) -> lgb.LGBMRegressor:
    # Poisson with the recent level as starting point: the trees only learn the change from it.
    return lgb.LGBMRegressor(**PARAMS).fit(rows[FEATURES], rows["actual"], init_score=np.log(rows["level"]))


def predict(model: lgb.LGBMRegressor, rows: pd.DataFrame) -> np.ndarray:
    return rows["level"].to_numpy() * np.exp(model.predict(rows[FEATURES], raw_score=True))


def make_forecast(history: History, origin: int | None = None) -> pd.DataFrame:
    """Forecast units per product for the 8 weeks after `origin` (default: the last week)."""
    origin = origin or history.last_week
    demand = demand_matrix(history).loc[:origin]
    model = fit(training_rows(demand, history, origin))
    rows = features_at(demand, history, origin)
    rows["forecast"] = predict(model, rows)
    # References. No sales a year ago (new product): use the recent average there too.
    rows["recent_average"] = rows["m4"].fillna(rows["level"])
    rows["last_year"] = rows["last_year"].fillna(rows["recent_average"])
    return rows[["product_key", "week_index", "horizon", "forecast", "last_year", "recent_average"]]


def backtest(history: History, origins: tuple[int, ...] = BACKTEST_ORIGINS) -> pd.DataFrame:
    """Forecast past weeks with only the data known then; returns forecasts next to actuals."""
    actual = demand_matrix(history).stack().rename("actual").rename_axis(["week_index", "product_key"]).reset_index()
    runs = [make_forecast(history, history.last_week - back) for back in origins]
    return pd.concat(runs).merge(actual, on=["week_index", "product_key"])


METHODS = {"forecast": "LightGBM forecast", "last_year": "Same week last year", "recent_average": "Average of last 4 weeks"}


def accuracy(result: pd.DataFrame) -> pd.DataFrame:
    """Errors per method. MAPE skips weeks without sales; WAPE weighs every unit equally.

    8-week figures compare the total over the horizon, which is what a purchase order needs.
    """
    sold = result[result["actual"] > 0]
    result = result.assign(run=result["week_index"] - result["horizon"])
    total = result.groupby(["run", "product_key"])[["actual", *METHODS]].sum()
    total = total[total["actual"] > 0]
    out = {}
    for col, label in METHODS.items():
        out[label] = {
            "weekly_mape": float(((sold[col] - sold["actual"]).abs() / sold["actual"]).mean()),
            "weekly_wape": float((result[col] - result["actual"]).abs().sum() / result["actual"].sum()),
            "total_mape": float(((total[col] - total["actual"]).abs() / total["actual"]).mean()),
            "total_wape": float((total[col] - total["actual"]).abs().sum() / total["actual"].sum()),
            "bias": float(result[col].sum() / result["actual"].sum() - 1),
        }
    return pd.DataFrame(out).T


def stock_outlook(history: History, forecast: pd.DataFrame) -> pd.DataFrame:
    """Walk the current stock down the forecast, Monday to Saturday, until nothing is left.

    Open purchase orders are not in the data, so this is the date without any new delivery.
    Products that last longer than the 8-week forecast get no date.
    """
    last_key = history.stock["date_key"].max()
    stock = history.stock[history.stock["date_key"] == last_key].set_index("product_key")["closing_qty"].astype(float)
    last_day = pd.Timestamp(str(last_key))
    # The forecast starts on the Monday after the last complete week; skip the days already gone.
    gone = (last_day - history.weeks.loc[history.last_week, "week_start"]).days - 6
    weeks = forecast.pivot(index="product_key", columns="horizon", values="forecast")
    daily = np.repeat(weeks.to_numpy() / SELLING_DAYS, 7, axis=1)
    daily[:, 6::7] = 0  # Sundays
    daily = daily[:, gone:]
    used = daily.cumsum(axis=1)
    units = stock.reindex(weeks.index).fillna(0.0)
    empty = used >= units.to_numpy()[:, None]
    days = np.where(units <= 0, 0, np.where(empty.any(axis=1), empty.argmax(axis=1) + 1, np.nan))
    lead = history.products.set_index("product_key")["lead_time_days"].reindex(weeks.index).astype(float)
    return pd.DataFrame({
        "product_key": weeks.index, "stock_units": units.astype(int).to_numpy(), "days_to_stockout": days,
        "stockout_date": last_day + pd.to_timedelta(days, unit="D"), "lead_time_days": lead.to_numpy(),
        "is_at_risk": days < RISK_COVER_DAYS,
        "order_now": days <= lead.to_numpy(),  # a delivery ordered today would arrive too late or just in time
    })


def save(history: History, forecast: pd.DataFrame, outlook: pd.DataFrame, engine: Engine) -> None:
    """Replace dw.FORECAST_WEEKLY and dw.STOCK_OUTLOOK."""
    last_start = history.weeks.loc[history.last_week, "week_start"]
    weekly_rows = pd.DataFrame({
        "product_key": forecast["product_key"],
        "week_start_date": last_start + pd.to_timedelta(forecast["horizon"] * 7, unit="D"),
        "horizon": forecast["horizon"], "forecast_units": forecast["forecast"].round(1),
        "last_year_units": forecast["last_year"].round(1), "generated_at": datetime.now().replace(microsecond=0),
    })
    with engine.begin() as conn:
        for name, rows in (("FORECAST_WEEKLY", weekly_rows), ("STOCK_OUTLOOK", outlook.astype(object).where(outlook.notna(), None))):
            conn.execute(text(f"DELETE FROM dw.{name}"))
            rows.to_sql(name, conn, schema="dw", if_exists="append", index=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Forecast demand and stock-out dates.")
    parser.add_argument("--dry-run", action="store_true", help="print only, save nothing")
    parser.add_argument("--backtest", action="store_true", help="measure the accuracy on the last 24 weeks")
    args = parser.parse_args()
    engine = get_engine()
    with engine.connect() as conn:
        history = from_db(conn)
    if args.backtest:
        print(accuracy(backtest(history)).round(3).to_string())
        return 0
    forecast = make_forecast(history)
    outlook = stock_outlook(history, forecast)
    print(f"Forecast for {forecast['product_key'].nunique()} products, {forecast['forecast'].sum():,.0f} units in {HORIZON} weeks")
    risky = outlook[outlook["is_at_risk"]].merge(history.products[["product_key", "sku", "product_name"]], on="product_key")
    print(f"\nOut of stock within {RISK_COVER_DAYS} days without a delivery:")
    for r in risky.sort_values("days_to_stockout").itertuples():
        print(f"  {r.sku} {r.product_name:<36} {r.stock_units:>6,} units  {r.days_to_stockout:>3.0f} days  "
              f"{r.stockout_date:%Y-%m-%d}  lead time {r.lead_time_days:.0f} days")
    if not args.dry_run:
        save(history, forecast, outlook, engine)
        print("\nSaved to dw.FORECAST_WEEKLY and dw.STOCK_OUTLOOK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
