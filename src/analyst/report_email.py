"""HTML e-mails: the weekly report and the daily alerts.

Plain table layout with inline styles, because mail clients ignore style sheets. Every figure
comes straight from the calculated facts; the only free text is the commentary that has already
passed the number gate. Nothing is sent here: n8n does that.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

import pandas as pd

from analyst.narrator import FIGURES_ONLY, Insight
from analyst.pvm import money

BLUE, RED, GREEN, AMBER = "#1F6FB2", "#B23A48", "#1F8A4C", "#9A6200"
INK, MUTED, LINE, PANEL = "#111827", "#5B6472", "#E5E7EB", "#F3F6FA"
FONT = "font-family:Segoe UI,Arial,sans-serif;"


@dataclass(frozen=True)
class Email:
    subject: str
    html: str


def _day(value) -> str:
    d = pd.Timestamp(value)
    return f"{d.day} {d:%b %Y}"


def _signed(value: float | None, unit: str = "%") -> str:
    return "n/a" if value is None else f"{value:+.1f}{unit}".replace("-", "−")


def _usd(value: float) -> str:
    return money(value).replace("-", "−")


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _tone(value: float | None) -> str:
    return INK if not value else (RED if value < 0 else GREEN)


def _heading(title: str) -> str:
    return f'<h2 style="{FONT}font-size:16px;color:{INK};margin:28px 0 8px;">{escape(title)}</h2>'


def _paragraph(content: str, color: str = INK, size: int = 14) -> str:
    return f'<p style="{FONT}font-size:{size}px;line-height:1.5;color:{color};margin:0 0 8px;">{escape(content)}</p>'


def _table(columns: list[str], rows: list[list[str | tuple[str, str]]]) -> str:
    """First column left, the rest right. A cell is a text or a (text, color) pair."""
    def align(i: int) -> str:
        return "left" if i == 0 else "right"

    head = "".join(
        f'<th align="{align(i)}" style="{FONT}font-size:12px;color:{MUTED};font-weight:600;padding:6px 8px;'
        f'border-bottom:1px solid {LINE};">{escape(c)}</th>' for i, c in enumerate(columns))
    body = ""
    for row in rows:
        cells = ""
        for i, cell in enumerate(row):
            value, color = cell if isinstance(cell, tuple) else (cell, INK)
            cells += (f'<td align="{align(i)}" style="{FONT}font-size:13px;color:{color};padding:7px 8px;'
                      f'border-bottom:1px solid {LINE};">{escape(value)}</td>')
        body += f"<tr>{cells}</tr>"
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">'
            f"<tr>{head}</tr>{body}</table>")


def _page(title: str, subtitle: str, body: str) -> str:
    footer = ("Internal report, generated automatically from read-only ERP data. Figures are calculated in Python; "
              "AI only writes the commentary. Demo on synthetic data.")
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title></head>'
        f'<body style="margin:0;padding:0;background:{PANEL};">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PANEL};"><tr><td align="center" style="padding:24px 12px;">'
        f'<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#ffffff;border:1px solid {LINE};">'
        f'<tr><td style="background:{BLUE};padding:20px 24px;">'
        f'<h1 style="{FONT}font-size:20px;color:#ffffff;margin:0;">{escape(title)}</h1>'
        f'<p style="{FONT}font-size:13px;color:#ffffff;margin:4px 0 0;">{escape(subtitle)}</p></td></tr>'
        f'<tr><td style="padding:20px 24px 24px;">{body}'
        f'<p style="{FONT}font-size:12px;line-height:1.5;color:{MUTED};margin:28px 0 0;border-top:1px solid {LINE};padding-top:12px;">{escape(footer)}</p>'
        f"</td></tr></table></td></tr></table></body></html>"
    )


def _kpis(items: list[tuple[str, str, str]]) -> str:
    width = 100 // len(items)
    cells = "".join(
        f'<td width="{width}%" style="padding:12px 10px;background:{PANEL};border-right:4px solid #ffffff;">'
        f'<div style="{FONT}font-size:12px;color:{MUTED};">{escape(label)}</div>'
        f'<div style="{FONT}font-size:20px;font-weight:700;color:{color};">{escape(value)}</div></td>'
        for label, value, color in items)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{cells}</tr></table>'


def _stock_rows(facts: dict, outlook: pd.DataFrame) -> list[list[str | tuple[str, str]]]:
    """The dashboard's products under 10 days of cover, with the run-out date of the forecast."""
    by_sku = outlook.set_index("sku")
    rows = []
    for p in facts["stock_risk"]["products"]:
        o = by_sku.loc[p["sku"]] if p["sku"] in by_sku.index else None
        runs_out = "n/a" if o is None or pd.isna(o["stockout_date"]) else _day(o["stockout_date"])
        late = o is not None and bool(o["order_now"])
        lead = "n/a" if p["lead_time_days"] is None else f"{p['lead_time_days']} days"
        rows.append([p["name"], f"{p['cover_days']:.1f} days", runs_out, lead, ("Order now", RED) if late else ("Watch", AMBER)])
    return rows


