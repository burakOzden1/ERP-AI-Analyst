"""HTTP service that n8n calls on a schedule. It answers with a ready e-mail; n8n sends it.

There is no login, so it listens on this computer only (API_HOST=127.0.0.1).

Usage:
    uv run python -m analyst.api
    POST http://127.0.0.1:8000/run-weekly
    POST http://127.0.0.1:8000/run-daily-alerts
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from analyst import config  # noqa: F401  (loads .env)
from analyst.pipeline import RunResult, StepError, run_daily_alerts, run_weekly

app = FastAPI(title="ERP AI Analyst", description="Weekly report and daily alerts, ready to mail.")
_running = threading.Lock()  # both runs rewrite the same tables


class RunResponse(BaseModel):
    send: bool  # false = nothing to report, do not mail
    subject: str = ""
    html: str = ""
    alert_count: int = 0
    commentary_by: str | None = None  # model name, or "figures-only"
    seconds: dict[str, float]


def _run(job: Callable[[], RunResult]) -> RunResponse:
    if not _running.acquire(blocking=False):
        raise HTTPException(409, "Another run is in progress.")
    try:
        result = job()
    except StepError as e:
        raise HTTPException(500, f"Run stopped: {e}. See the service log.") from e
    finally:
        _running.release()
    email = result.email
    return RunResponse(
        send=email is not None, subject=email.subject if email else "", html=email.html if email else "",
        alert_count=result.alert_count, commentary_by=result.commentary_by, seconds=result.seconds,
    )


HOME = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>ERP AI Analyst</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;max-width:560px;margin:48px auto;line-height:1.6;color:#111827">
<h1 style="font-size:22px">The analyst service is running</h1>
<p>There is nothing to click here: n8n calls this service in the background. Keep its window open.</p>
<ul><li><a href="http://localhost:5678">Open n8n</a> (start it first with <code>npx n8n</code>)</li>
<li><a href="/docs">Try the endpoints by hand</a></li></ul></body></html>"""


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home() -> str:
    """For people who open the address in a browser."""
    return HOME


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/run-weekly")
def weekly(use_ai: bool = True) -> RunResponse:
    """Refresh everything and return the Monday report. `use_ai=false` makes no Claude API call."""
    return _run(lambda: run_weekly(use_ai))


@app.post("/run-daily-alerts")
def daily_alerts() -> RunResponse:
    """Refresh the data and return an alert mail, or send=false when nothing is critical."""
    return _run(run_daily_alerts)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    uvicorn.run(app, host=os.getenv("API_HOST") or "127.0.0.1", port=int(os.getenv("API_PORT") or 8000))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
