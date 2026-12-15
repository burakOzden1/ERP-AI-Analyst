"""Synthetic ERP data generator with planted events.

Creates ERP-like sales and stock data for a fictional FMCG wholesale distributor and
plants known events (customer churn, price increase, stock-outs, a campaign spike, a
regional drop, stock risk at period end and data-quality errors). The planted events
are the ground truth used to measure whether the analysis layer finds them; they are
written to eval/planted_events.csv.

Everything is deterministic for a given seed and end date.

Usage:
    uv run python -m analyst.generate_data              # 104 weeks, seed 42, load SQL Server
    uv run python -m analyst.generate_data --no-db      # generate and print a summary only
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker

SOURCE_SCHEMA = "erp"
# Pinned so that every PC, the README and the demo show the same numbers.
DEFAULT_END_DATE = date(2026, 11, 22)
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVENTS_FILE = ROOT / "eval" / "planted_events.csv"
TABLE_ORDER = (
    "REGIONS",
    "SALES_REPS",
    "CUSTOMERS",
    "PRODUCTS",
    "PRODUCT_PRICE_HISTORY",
    "SALES_INVOICE_HEADER",
    "SALES_INVOICE_LINE",
    "STOCK_MOVEMENTS",
)

# ---------------------------------------------------------------- reference data

REGIONS = (("NTH", "North"), ("STH", "South"), ("EST", "East"), ("WST", "West"))

SEGMENTS = ("Key Account", "Wholesale", "Retail")
SEGMENT_PARAMS = {
    "Key Account": dict(share=0.10, weekly_invoices=3.0, lines=9, basket=60, qty=24.0, discount=(8.0, 12.0), terms=(45, 60, 90)),
    "Wholesale": dict(share=0.30, weekly_invoices=1.2, lines=6, basket=35, qty=10.0, discount=(3.0, 6.0), terms=(30, 45, 60)),
    "Retail": dict(share=0.60, weekly_invoices=0.6, lines=3, basket=20, qty=4.0, discount=(0.0, 2.0), terms=(0, 15, 30)),
}

# category -> sku prefix, unit, list price range, seasonal peak month, seasonal amplitude, groups -> item nouns
CATALOG = {
    "Beverages": dict(code="BEV", uom="CS", price=(0.8, 12.0), peak=7, amp=0.30, groups={
        "Soft Drinks": ("Cola", "Lemon Soda", "Orange Soda", "Ginger Ale"),
        "Juices": ("Apple Juice", "Orange Juice", "Mixed Fruit Juice"),
        "Bottled Water": ("Spring Water", "Sparkling Water"),
        "Coffee & Tea": ("Ground Coffee", "Instant Coffee", "Black Tea", "Green Tea"),
    }),
    "Snacks": dict(code="SNK", uom="EA", price=(1.0, 8.0), peak=12, amp=0.20, groups={
        "Chips": ("Potato Chips", "Tortilla Chips"),
        "Biscuits": ("Butter Biscuits", "Crackers", "Cookies"),
        "Chocolate": ("Milk Chocolate", "Dark Chocolate", "Chocolate Bar"),
        "Nuts": ("Salted Peanuts", "Mixed Nuts", "Almonds"),
    }),
    "Household": dict(code="HHD", uom="EA", price=(2.0, 25.0), peak=0, amp=0.0, groups={
        "Detergents": ("Laundry Powder", "Liquid Detergent"),
        "Cleaning Sprays": ("Glass Cleaner", "Kitchen Spray", "Bathroom Spray"),
        "Paper Towels": ("Paper Towels", "Napkins"),
        "Trash Bags": ("Trash Bags", "Bin Liners"),
    }),
    "Personal Care": dict(code="PCR", uom="EA", price=(1.5, 15.0), peak=0, amp=0.0, groups={
        "Shampoo": ("Shampoo", "Conditioner"),
        "Soap": ("Bar Soap", "Liquid Soap"),
        "Toothpaste": ("Toothpaste", "Mouthwash"),
        "Deodorant": ("Deodorant Spray", "Roll-On"),
    }),
    "Office Supplies": dict(code="OFS", uom="EA", price=(2.0, 60.0), peak=9, amp=0.25, groups={
        "Paper": ("Copy Paper", "Notebook"),
        "Pens": ("Ballpoint Pens", "Markers"),
        "Folders": ("Ring Binder", "File Folder"),
        "Printer Ink": ("Ink Cartridge", "Toner"),
    }),
}
VARIANTS = ("Classic", "Premium", "Lite", "Value", "Family Pack", "Mini", "Max")

# Demand shape (B2B: busy Monday, almost nothing on weekends)
WEEKDAY_FACTOR = np.array([1.25, 1.15, 1.05, 1.05, 0.95, 0.35, 0.0])
WEEKDAY_FACTOR = WEEKDAY_FACTOR * 7 / WEEKDAY_FACTOR.sum()
MONTH_FACTOR = np.array([0.93, 0.95, 1.00, 1.01, 1.03, 1.04, 0.97, 0.95, 1.03, 1.05, 1.03, 1.01])
ANNUAL_TREND = 0.06
HOLIDAYS = ((1, 1), (12, 25))
CANCEL_RATE = 0.01
RAMP_UP_DAYS, RAMP_DOWN_DAYS = 84, 56

# Inventory policy
SERVICE_Z = 2.33  # safety factor for ~99 % service level
SAFETY_DAYS = 7  # extra cover for trend and seasonality
ORDER_COVER_DAYS = 28
RECENT_DAYS = 28  # demand window the replenishment run looks at
ADJUST_SHARE = 0.08  # share of products with a cycle-count adjustment each month

# Planted events
CHURN_CUSTOMER_NAME = "ABC Ltd."
CHURN_REGION = 0  # North
DROP_REGION = 3  # West
REGION_DROP_FACTOR = 0.70
PRICE_INCREASE_GROUP = "Soft Drinks"
PRICE_INCREASE = 0.15
PRICE_VOLUME_FACTOR = 0.75
CAMPAIGN_CATEGORY = "Snacks"
CAMPAIGN_FACTOR = 2.5
CAMPAIGN_EXTRA_DISCOUNT = 10.0
N_STOCKOUT_PRODUCTS = 3
STOCKOUT_LEAD_TIME = 7
LEAN_COVER_DAYS = 14  # stock-out items are run lean: no safety stock, short orders
N_STOCK_RISK_PRODUCTS = 4
STOCK_RISK_COVER_DAYS = 7
DQ_NEGATIVE, DQ_MISSING_PRICE, DQ_ORPHAN, DQ_DUPLICATES = 3, 3, 2, 2
ORPHAN_PRODUCT_BASE = 90001
NEVER = 10**6


def last_full_week_end(today: date) -> date:
    """Sunday that ends the last complete Monday-Sunday week before `today`."""
    return today - timedelta(days=today.weekday() + 1)


@dataclass(frozen=True)
class GeneratorConfig:
    seed: int = 42
    end_date: date = DEFAULT_END_DATE
    weeks: int = 104
    n_customers: int = 300
    n_products: int = 400
    n_reps: int = 20

    @property
    def n_days(self) -> int:
        return 7 * self.weeks

    @property
    def start_date(self) -> date:
        return self.end_date - timedelta(days=self.n_days - 1)

    def validate(self) -> None:
        if self.end_date.weekday() != 6:
            raise ValueError("end_date must be a Sunday (end of a Monday-Sunday week).")
        if self.weeks < 52:
            raise ValueError("weeks must be >= 52 so that all planted events fit.")
        if self.n_customers < 30 or self.n_products < 40 or self.n_reps < len(REGIONS):
            raise ValueError("need at least 30 customers, 40 products and one rep per region.")


@dataclass(frozen=True)
class EventPlan:
    """Dates of the planted events, all relative to the end date."""

    churn_start: date
    region_drop_start: date
    stock_risk_start: date
    price_increase_date: date
    stockout_block_start: date
    stockout_block_end: date
    campaign_start: date
    campaign_end: date

    @classmethod
    def from_end_date(cls, end: date) -> EventPlan:
        def monday(weeks_back: int) -> date:
            return end - timedelta(weeks=weeks_back) + timedelta(days=1)

        return cls(
            churn_start=monday(6),
            region_drop_start=monday(3),
            stock_risk_start=monday(4),
            price_increase_date=monday(24),
            stockout_block_start=monday(22),
            stockout_block_end=monday(17) - timedelta(days=1),
            campaign_start=monday(36),
            campaign_end=monday(36) + timedelta(days=6),
        )


@dataclass(frozen=True)
class _Calendar:
    start: date
    n_days: int

    @property
    def dates(self) -> pd.DatetimeIndex:
        return pd.date_range(self.start, periods=self.n_days, freq="D")

    def day(self, d: date) -> int:
        return (d - self.start).days

    def to_dates(self, day_idx) -> pd.Series:
        return (pd.Timestamp(self.start) + pd.to_timedelta(np.asarray(day_idx), unit="D")).astype("datetime64[ns]")


@dataclass
class _Customers:
    seg_idx: np.ndarray
    size: np.ndarray
    region: np.ndarray
    created_day: np.ndarray
    discount: np.ndarray
    churn_idx: int
    baskets: list[np.ndarray] = field(default_factory=list)
    basket_cw: list[np.ndarray] = field(default_factory=list)


@dataclass
class _Products:
    category: np.ndarray
    group: np.ndarray
    base_price: np.ndarray
    base_cost: np.ndarray
    popularity: np.ndarray
    launch_day: np.ndarray
    disc_day: np.ndarray
    lead: np.ndarray
    amp: np.ndarray
    peak: np.ndarray
    stockout_idx: np.ndarray
    stock_risk_idx: np.ndarray


@dataclass
class _Stock:
    demand: np.ndarray
    shipped: np.ndarray
    eod: np.ndarray
    reorder_point: np.ndarray
    movements: pd.DataFrame


@dataclass
class GeneratedData:
    config: GeneratorConfig
    plan: EventPlan
    tables: dict[str, pd.DataFrame]
    events: pd.DataFrame


# ---------------------------------------------------------------- master data


def _build_regions() -> pd.DataFrame:
    return pd.DataFrame(
        {"region_id": range(1, len(REGIONS) + 1), "region_code": [c for c, _ in REGIONS], "region_name": [n for _, n in REGIONS]}
    )


def _build_reps(cfg: GeneratorConfig, rng: np.random.Generator, fake: Faker) -> pd.DataFrame:
    n = cfg.n_reps
    return pd.DataFrame(
        {
            "rep_id": np.arange(1, n + 1),
            "rep_code": [f"R{i:03d}" for i in range(1, n + 1)],
            "full_name": [fake.name() for _ in range(n)],
            "region_id": np.arange(n) % len(REGIONS) + 1,
            "hire_date": pd.Timestamp(cfg.start_date) - pd.to_timedelta(rng.integers(100, 3000, n), unit="D"),
            "is_active": True,
        }
    )


def _build_customers(
    cfg: GeneratorConfig, rng: np.random.Generator, fake: Faker, reps: pd.DataFrame
) -> tuple[pd.DataFrame, _Customers]:
    n = cfg.n_customers
    n_key = max(3, round(n * SEGMENT_PARAMS["Key Account"]["share"]))
    n_wholesale = round(n * SEGMENT_PARAMS["Wholesale"]["share"])
    seg_idx = np.array([0] * n_key + [1] * n_wholesale + [2] * (n - n_key - n_wholesale))
    rng.shuffle(seg_idx)

    size = rng.lognormal(0.0, 0.5, n)
    for s in range(len(SEGMENTS)):
        size[seg_idx == s] /= size[seg_idx == s].mean()
    region = rng.integers(0, len(REGIONS), n)
    is_new = rng.random(n) >= 0.9
    created_day = np.where(is_new, rng.integers(0, cfg.n_days - 16 * 7, n), -rng.integers(30, 3000, n))
    discount = np.round([rng.uniform(*SEGMENT_PARAMS[SEGMENTS[s]]["discount"]) for s in seg_idx], 1)
    terms = [rng.choice(SEGMENT_PARAMS[SEGMENTS[s]]["terms"]) for s in seg_idx]

    # The planted churn customer is the largest key account, an old customer in the North region.
    key_idx = np.flatnonzero(seg_idx == 0)
    churn_idx = int(key_idx[np.argmax(size[key_idx])])
    size[churn_idx] *= 1.5
    region[churn_idx] = CHURN_REGION
    created_day[churn_idx] = -2000

    names = []
    for i in range(n):
        name = CHURN_CUSTOMER_NAME if i == churn_idx else fake.unique.company()
        names.append(name)

    rep_by_region = {r: reps.loc[reps.region_id == r + 1, "rep_id"].to_numpy() for r in range(len(REGIONS))}
    rep_id = [int(rng.choice(rep_by_region[r])) for r in region]

    table = pd.DataFrame(
        {
            "customer_id": np.arange(1, n + 1),
            "customer_code": [f"C{i:05d}" for i in range(1, n + 1)],
            "customer_name": names,
            "segment": [SEGMENTS[s] for s in seg_idx],
            "region_id": region + 1,
            "rep_id": rep_id,
            "city": [fake.city() for _ in range(n)],
            "payment_terms_days": terms,
            "created_date": pd.Timestamp(cfg.start_date) + pd.to_timedelta(created_day, unit="D"),
            "is_active": True,
        }
    )
    attrs = _Customers(seg_idx, size, region, created_day, discount, churn_idx)
    return table, attrs


def _build_products(
    cfg: GeneratorConfig, rng: np.random.Generator, fake: Faker
) -> tuple[pd.DataFrame, _Products]:
    groups = [(cat, grp) for cat, spec in CATALOG.items() for grp in spec["groups"]]
    n = cfg.n_products
    gidx = np.concatenate([np.arange(len(groups)), rng.integers(0, len(groups), n - len(groups))])
    rng.shuffle(gidx)

    category, group, sku, names, uom, price, amp, peak = [], [], [], [], [], [], [], []
    seen: set[str] = set()
    for i, g in enumerate(gidx):
        cat, grp = groups[g]
        spec = CATALOG[cat]
        name = ""
        while not name or name in seen:
            noun = rng.choice(spec["groups"][grp])
            name = f"{fake.last_name()} {noun} {rng.choice(VARIANTS)}"
        seen.add(name)
        lo, hi = spec["price"]
        category.append(cat)
        group.append(grp)
        sku.append(f"{spec['code']}-{i + 1:05d}")
        names.append(name)
        uom.append(spec["uom"])
        price.append(round(float(np.exp(rng.uniform(np.log(lo), np.log(hi)))), 2))
        amp.append(spec["amp"])
        peak.append(spec["peak"])

    base_price = np.array(price)
    base_cost = np.round(base_price * rng.uniform(0.55, 0.75, n), 4)
    popularity = rng.lognormal(0.0, 1.0, n)

    # Life cycle: 85 % existing, 10 % launched during the period, 5 % discontinued during the period.
    r = rng.random(n)
    launch_day = np.where(r < 0.10, rng.integers(56, cfg.n_days - 84, n), -rng.integers(60, 2000, n))
    disc_day = np.where((r >= 0.10) & (r < 0.15), rng.integers(84, cfg.n_days - 56, n), NEVER)
    lead = rng.integers(5, 22, n)

    # Event products: popular, full-life items outside the price-increase group and campaign category.
    category_arr, group_arr = np.array(category), np.array(group)
    eligible = (launch_day < 0) & (disc_day == NEVER) & (category_arr != CAMPAIGN_CATEGORY) & (group_arr != PRICE_INCREASE_GROUP)
    ranked = np.flatnonzero(eligible)[np.argsort(-popularity[eligible], kind="stable")]
    stockout_idx = ranked[:N_STOCKOUT_PRODUCTS]
    stock_risk_idx = ranked[N_STOCKOUT_PRODUCTS : N_STOCKOUT_PRODUCTS + N_STOCK_RISK_PRODUCTS]
    lead[stockout_idx] = STOCKOUT_LEAD_TIME

    start = pd.Timestamp(cfg.start_date)
    table = pd.DataFrame(
        {
            "product_id": np.arange(1, n + 1),
            "sku": sku,
            "product_name": names,
            "category": category,
            "product_group": group,
            "unit_of_measure": uom,
            "launch_date": start + pd.to_timedelta(launch_day, unit="D"),
            "discontinued_date": [start + pd.Timedelta(days=int(d)) if d != NEVER else pd.NaT for d in disc_day],
            "reorder_point": 0,  # set after demand is known
            "lead_time_days": lead,
            "is_active": disc_day == NEVER,
        }
    )
    attrs = _Products(
        category_arr, group_arr, base_price, base_cost, popularity, launch_day, disc_day, lead,
        np.array(amp), np.array(peak), stockout_idx, stock_risk_idx,
    )
    return table, attrs


def _build_baskets(cust: _Customers, prod: _Products, rng: np.random.Generator) -> None:
    """Each customer buys from a personal assortment, weighted by product popularity."""
    n_products = len(prod.popularity)
    p = prod.popularity / prod.popularity.sum()
    for s in cust.seg_idx:
        size = min(SEGMENT_PARAMS[SEGMENTS[s]]["basket"], n_products)
        basket = rng.choice(n_products, size=size, replace=False, p=p)
        weights = prod.popularity[basket] * rng.lognormal(0.0, 0.5, size)
        cust.baskets.append(basket)
        cust.basket_cw.append(np.cumsum(weights) / weights.sum())


def _build_price_history(
    cfg: GeneratorConfig, plan: EventPlan, products: pd.DataFrame, prod: _Products, rng: np.random.Generator
) -> pd.DataFrame:
    jan_firsts = [date(y, 1, 1) for y in range(cfg.start_date.year + 1, cfg.end_date.year + 1)]
    rows = []
    for i, launch in enumerate(products["launch_date"].dt.date):
        price, cost = prod.base_price[i], prod.base_cost[i]
        changes = [(launch, price, cost)]
        events = [(d, "annual") for d in jan_firsts if d > launch]
        if prod.group[i] == PRICE_INCREASE_GROUP and plan.price_increase_date > launch:
            events.append((plan.price_increase_date, "planted"))
        for d, kind in sorted(events):
            if kind == "annual":
                price *= rng.uniform(1.02, 1.05)
                cost *= rng.uniform(1.02, 1.05)
            else:
                price *= 1 + PRICE_INCREASE
                cost *= 1.03
            changes.append((d, round(price, 2), round(cost, 4)))
        for k, (valid_from, p, c) in enumerate(changes):
            valid_to = changes[k + 1][0] - timedelta(days=1) if k + 1 < len(changes) else None
            rows.append((i + 1, valid_from, valid_to, p, c))
    table = pd.DataFrame(rows, columns=["product_id", "valid_from", "valid_to", "list_price", "standard_cost"])
    table["valid_from"] = pd.to_datetime(table["valid_from"]).astype("datetime64[ns]")
    table["valid_to"] = pd.to_datetime(table["valid_to"]).astype("datetime64[ns]")
    return table


# ---------------------------------------------------------------- transactions


def _simulate_orders(
    cfg: GeneratorConfig, plan: EventPlan, cal: _Calendar, cust: _Customers, prod: _Products, rng: np.random.Generator
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Demand as customers place it, before stock limits are applied."""
    dates = cal.dates
    weekday, month, dom = dates.day_of_week.to_numpy(), dates.month.to_numpy(), dates.day.to_numpy()
    days = np.arange(cal.n_days)

    daily = WEEKDAY_FACTOR[weekday] * MONTH_FACTOR[month - 1] * (1 + ANNUAL_TREND * days / 365.0)
    daily[[(m, d) in HOLIDAYS for m, d in zip(month, dom)]] = 0.0

    weekly = np.array([SEGMENT_PARAMS[SEGMENTS[s]]["weekly_invoices"] for s in cust.seg_idx])
    lam = np.outer(weekly / 7 * cust.size, daily)
    lam[days[None, :] < cust.created_day[:, None]] = 0.0
    lam[cust.churn_idx, cal.day(plan.churn_start) :] = 0.0
    lam[cust.region == DROP_REGION, cal.day(plan.region_drop_start) :] *= REGION_DROP_FACTOR

    counts = rng.poisson(lam)
    c_idx, d_idx = np.nonzero(counts)
    inv_cust = np.repeat(c_idx, counts[c_idx, d_idx])
    inv_day = np.repeat(d_idx, counts[c_idx, d_idx])
    invoices = pd.DataFrame({"cust": inv_cust, "day": inv_day, "cancelled": rng.random(len(inv_cust)) < CANCEL_RATE})

    mean_lines = np.array([SEGMENT_PARAMS[SEGMENTS[s]]["lines"] for s in cust.seg_idx])[inv_cust]
    line_inv = np.repeat(np.arange(len(inv_cust)), 1 + rng.poisson(mean_lines - 1))
    line_cust = inv_cust[line_inv]
    u = rng.random(len(line_inv))
    line_prod = np.empty(len(line_inv), dtype=np.int64)
    order = np.argsort(line_cust, kind="stable")
    bounds = np.searchsorted(line_cust[order], np.arange(len(cust.seg_idx) + 1))
    for c in range(len(cust.seg_idx)):
        sel = order[bounds[c] : bounds[c + 1]]
        if len(sel):
            pick = np.minimum(np.searchsorted(cust.basket_cw[c], u[sel], side="right"), len(cust.baskets[c]) - 1)
            line_prod[sel] = cust.baskets[c][pick]

    lines = pd.DataFrame({"inv": line_inv, "cust": line_cust, "day": inv_day[line_inv], "prod": line_prod})
    lines = lines.drop_duplicates(["inv", "prod"]).reset_index(drop=True)

    # Product life cycle: no sales before launch, ramp-up after launch, ramp-down before discontinuation.
    day, p = lines["day"].to_numpy(), lines["prod"].to_numpy()
    since_launch = day - prod.launch_day[p]
    factor = np.where(since_launch < 0, 0.0, np.clip(0.2 + 0.8 * since_launch / RAMP_UP_DAYS, 0.2, 1.0))
    to_disc = prod.disc_day[p] - day
    factor = np.where(to_disc <= 0, 0.0, np.where(to_disc < RAMP_DOWN_DAYS, factor * (0.3 + 0.7 * to_disc / RAMP_DOWN_DAYS), factor))
    lines = lines[rng.random(len(lines)) < factor].reset_index(drop=True)

    # Quantity: segment size x noise x price elasticity x category seasonality x planted effects.
    day, p, c = lines["day"].to_numpy(), lines["prod"].to_numpy(), lines["cust"].to_numpy()
    base_qty = np.array([SEGMENT_PARAMS[s]["qty"] for s in SEGMENTS])[cust.seg_idx[c]]
    price_factor = np.clip((np.median(prod.base_price) / prod.base_price[p]) ** 0.5, 0.25, 4.0)
    season = 1 + prod.amp[p] * np.cos(2 * np.pi * (month[day] - prod.peak[p]) / 12)
    qty = base_qty * rng.lognormal(0.0, 0.6, len(lines)) * price_factor * season

    campaign = (prod.category[p] == CAMPAIGN_CATEGORY) & (day >= cal.day(plan.campaign_start)) & (day <= cal.day(plan.campaign_end))
    qty[campaign] *= CAMPAIGN_FACTOR
    qty[(prod.group[p] == PRICE_INCREASE_GROUP) & (day >= cal.day(plan.price_increase_date))] *= PRICE_VOLUME_FACTOR

    lines["qty"] = np.maximum(1, np.round(qty)).astype(np.int64)
    lines["disc"] = cust.discount[c] + np.where(campaign, CAMPAIGN_EXTRA_DISCOUNT, 0.0)
    return invoices, lines


