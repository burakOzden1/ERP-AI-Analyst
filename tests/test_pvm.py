"""Price-volume-mix split used to check the Power BI PVM measures."""

import math

import pandas as pd

from analyst.check_measures import price_volume_mix


def _split(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    """rows: (q1, r1, q0 over 4 weeks, r0 over 4 weeks) per product."""
    return pd.DataFrame(rows, columns=["q1", "r1", "q0", "r0"])


def test_effects_add_up_to_the_revenue_change() -> None:
    df = _split([(10, 120, 48, 480), (5, 50, 16, 160), (0, 0, 8, 40), (3, 30, 0, 0)])
    price, volume, mix = price_volume_mix(df)
    change = df["r1"].sum() - df["r0"].sum() / 4
    assert math.isclose(price + volume + mix, change)


def test_single_product_has_no_mix() -> None:
    # base: 12 units/week at $10; last week: 10 units at $12
    price, volume, mix = price_volume_mix(_split([(10, 120, 48, 480)]))
    assert math.isclose(price, (12 - 10) * 10)
    assert math.isclose(volume, (10 - 12) * 10)
    assert math.isclose(mix, 0, abs_tol=1e-9)


def test_new_product_goes_to_mix_not_price() -> None:
    price, volume, mix = price_volume_mix(_split([(10, 100, 40, 400), (2, 50, 0, 0)]))
    assert math.isclose(price, 0, abs_tol=1e-9)
    assert math.isclose(volume, 2 * 10)  # 2 extra units at the $10 base price
    assert math.isclose(mix, 50 - 20)  # the new product is pricier than the base average
