"""Time the automated runs end to end and write eval/run_times.md.

Each run is the same code n8n triggers through the API, step by step.
The weekly run calls the Claude API unless --no-ai is given.

Usage:
    uv run python -m analyst.benchmark --runs 3
"""

from __future__ import annotations

import argparse
import logging
import os
import platform
import statistics
from datetime import date
from pathlib import Path

from analyst.pipeline import RunResult, run_daily_alerts, run_weekly

REPORT_FILE = Path(__file__).resolve().parents[2] / "eval" / "run_times.md"
STEPS = ["etl", "forecast", "anomalies", "why", "commentary", "email"]


def _machine() -> str:
    cpu = platform.processor() or platform.machine()
    return f"{platform.system()} {platform.release()}, {os.cpu_count()} logical CPUs ({cpu})"


def _table(name: str, runs: list[RunResult]) -> list[str]:
    steps = [s for s in STEPS if s in runs[0].seconds]
    totals = [sum(r.seconds.values()) for r in runs]
    lines = [
        f"### {name}",
        "",
        "| Run | " + " | ".join(steps) + " | Total |",
        "|---|" + "---|" * (len(steps) + 1),
    ]
    for i, (r, total) in enumerate(zip(runs, totals), start=1):
        lines.append(f"| {i} | " + " | ".join(f"{r.seconds[s]:.1f}" for s in steps) + f" | **{total:.1f}** |")
    lines += [
        "",
        f"Median total **{statistics.median(totals):.0f} s**, range {min(totals):.0f}-{max(totals):.0f} s.",
        "",
    ]
    return lines


def write_report(weekly: list[RunResult], daily: list[RunResult], use_ai: bool) -> None:
    commentary = {r.commentary_by for r in weekly}
    lines = [
        "# Run times",
        "",
        "Reproduce with `uv run python -m analyst.benchmark`. Seconds per step, measured on one PC; the same code runs "
        "when n8n calls the API.",
        "",
        f"- Measured on {date.today().isoformat()}: {_machine()}, SQL Server 2022 on the same PC.",
        "- Data: seed 42, about 148,000 invoice lines and 276,000 daily stock rows reloaded by the ETL on every run.",
        f"- Weekly commentary written by: {', '.join(sorted(c or 'figures-only text' for c in commentary))}"
        + ("" if use_ai else " (AI switched off for this measurement)") + ".",
        "",
        "Steps: `etl` reloads the star schema and runs the data checks, `forecast` trains the model and the stock outlook, "
        "`anomalies` scans every customer, product, category and region, `why` builds the price-volume-mix summary, "
        "`commentary` asks Claude and runs the number gate, `email` builds the HTML.",
        "",
        *_table("Weekly report", weekly),
        *_table("Daily alerts", daily),
        "Not included: n8n's own overhead and Gmail delivery (not measured).",
        "No time was measured for preparing the same report by hand, so no comparison is claimed.",
    ]
    REPORT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=3, help="runs of each kind")
    parser.add_argument("--no-ai", action="store_true", help="weekly: no API call")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    weekly, daily = [], []
    for i in range(args.runs):
        weekly.append(run_weekly(use_ai=not args.no_ai))
        print(f"weekly {i + 1}: {sum(weekly[-1].seconds.values()):.1f}s", flush=True)
        daily.append(run_daily_alerts())
        print(f"daily {i + 1}: {sum(daily[-1].seconds.values()):.1f}s", flush=True)
    write_report(weekly, daily, use_ai=not args.no_ai)
    print(f"Report: {REPORT_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