def _simulate_stock(
    plan: EventPlan, cal: _Calendar, prod: _Products, invoices: pd.DataFrame, lines: pd.DataFrame, rng: np.random.Generator
) -> _Stock:
    """Day-by-day inventory with a reorder-point policy; demand beyond stock on hand is lost."""
    n_prod, n_days = len(prod.base_price), cal.n_days
    live = lines[~invoices["cancelled"].to_numpy()[lines["inv"].to_numpy()]]
    demand = np.zeros((n_prod, n_days), dtype=np.int64)
    np.add.at(demand, (live["prod"].to_numpy(), live["day"].to_numpy()), live["qty"].to_numpy())

    first = np.maximum(prod.launch_day, 0)
    last = np.minimum(prod.disc_day, n_days)
    active = (np.arange(n_days)[None, :] >= first[:, None]) & (np.arange(n_days)[None, :] < last[:, None])
    avg = demand.sum(axis=1) / np.maximum(last - first, 1)
    std = np.sqrt(np.where(active, (demand - avg[:, None]) ** 2, 0).sum(axis=1) / np.maximum(last - first, 1))
    # Classic reorder point: demand over the lead time + safety stock for its day-to-day swings.
    safety_stock = SERVICE_Z * std * np.sqrt(prod.lead) + avg * SAFETY_DAYS
    reorder_point = np.maximum(np.ceil(avg * prod.lead + safety_stock), 2).astype(np.int64)
    order_up_to = reorder_point + np.maximum(np.ceil(avg * ORDER_COVER_DAYS), 5).astype(np.int64)
    stop_ordering = prod.disc_day - 28
    cum_demand = np.concatenate([np.zeros((n_prod, 1), np.int64), demand.cumsum(axis=1)], axis=1)
    all_products = np.arange(n_prod)

    is_stockout = np.zeros(n_prod, bool)
    is_stockout[prod.stockout_idx] = True
    swing = np.where(is_stockout, 0.0, SERVICE_Z * std * np.sqrt(prod.lead))
    cover_days = np.where(is_stockout, LEAN_COVER_DAYS, ORDER_COVER_DAYS)
    is_risk = np.zeros(n_prod, bool)
    is_risk[prod.stock_risk_idx] = True
    block_start, block_end = cal.day(plan.stockout_block_start), cal.day(plan.stockout_block_end)
    risk_start = cal.day(plan.stock_risk_start)
    month_start = cal.dates.day.to_numpy() == 1

    on_hand = np.zeros(n_prod, np.int64)
    on_order = np.zeros(n_prod, np.int64)
    arrivals = np.zeros((n_prod, n_days + 1), np.int64)  # last column = beyond horizon
    shipped = np.zeros((n_prod, n_days), np.int64)
    eod = np.zeros((n_prod, n_days), np.int64)
    moves: list[tuple[np.ndarray, np.ndarray, str, np.ndarray]] = []

    def record(d: int, idx: np.ndarray, kind: str, qty: np.ndarray) -> None:
        if len(idx):
            moves.append((np.full(len(idx), d), idx, kind, qty))

    for d in range(n_days):
        opening = np.flatnonzero(first == d)
        on_hand[opening] += order_up_to[opening]
        record(d, opening, "OPENING", order_up_to[opening])

        if d == risk_start:
            # Planted stock risk: top up to exactly cover the remaining demand plus a few days.
            idx = prod.stock_risk_idx
            target = demand[idx, d:].sum(axis=1) + np.ceil(avg[idx] * STOCK_RISK_COVER_DAYS).astype(np.int64)
            delta = target - on_hand[idx]
            record(d, idx[delta > 0], "RECEIPT", delta[delta > 0])
            record(d, idx[delta < 0], "ADJUSTMENT", delta[delta < 0])
            on_hand[idx] = target

        arrived = np.flatnonzero(arrivals[:, d])
        on_hand[arrived] += arrivals[arrived, d]
        on_order[arrived] -= arrivals[arrived, d]
        record(d, arrived, "RECEIPT", arrivals[arrived, d])

        ship = np.minimum(demand[:, d], on_hand)
        on_hand -= ship
        shipped[:, d] = ship

        if month_start[d]:
            pick = (rng.random(n_prod) < ADJUST_SHARE) & (d >= first) & (d < last) & ~is_stockout & ~is_risk
            adj = np.maximum(rng.integers(-3, 4, n_prod), -on_hand)
            idx = np.flatnonzero(pick & (adj != 0))
            on_hand[idx] += adj[idx]
            record(d, idx, "ADJUSTMENT", adj[idx])

        eod[:, d] = on_hand

        # Like an ERP's replenishment run: re-plan from the demand of the last few weeks.
        history = np.minimum(d + 1 - first, RECENT_DAYS)
        window_start = np.clip(d + 1 - history, 0, d + 1)
        recent = (cum_demand[:, d + 1] - cum_demand[all_products, window_start]) / np.maximum(history, 1)
        rate = np.where(history >= 7, recent, avg)
        rp_today = np.maximum(np.ceil(rate * (prod.lead + SAFETY_DAYS) + swing), 2)
        up_to_today = rp_today + np.maximum(np.ceil(rate * cover_days), 5)

        need = np.flatnonzero((d >= first) & (d < stop_ordering) & (on_hand + on_order <= rp_today))
        if len(need):
            qty = (up_to_today[need] - on_hand[need] - on_order[need]).astype(np.int64)
            arrive = d + prod.lead[need]
            delayed = is_stockout[need] & (arrive >= block_start) & (arrive <= block_end)
            arrive[delayed] = block_end + 1  # planted supplier delay
            arrive[is_risk[need] & (arrive >= risk_start)] = n_days  # planted: never arrives in the period
            arrive = np.minimum(arrive, n_days)
            np.add.at(arrivals, (need, arrive), qty)
            on_order[need] += qty

    sale_p, sale_d = np.nonzero(shipped)
    moves.append((sale_d, sale_p, "SALE", -shipped[sale_p, sale_d]))
    movements = pd.DataFrame(
        {
            "day": np.concatenate([m[0] for m in moves]),
            "product_id": np.concatenate([m[1] for m in moves]) + 1,
            "movement_type": np.concatenate([np.full(len(m[1]), m[2]) for m in moves]),
            "quantity": np.concatenate([m[3] for m in moves]).astype(np.int64),
        }
    )
    type_order = {"OPENING": 0, "RECEIPT": 1, "ADJUSTMENT": 2, "SALE": 3}
    movements = movements.sort_values(
        ["day", "product_id", "movement_type"], key=lambda s: s.map(type_order) if s.name == "movement_type" else s
    ).reset_index(drop=True)
    movements.insert(0, "movement_id", np.arange(1, len(movements) + 1))
    movements.insert(1, "movement_date", cal.to_dates(movements.pop("day")))
    return _Stock(demand, shipped, eod, reorder_point, movements)


