"""A3-b: run every Power BI measure as a DAX query and compare it with the SQL result.

Power BI Desktop must have powerbi/ERPAnalyst.pbip open and refreshed. The DAX side is
evaluated by Desktop's own engine (via scripts/query_pbi.ps1); the expected side comes
from `analyst.check_measures`, which re-implements each measure on the dw tables.

Usage:
    uv run python -m analyst.verify_powerbi            # find the Desktop engine port
    uv run python -m analyst.verify_powerbi --port 58220
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from analyst.check_measures import RISK_COVER_DAYS, Check, expected_values

ROOT = Path(__file__).resolve().parents[2]
QUERY_SCRIPT = ROOT / "scripts" / "query_pbi.ps1"
REPORT_FILE = ROOT / "eval" / "powerbi_measure_check.md"
# Desktop keeps the engine port here (Microsoft Store and installer versions).
WORKSPACE_DIRS = [
    Path.home() / "Microsoft" / "Power BI Desktop Store App" / "AnalysisServicesWorkspaces",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Power BI Desktop" / "AnalysisServicesWorkspaces",
]


def find_port() -> int:
    """Port of the most recently started Desktop engine."""
    files = [f for d in WORKSPACE_DIRS if d.exists() for f in d.glob("*/Data/msmdsrv.port.txt")]
    if not files:
        raise SystemExit("No Power BI Desktop engine found. Open powerbi/ERPAnalyst.pbip in Desktop first.")
    newest = max(files, key=lambda f: f.stat().st_mtime)
    return int(newest.read_bytes().decode("utf-16-le").strip("﻿\x00 \r\n"))


def run_dax(query: str, port: int) -> list[dict]:
    with tempfile.NamedTemporaryFile("w", suffix=".dax", delete=False, encoding="utf-8") as f:
        f.write(query)
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(QUERY_SCRIPT),
             "-Port", str(port), "-QueryFile", f.name],
            capture_output=True, check=False,
        )
    finally:
        os.unlink(f.name)
    stdout = out.stdout.decode("utf-8", errors="replace").strip()
    if out.returncode != 0:
        try:
            message = json.loads(stdout)["error"]
        except (ValueError, KeyError, TypeError):
            message = stdout or out.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"DAX query failed: {message}")
    rows = json.loads(stdout or "[]")
    # Result columns come back as "[name]" or "Table[Column]": keep the bracketed part.
    return [{k.rsplit("[", 1)[-1].rstrip("]"): v for k, v in row.items()} for row in rows]


def matches(actual, expected) -> bool:
    if isinstance(expected, str):
        return actual == expected
    if actual is None:
        return False
    return math.isclose(float(actual), expected, rel_tol=1e-9, abs_tol=0.005)


def verify(port: int) -> tuple[list[tuple[str, str, str, bool]], bool]:
    exp = expected_values()
    results: list[tuple[str, str, str, bool]] = []

    def add(name: str, check: Check, actual) -> None:
        results.append((name, check.show(check.expected), check.show(actual), matches(actual, check.expected)))

    # 1) Scalar measures, one query for all.
    cols = ",\n    ".join(f'"c{i}", {c.dax}' for i, c in enumerate(exp.scalars))
    row = run_dax(f"EVALUATE\nROW (\n    {cols}\n)", port)[0]
    for i, c in enumerate(exp.scalars):
        add(c.name, c, row.get(f"c{i}"))

    # 2) The same measure split by region (checks the relationships, not only totals).
    rows = run_dax(
        'EVALUATE SUMMARIZECOLUMNS ( Region[Region], "v", [Revenue Change vs 4-Week Avg] )', port)
    by_region = {r["Region"]: r["v"] for r in rows}
    for region, value in sorted(exp.region_change.items()):
        add(f"Revenue change, {region}", Check(region, "", value, "${:,.2f}"), by_region.get(region))

    # 3) Which products the stock-risk table lists.
    rows = run_dax(
        'EVALUATE FILTER ( ADDCOLUMNS ( VALUES ( Product[SKU] ), "f", [Stock Risk Flag] ), [f] = 1 )', port)
    got = {r["SKU"] for r in rows}
    want = ", ".join(sorted(exp.stock_risk_skus))
    results.append((f"Products under {RISK_COVER_DAYS} days of cover", want, ", ".join(sorted(got)),
                    got == exp.stock_risk_skus))
    return results, all(ok for *_, ok in results)


def write_report(results: list[tuple[str, str, str, bool]]) -> None:
    passed = sum(ok for *_, ok in results)
    lines = [
        "# Power BI measure check (A3-b)",
        "",
        f"Run on {date.today():%Y-%m-%d} with `uv run python -m analyst.verify_powerbi`.",
        "Each DAX measure was evaluated by the Power BI Desktop engine and compared with an",
        "independent SQL + pandas calculation on the same warehouse (seed 42).",
        "",
        f"**{passed} / {len(results)} checks match.**",
        "",
        "| Check | SQL | Power BI (DAX) | Match |",
        "|---|---|---|---|",
    ]
    lines += [f"| {n} | {e} | {a} | {'yes' if ok else '**NO**'} |" for n, e, a, ok in results]
    REPORT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, help="Desktop engine port (found automatically if omitted)")
    args = parser.parse_args()
    port = args.port or find_port()
    results, ok = verify(port)
    width = max(len(n) for n, *_ in results)
    for name, want, got, good in results:
        print(f"  {'OK  ' if good else 'FAIL'} {name:<{width}}  sql={want}  dax={got}")
    write_report(results)
    print(f"\n{sum(g for *_, g in results)}/{len(results)} match. Report: {REPORT_FILE.relative_to(ROOT)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
