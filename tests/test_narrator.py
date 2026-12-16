"""The why engine, the number gate and the narrator. No database and no API call."""

import pandas as pd
import pytest

from analyst.narrator import FIGURES_ONLY, Draft, WriterError, figures_only, narrate, review
from analyst.number_gate import check_numbers
from analyst.pvm import WeekData, build_facts

WK = 100


def _split(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["name", "q1", "r1", "q0", "r0"])


@pytest.fixture()
def facts() -> dict:
    """Baseline $1,000 a week, last week $880 (-12.0%); ABC Ltd. stopped buying 6 weeks ago."""
    weekly = pd.DataFrame({
        "week_index": range(WK - 52, WK + 1),
        "week_start": pd.date_range("2025-11-17", periods=53, freq="7D"),
        "revenue": [1000.0] * 52 + [880.0],
        "cost": [700.0] * 52 + [616.0],
    }).set_index("week_index")
    buys = [(1, "ABC Ltd.", w, 500.0) for w in range(WK - 20, WK - 5)]
    buys += [(2, "Delta 24 Foods", w, 400.0) for w in range(WK - 20, WK + 1)]
    buys += [(3, "One-off Inc.", WK - 10, 50.0)]
    return build_facts(WeekData(
        week_index=WK, weekly=weekly,
        products=_split([("Green Tea", 40, 480, 200, 2400), ("Cola", 40, 400, 160, 1600)]),
        customers=_split([("Delta 24 Foods", 40, 400, 200, 2000), ("Other", 40, 480, 160, 2000)])
        .assign(region=["North", "West"]),
        regions=_split([("West", 30, 300, 200, 2000), ("North", 50, 580, 160, 2000)]),
        customer_weeks=pd.DataFrame(buys, columns=["customer_key", "name", "week_index", "revenue"])
        .assign(region="North"),
        stock=pd.DataFrame([("GT-1", "Green Tea", 14, 60, 280), ("CO-1", "Cola", 7, 900, 280), ("OLD-1", "Old", 7, 5, 0)],
                           columns=["sku", "name", "lead_time_days", "units", "sold"]),
    ))


# ---------------------------------------------------------------- facts

def test_revenue_change_and_effects_add_up(facts) -> None:
    assert facts["revenue"]["change_usd"] == -120
    assert facts["revenue"]["change_pct"] == -12.0
    why = facts["why"]
    assert why["price_effect_usd"] + why["volume_effect_usd"] + why["mix_effect_usd"] == pytest.approx(-120, abs=2)


def test_drivers_use_the_share_of_declines(facts) -> None:
    (west,) = facts["regions"]["largest_declines"]
    assert (west["name"], west["change_usd"], west["share_of_all_declines_pct"]) == ("West", -200, 100.0)
    assert facts["regions"]["largest_gains"][0]["name"] == "North"


def test_only_regular_buyers_count_as_lapsed(facts) -> None:
    (abc,) = facts["lapsed_customers"]
    assert (abc["name"], abc["weeks_without_purchase_weeks"], abc["avg_weekly_revenue_before_usd"]) == ("ABC Ltd.", 6, 500)


def test_stock_risk_ignores_products_without_sales(facts) -> None:
    assert [p["name"] for p in facts["stock_risk"]["products"]] == ["Green Tea"]
    assert facts["stock_risk"]["products"][0]["cover_days"] == 6.0


# ---------------------------------------------------------------- number gate

@pytest.mark.parametrize("text", [
    "Revenue fell 12.0% to $880.",
    "Revenue fell 12% to $0.88K.",
    "The change was -$120 (−12.0%).",
    "ABC Ltd. has not bought for 6 weeks.",
    "ABC Ltd. has not bought for six weeks.",
    "Against the 4-week average, West lost $200.",
    "Delta 24 Foods is below its baseline.",  # the 24 belongs to the name
    "Green Tea has 6.0 days of cover and a 14-day lead time.",
    "Review the stock of GT-1.",
    "No figures here.",
])
def test_gate_accepts_calculated_figures(facts, text) -> None:
    assert check_numbers(text, facts) == []


@pytest.mark.parametrize("text", [
    "Revenue fell 13% to $880.",
    "Revenue was $881.",
    "Revenue was $0.9K.",  # rounded too far
    "Revenue changed by +$120.",  # wrong sign
    "Revenue fell $12.",  # right digits, wrong unit
    "Revenue was 880.",  # money without its unit
    "ABC Ltd. has not bought for 9 days.",
    "ABC Ltd. has not bought for seven weeks.",
    "Revenue fell by half.",
    "Orders doubled.",
    "Losses may reach thousands of dollars.",
    "Expect a recovery in Q4.",
    "Call them by 27 November.",
    "Revenue was $1.2 million.",
])
def test_gate_rejects_anything_else(facts, text) -> None:
    assert check_numbers(text, facts)


# ---------------------------------------------------------------- narrator

GOOD = Draft(["Revenue fell 12.0% to $880."], ["Call ABC Ltd.", "Reorder Green Tea.", "Review West."])
BAD = Draft(["Revenue fell 15.0% to $880."], GOOD.actions)


class FakeWriter:
    model = "fake-model"

    def __init__(self, *answers) -> None:
        self.answers, self.prompts = list(answers), []

    def write(self, prompt: str) -> Draft:
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_good_draft_is_used(facts) -> None:
    insight = narrate(facts, FakeWriter(GOOD))
    assert (insight.draft, insight.model_name) == (GOOD, "fake-model")


def test_wrong_number_gets_one_retry_with_the_problem(facts) -> None:
    writer = FakeWriter(BAD, GOOD)
    assert narrate(facts, writer).draft == GOOD
    assert "15.0%" in writer.prompts[1] and "does not match" in writer.prompts[1]


def test_two_wrong_drafts_fall_back_to_figures(facts, caplog) -> None:
    writer = FakeWriter(BAD, BAD, GOOD)
    insight = narrate(facts, writer)
    assert insight.model_name == FIGURES_ONLY
    assert "15.0%" not in insight.commentary
    assert len(writer.prompts) == 2  # never a third call
    assert "rejected by the number gate" in caplog.text


def test_api_failure_falls_back_to_figures(facts) -> None:
    insight = narrate(facts, FakeWriter(WriterError("no connection")))
    assert insight.model_name == FIGURES_ONLY and insight.problems == ["no connection"]


def test_shape_is_checked(facts) -> None:
    assert review(Draft(["a"] * 4, GOOD.actions), facts)
    assert review(Draft(GOOD.sentences, ["Call ABC Ltd."]), facts)
    assert review(Draft(["x" * 400], GOOD.actions), facts)


def test_customer_in_the_wrong_region_is_rejected(facts) -> None:
    def with_action(action: str) -> list[str]:
        return review(Draft(GOOD.sentences, [action, *GOOD.actions[1:]]), facts)

    assert with_action("Review West, starting with Delta 24 Foods.") == ["Delta 24 Foods belongs to North, not West"]
    assert with_action("Review West, starting with Other.") == []
    assert with_action("Call Delta 24 Foods in the North region.") == []


def test_figures_only_text_passes_its_own_gate(facts) -> None:
    assert review(figures_only(facts), facts) == []


def test_figures_only_works_without_risks_or_lapsed_customers(facts) -> None:
    facts["lapsed_customers"] = []
    facts["stock_risk"] |= {"products": [], "products_at_risk": 0}
    assert review(figures_only(facts), facts) == []
