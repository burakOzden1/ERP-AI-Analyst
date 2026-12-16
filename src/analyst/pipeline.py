"""The two automated runs, from ERP data to a ready e-mail. `api` exposes them to n8n.

Weekly: ETL -> forecast -> anomalies -> price-volume-mix -> commentary -> e-mail.
Daily:  ETL -> forecast -> anomalies -> e-mail, only if something is critical.

The ERP source is only read; results go to the analysis tables. No mail is sent from here.

Usage:
    uv run python -m analyst.pipeline weekly --out report.html
    uv run python -m analyst.pipeline weekly --no-ai --out report.html   # no API call
    uv run python -m analyst.pipeline daily --out alerts.html
"""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from analyst import anomalies, etl, forecast, narrator
from analyst.config import get_engine
from analyst.history import from_tables
from analyst.pvm import load_facts
from analyst.report_email import Email, alerts_email, weekly_email

log = logging.getLogger("analyst.pipeline")


class StepError(RuntimeError):
    """A pipeline step failed. The message names the step only; details are in the log."""


@dataclass
class RunResult:
    email: Email | None
    seconds: dict[str, float] = field(default_factory=dict)  # per step
    commentary_by: str | None = None
    alert_count: int = 0


@dataclass(frozen=True)
class Analysis:
    outlook: pd.DataFrame  # stock outlook with sku and product_name
    anomalies: pd.DataFrame
    audit: dict  # the ETL_RUN row


@contextmanager
def _step(name: str, seconds: dict[str, float]) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    except Exception as e:
        log.exception("Step '%s' failed", name)
        raise StepError(f"step '{name}' failed") from e
    seconds[name] = round(time.perf_counter() - start, 1)
    log.info("%s: %.1fs", name, seconds[name])


def _refresh(seconds: dict[str, float]) -> Analysis:
    """Reload the warehouse and renew the forecast, stock outlook and anomalies."""
    engine = get_engine()
    with _step("etl", seconds):
        tables = etl.run(engine)
    with _step("forecast", seconds):
        history = from_tables(tables)
        demand = forecast.make_forecast(history)
        outlook = forecast.stock_outlook(history, demand)
        forecast.save(history, demand, outlook, engine)
    with _step("anomalies", seconds):
        found = anomalies.to_table(anomalies.find_anomalies(history), history)
        anomalies.save(found, engine)
    named = outlook.merge(history.products[["product_key", "sku", "product_name"]], on="product_key")
    return Analysis(named, found, tables["ETL_RUN"].iloc[0].to_dict())


def critical_items(outlook: pd.DataFrame, found: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """What is worth a mail on a normal day: stock that ends before a delivery can arrive,
    and drops that are still going on. Spikes wait for the weekly report."""
    stock = outlook[outlook["is_at_risk"] & outlook["order_now"]].sort_values("days_to_stockout")
    drops = found[found["is_open"] & (found["direction"] == "drop")]
    return stock, drops


def run_weekly(use_ai: bool = True) -> RunResult:
    seconds: dict[str, float] = {}
    a = _refresh(seconds)
    with _step("why", seconds):
        facts = load_facts()
    with _step("commentary", seconds):
        insight = narrator.narrate(facts, narrator.ClaudeWriter() if use_ai else None)
        narrator.save(insight, facts, get_engine())
    with _step("email", seconds):
        email = weekly_email(facts, insight, a.outlook, a.anomalies, a.audit)
    return RunResult(email, seconds, insight.model_name)


def run_daily_alerts() -> RunResult:
    seconds: dict[str, float] = {}
    a = _refresh(seconds)
    with _step("email", seconds):
        stock, drops = critical_items(a.outlook, a.anomalies)
        email = alerts_email(stock, drops, a.audit["data_through"])
    return RunResult(email, seconds, alert_count=len(stock) + len(drops))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the weekly report or the daily alerts by hand.")
    parser.add_argument("run", choices=["weekly", "daily"])
    parser.add_argument("--no-ai", action="store_true", help="weekly: figures-only text, no API call")
    parser.add_argument("--out", type=Path, help="write the e-mail to this HTML file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    result = run_weekly(use_ai=not args.no_ai) if args.run == "weekly" else run_daily_alerts()
    print(f"Finished in {sum(result.seconds.values()):.1f}s")
    if result.email is None:
        print("Nothing critical: no e-mail.")
        return 0
    print(f"Subject: {result.email.subject}")
    if args.out:
        args.out.write_text(result.email.html, encoding="utf-8")
        print(f"Written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