def _anomaly_change(a) -> str:
    return f"{a.actual:,.0f} vs {a.expected:,.0f} {a.measure}"


def weekly_email(facts: dict, insight: Insight, outlook: pd.DataFrame, anomalies: pd.DataFrame, audit: dict) -> Email:
    """The Monday report. `outlook` needs sku, stockout_date and order_now."""
    r, why, risk = facts["revenue"], facts["why"], facts["stock_risk"]
    direction = "down" if r["change_usd"] < 0 else "up"
    subject = (f"Weekly sales report: revenue {direction} {abs(r['change_pct']):.1f}%, "
               f"{_count(risk['products_at_risk'], 'product')} at stock risk ({facts['period']['label']})")

    body = _kpis([
        ("Revenue", _usd(r["last_week_usd"]), INK),
        ("vs 4-week average", _signed(r["change_pct"]), _tone(r["change_pct"])),
        ("vs last year", _signed(r["change_vs_same_week_last_year_pct"]), _tone(r["change_vs_same_week_last_year_pct"])),
        ("Gross margin", f"{r['gross_margin_pct']:.1f}%", INK),
    ])
    body += _heading("What happened")
    body += _paragraph(insight.commentary)
    if insight.model_name == FIGURES_ONLY:
        body += _paragraph("Standard text: no checked AI commentary was available this week.", MUTED, 12)
    body += _heading("Recommended actions")
    body += "".join(_paragraph(line) for line in insight.actions.splitlines())

    body += _heading("Why revenue changed")
    effects = [("Price", why["price_effect_usd"]), ("Volume", why["volume_effect_usd"]), ("Mix", why["mix_effect_usd"])]
    body += _table(["Effect", "Change vs 4-week average"],
                   [[name, (_usd(v), _tone(v))] for name, v in effects] + [["Total", (_usd(r["change_usd"]), _tone(r["change_usd"]))]])
    for title, group in (("Region", "regions"), ("Customer", "customers"), ("Product", "products")):
        falls = facts[group]["largest_declines"]
        if falls:
            body += '<div style="height:14px;"></div>'
            body += _table([f"{title}, largest declines", "Last week", "Change"],
                           [[d["name"], _usd(d["last_week_usd"]), (_usd(d["change_usd"]), RED)] for d in falls])
    if facts["lapsed_customers"]:
        body += _heading("Customers who stopped buying")
        body += _table(["Customer", "Region", "No purchase for", "Before, per week"],
                       [[c["name"], c["region"], f"{c['weeks_without_purchase_weeks']} weeks", _usd(c["avg_weekly_revenue_before_usd"])]
                        for c in facts["lapsed_customers"]])
    body += _heading(f"Stock under {risk['cover_threshold_days']} days of cover")
    stock_rows = _stock_rows(facts, outlook)
    if stock_rows:
        body += _table(["Product", "Cover", "Runs out on", "Lead time", "Status"], stock_rows)
        body += _paragraph("Runs out on: from the demand forecast, without new deliveries.", MUTED, 12)
    else:
        body += _paragraph("None this week.")
    still_open = anomalies[anomalies["is_open"]]
    if len(still_open):
        body += _heading("Unusual patterns still going on")
        body += _table(["Where", "Actual vs expected", "Impact"],
                       [[f"{a.entity_name} ({a.level}, {a.direction})", _anomaly_change(a), (_usd(a.impact_usd), _tone(a.impact_usd))]
                        for a in still_open.itertuples()])
        body += _paragraph("Compared with the 12 weeks before, so a region can be up here and down against the 4-week average.", MUTED, 12)
    body += _heading("Data quality")
    body += _paragraph(f"{audit['issue_count']:,} issues found; {audit['excluded_lines']:,} of {audit['source_lines']:,} "
                       "invoice lines left out. Details are on the Data Quality page of the dashboard.")
    subtitle = f"Week of {facts['period']['label']} · data through {_day(audit['data_through'])}"
    return Email(subject, _page("Weekly Sales & Stock Report", subtitle, body))


def alerts_email(stock: pd.DataFrame, anomalies: pd.DataFrame, data_through) -> Email | None:
    """Critical items only. None when there is nothing to report, so no mail goes out."""
    n = len(stock) + len(anomalies)
    if n == 0:
        return None
    body = ""
    if len(stock):
        body += _heading("Order now: stock ends before a new delivery can arrive")
        body += _table(["Product", "In stock", "Runs out on", "Lead time"],
                       [[s.product_name, f"{s.stock_units:,.0f}", (_day(s.stockout_date), RED), f"{s.lead_time_days:.0f} days"]
                        for s in stock.itertuples()])
    if len(anomalies):
        body += _heading("Unusual drops still going on")
        body += _table(["Where", "Actual vs expected", "Impact"],
                       [[f"{a.entity_name} ({a.level})", _anomaly_change(a), (_usd(a.impact_usd), RED)] for a in anomalies.itertuples()])
    subject = f"Daily alert: {_count(n, 'item')} to act on"
    return Email(subject, _page("Daily Alerts", f"Data through {_day(data_through)}", body))