def _apply_fulfilment(lines: pd.DataFrame, invoices: pd.DataFrame, shipped: np.ndarray) -> pd.DataFrame:
    """Cut invoice lines down to what was actually shipped (first come, first served)."""
    cancelled = invoices["cancelled"].to_numpy()[lines["inv"].to_numpy()]
    live = lines[~cancelled].sort_values(["prod", "day", "inv"], kind="stable")
    qty = live["qty"].to_numpy()
    before = live.groupby(["prod", "day"], sort=False)["qty"].cumsum().to_numpy() - qty
    kept = np.clip(shipped[live["prod"].to_numpy(), live["day"].to_numpy()] - before, 0, qty)
    lines = lines.copy()
    lines.loc[live.index, "qty"] = kept
    return lines[lines["qty"] > 0].reset_index(drop=True)


def _assemble_invoices(
    cal: _Calendar, invoices: pd.DataFrame, lines: pd.DataFrame, customers: pd.DataFrame,
    prices: pd.DataFrame, rng: np.random.Generator,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    inv = invoices.loc[np.unique(lines["inv"])].rename_axis("inv").reset_index()
    inv = inv.sort_values(["day", "cust", "inv"], kind="stable").reset_index(drop=True)
    inv["invoice_id"] = np.arange(1, len(inv) + 1)
    inv["invoice_date"] = cal.to_dates(inv["day"])
    year = inv["invoice_date"].dt.year
    seq = inv.groupby(year).cumcount() + 1
    inv["invoice_no"] = "SI-" + year.astype(str) + "-" + seq.map("{:06d}".format)
    inv["customer_id"] = inv["cust"] + 1
    inv["rep_id"] = customers["rep_id"].to_numpy()[inv["cust"]]
    inv["currency_code"] = "USD"
    inv["status"] = np.where(inv["cancelled"], "Cancelled", "Posted")
    inv["created_at"] = inv["invoice_date"] + pd.Timedelta(hours=8) + pd.to_timedelta(rng.integers(0, 600, len(inv)), unit="m")
    header = inv[["invoice_id", "invoice_no", "invoice_date", "customer_id", "rep_id", "currency_code", "status", "created_at"]]

    ln = lines.copy()
    ln["invoice_id"] = pd.Series(inv["invoice_id"].to_numpy(), index=inv["inv"].to_numpy()).reindex(ln["inv"]).to_numpy()
    ln["product_id"] = ln["prod"] + 1
    ln["invoice_date"] = cal.to_dates(ln["day"])
    ln = pd.merge_asof(
        ln.sort_values("invoice_date"),
        prices[["product_id", "valid_from", "list_price", "standard_cost"]].sort_values("valid_from"),
        left_on="invoice_date", right_on="valid_from", by="product_id", direction="backward",
    )
    ln = ln.sort_values(["invoice_id", "product_id"], kind="stable").reset_index(drop=True)
    ln["invoice_line_id"] = np.arange(1, len(ln) + 1)
    ln["line_no"] = ln.groupby("invoice_id").cumcount() + 1
    ln["quantity"] = ln["qty"].astype(np.int64)
    ln["unit_price"] = ln["list_price"].round(2)
    ln["discount_pct"] = ln["disc"].round(2)
    ln["net_amount"] = (ln["quantity"] * ln["unit_price"] * (1 - ln["discount_pct"] / 100)).round(2)
    ln["unit_cost"] = ln["standard_cost"].round(4)
    line_table = ln[["invoice_line_id", "invoice_id", "line_no", "product_id", "quantity", "unit_price", "discount_pct", "net_amount", "unit_cost"]]
    return header.copy(), line_table.copy()


def _inject_dq_errors(
    header: pd.DataFrame, lines: pd.DataFrame, rng: np.random.Generator
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """Plant data-quality errors that the ETL checks must catch."""
    posted = header.loc[header["status"] == "Posted", "invoice_id"].to_numpy()
    candidates = lines.index[lines["invoice_id"].isin(posted)].to_numpy()
    picks = rng.choice(candidates, DQ_NEGATIVE + DQ_MISSING_PRICE + DQ_ORPHAN, replace=False)
    neg, missing, orphan = np.split(picks, [DQ_NEGATIVE, DQ_NEGATIVE + DQ_MISSING_PRICE])
    lines = lines.copy()
    events: list[dict] = []

    for i in neg:
        events.append(_dq_event("dq_negative_quantity", "invoice_line", lines.at[i, "invoice_line_id"],
                                f"quantity {lines.at[i, 'quantity']} entered as {-lines.at[i, 'quantity']}"))
    lines.loc[neg, ["quantity", "net_amount"]] *= -1

    for i in missing:
        events.append(_dq_event("dq_missing_price", "invoice_line", lines.at[i, "invoice_line_id"], "unit_price and net_amount are NULL"))
    lines.loc[missing, ["unit_price", "net_amount"]] = np.nan

    for k, i in enumerate(orphan):
        bad_id = ORPHAN_PRODUCT_BASE + k
        events.append(_dq_event("dq_orphan_record", "invoice_line", lines.at[i, "invoice_line_id"],
                                f"product_id {bad_id} does not exist in PRODUCTS"))
        lines.at[i, "product_id"] = bad_id

    touched = lines.loc[picks, "invoice_id"].unique()
    source_ids = rng.choice(np.setdiff1d(posted, touched), DQ_DUPLICATES, replace=False)
    dup_header = header[header["invoice_id"].isin(source_ids)].copy()
    new_ids = dict(zip(dup_header["invoice_id"], header["invoice_id"].max() + 1 + np.arange(len(dup_header))))
    dup_header["invoice_id"] = dup_header["invoice_id"].map(new_ids)
    dup_header["created_at"] += pd.Timedelta(hours=2)
    dup_lines = lines[lines["invoice_id"].isin(source_ids)].copy()
    dup_lines["invoice_id"] = dup_lines["invoice_id"].map(new_ids)
    dup_lines["invoice_line_id"] = lines["invoice_line_id"].max() + 1 + np.arange(len(dup_lines))
    for _, row in dup_header.iterrows():
        events.append(_dq_event("dq_duplicate_invoice", "invoice", row["invoice_no"],
                                f"invoice entered twice (second copy invoice_id {row['invoice_id']})"))

    header = pd.concat([header, dup_header], ignore_index=True)
    lines = pd.concat([lines, dup_lines], ignore_index=True)
    return header, lines, events


def _dq_event(event_type: str, entity_type: str, key, effect: str) -> dict:
    return dict(event_type=event_type, entity_type=entity_type, entity_key=str(key), entity_name="",
                start_date=None, end_date=None, detect_by="data_quality", expected_effect=effect)


# ---------------------------------------------------------------- ground truth


def _describe_events(
    cfg: GeneratorConfig, plan: EventPlan, cal: _Calendar, tables: dict[str, pd.DataFrame],
    prod: _Products, cust: _Customers, stock: _Stock, dq_events: list[dict],
) -> pd.DataFrame:
    """Planted events with effect sizes measured on the generated (clean) data."""
    header, lines = tables["SALES_INVOICE_HEADER"], tables["SALES_INVOICE_LINE"]
    products, customers = tables["PRODUCTS"], tables["CUSTOMERS"]
    sales = lines.merge(header[header["status"] == "Posted"], on="invoice_id")
    sales = sales.merge(products[["product_id", "category", "product_group"]], on="product_id")
    sales = sales.merge(customers[["customer_id", "region_id"]], on="customer_id")

    def weekly(mask: pd.Series, col: str, start: date, weeks: int) -> float:
        lo, hi = pd.Timestamp(start), pd.Timestamp(start) + pd.Timedelta(weeks=weeks)
        window = mask & (sales["invoice_date"] >= lo) & (sales["invoice_date"] < hi)
        return float(sales.loc[window, col].sum()) / weeks

    def ago(d: date, weeks: int) -> date:
        return d - timedelta(weeks=weeks)

    end = cfg.end_date
    events: list[dict] = []

    abc = customers.iloc[cust.churn_idx]
    base = weekly(sales["customer_id"] == abc["customer_id"], "net_amount", ago(plan.churn_start, 12), 12)
    events.append(dict(event_type="customer_churn", entity_type="customer", entity_key=abc["customer_code"],
                       entity_name=abc["customer_name"], start_date=plan.churn_start, end_date=end, detect_by="anomalies,pvm",
                       expected_effect=f"no purchases from start_date; avg weekly revenue before was {base:,.0f} USD"))

    in_group = sales["product_group"] == PRICE_INCREASE_GROUP
    q_before = weekly(in_group, "quantity", ago(plan.price_increase_date, 12), 12)
    q_after = weekly(in_group, "quantity", plan.price_increase_date, 12)
    events.append(dict(event_type="price_increase", entity_type="product_group", entity_key=PRICE_INCREASE_GROUP,
                       entity_name=PRICE_INCREASE_GROUP, start_date=plan.price_increase_date, end_date=end, detect_by="pvm",
                       expected_effect=f"list price +{PRICE_INCREASE:.0%}; weekly volume {q_before:,.0f} -> {q_after:,.0f} units "
                                       f"({q_after / q_before - 1:+.0%}, 12 weeks before vs after)"))

    b0, b1 = cal.day(plan.stockout_block_start), cal.day(plan.stockout_block_end)
    for p in prod.stockout_idx:
        zero = np.flatnonzero(stock.eod[p, b0 : b1 + 1] == 0)
        lost = stock.demand[p, b0 : b1 + 2] - stock.shipped[p, b0 : b1 + 2]
        first_zero = plan.stockout_block_start + timedelta(days=int(zero[0])) if len(zero) else plan.stockout_block_start
        events.append(dict(event_type="stock_out", entity_type="product", entity_key=products.at[p, "sku"],
                           entity_name=products.at[p, "product_name"], start_date=first_zero, end_date=plan.stockout_block_end,
                           detect_by="forecast,anomalies",
                           expected_effect=f"supplier delay; stock at zero on {len(zero)} days; lost demand {int(lost.sum()):,} units"))

    snacks = sales["category"] == CAMPAIGN_CATEGORY
    q_base = weekly(snacks, "quantity", ago(plan.campaign_start, 4), 4)
    q_campaign = weekly(snacks, "quantity", plan.campaign_start, 1)
    events.append(dict(event_type="campaign_spike", entity_type="category", entity_key=CAMPAIGN_CATEGORY,
                       entity_name=CAMPAIGN_CATEGORY, start_date=plan.campaign_start, end_date=plan.campaign_end, detect_by="anomalies,pvm",
                       expected_effect=f"one-week promotion (+{CAMPAIGN_EXTRA_DISCOUNT:.0f} pp discount); weekly volume "
                                       f"{q_base:,.0f} -> {q_campaign:,.0f} units (x{q_campaign / q_base:.1f} vs prior 4 weeks)"))

    west = sales["region_id"] == DROP_REGION + 1
    r_before = weekly(west, "net_amount", ago(plan.region_drop_start, 8), 8)
    r_after = weekly(west, "net_amount", plan.region_drop_start, 3)
    events.append(dict(event_type="region_drop", entity_type="region", entity_key=REGIONS[DROP_REGION][0],
                       entity_name=REGIONS[DROP_REGION][1], start_date=plan.region_drop_start, end_date=end, detect_by="anomalies,pvm",
                       expected_effect=f"order rate -{1 - REGION_DROP_FACTOR:.0%}; weekly revenue {r_before:,.0f} -> {r_after:,.0f} USD "
                                       f"({r_after / r_before - 1:+.0%} vs prior 8 weeks)"))

    for p in prod.stock_risk_idx:
        recent = stock.shipped[p, -28:].mean()
        cover = stock.eod[p, -1] / recent if recent else float("inf")
        events.append(dict(event_type="stock_risk", entity_type="product", entity_key=products.at[p, "sku"],
                           entity_name=products.at[p, "product_name"], start_date=plan.stock_risk_start, end_date=end, detect_by="forecast",
                           expected_effect=f"replenishment stopped; stock {int(stock.eod[p, -1]):,} units at end_date "
                                           f"= {cover:.1f} days of cover at last-28-day sales rate"))

    out = pd.DataFrame(events + dq_events)
    out.insert(0, "event_id", np.arange(1, len(out) + 1))
    return out


# ---------------------------------------------------------------- entry points


def generate(cfg: GeneratorConfig) -> GeneratedData:
    """Generate all source tables and the planted-event ground truth (no I/O)."""
    cfg.validate()
    rng = np.random.default_rng(cfg.seed)
    fake = Faker("en_US")
    fake.seed_instance(cfg.seed)
    plan = EventPlan.from_end_date(cfg.end_date)
    cal = _Calendar(cfg.start_date, cfg.n_days)

    regions = _build_regions()
    reps = _build_reps(cfg, rng, fake)
    customers, cust = _build_customers(cfg, rng, fake, reps)
    products, prod = _build_products(cfg, rng, fake)
    _build_baskets(cust, prod, rng)
    prices = _build_price_history(cfg, plan, products, prod, rng)

    invoices, raw_lines = _simulate_orders(cfg, plan, cal, cust, prod, rng)
    stock = _simulate_stock(plan, cal, prod, invoices, raw_lines, rng)
    lines = _apply_fulfilment(raw_lines, invoices, stock.shipped)
    header, line_table = _assemble_invoices(cal, invoices, lines, customers, prices, rng)
    products["reorder_point"] = stock.reorder_point

    clean = {"SALES_INVOICE_HEADER": header, "SALES_INVOICE_LINE": line_table, "PRODUCTS": products, "CUSTOMERS": customers}
    header, line_table, dq_events = _inject_dq_errors(header, line_table, rng)
    events = _describe_events(cfg, plan, cal, clean, prod, cust, stock, dq_events)

    tables = {
        "REGIONS": regions,
        "SALES_REPS": reps,
        "CUSTOMERS": customers,
        "PRODUCTS": products,
        "PRODUCT_PRICE_HISTORY": prices,
        "SALES_INVOICE_HEADER": header,
        "SALES_INVOICE_LINE": line_table,
        "STOCK_MOVEMENTS": stock.movements,
    }
    return GeneratedData(cfg, plan, tables, events)


def write_to_db(tables: dict[str, pd.DataFrame]) -> None:
    """Replace the contents of the erp.* source tables (created by sql/01_source_schema.sql)."""
    from sqlalchemy import text

    from analyst.config import get_engine

    engine = get_engine()
    with engine.begin() as conn:
        for name in reversed(TABLE_ORDER):
            conn.execute(text(f"DELETE FROM {SOURCE_SCHEMA}.{name}"))
        for name in TABLE_ORDER:
            tables[name].to_sql(name, conn, schema=SOURCE_SCHEMA, if_exists="append", index=False, chunksize=20_000)


def _parse_end_date(value: str) -> date:
    return last_full_week_end(date.today()) if value == "latest" else date.fromisoformat(value)


def main(argv: list[str] | None = None) -> int:
    defaults = GeneratorConfig()
    parser = argparse.ArgumentParser(description="Generate synthetic ERP data with planted events.")
    parser.add_argument("--seed", type=int, default=defaults.seed)
    parser.add_argument("--end-date", type=_parse_end_date, default=defaults.end_date,
                        help="a Sunday as YYYY-MM-DD, or 'latest' for the last complete week")
    parser.add_argument("--weeks", type=int, default=defaults.weeks)
    parser.add_argument("--customers", type=int, default=defaults.n_customers)
    parser.add_argument("--products", type=int, default=defaults.n_products)
    parser.add_argument("--reps", type=int, default=defaults.n_reps)
    parser.add_argument("--events-file", type=Path, default=DEFAULT_EVENTS_FILE)
    parser.add_argument("--no-db", action="store_true", help="do not write to SQL Server")
    args = parser.parse_args(argv)

    cfg = GeneratorConfig(args.seed, args.end_date, args.weeks, args.customers, args.products, args.reps)
    t0 = time.perf_counter()
    data = generate(cfg)
    t_gen = time.perf_counter() - t0

    args.events_file.parent.mkdir(parents=True, exist_ok=True)
    data.events.to_csv(args.events_file, index=False, lineterminator="\n")

    print(f"Period : {cfg.start_date} .. {cfg.end_date} ({cfg.weeks} weeks), seed {cfg.seed}")
    for name in TABLE_ORDER:
        print(f"  {name:<22} {len(data.tables[name]):>9,} rows")
    posted = data.tables["SALES_INVOICE_HEADER"].query("status == 'Posted'")["invoice_id"]
    revenue = data.tables["SALES_INVOICE_LINE"].query("invoice_id in @posted")["net_amount"].sum()
    print(f"Posted net revenue: {revenue:,.0f} USD")
    print(f"Planted events: {len(data.events)} -> {args.events_file}")
    print(f"Generated in {t_gen:.1f}s")

    if not args.no_db:
        t1 = time.perf_counter()
        write_to_db(data.tables)
        print(f"Loaded into SQL Server schema '{SOURCE_SCHEMA}' in {time.perf_counter() - t1:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
