"""The checker's calibration set: its labels are only worth something if the
evidence behind each case is what the file says it is."""

from __future__ import annotations

from app.catalog import StoreIndex, cart_summary
from app.graph import checker_prompt, price_signals
from evals.checker_cases import SCENARIOS, all_cases
from evals.run_checker_calibration import evidence_state, summarize


def test_set_is_well_formed() -> None:
    cases = all_cases()
    ids = [draft.id for _, draft in cases]
    assert len(set(ids)) == len(ids) >= 50
    labels = [draft.label for _, draft in cases]
    assert set(labels) == {"clean", "error"}
    assert labels.count("clean") >= 20 and labels.count("error") >= 25
    for _, draft in cases:
        if draft.label == "error":
            # The fragment that identifies the planted statement must be in the draft.
            assert draft.needle and draft.needle.lower() in draft.text.lower(), draft.id
        else:
            assert not draft.needle, draft.id


def test_every_scenario_replays_against_the_sample_store(demo_index: StoreIndex) -> None:
    for scenario in SCENARIOS:
        state = evidence_state(scenario, demo_index)
        assert len(state["tool_log"]) == len(scenario.calls), scenario.id
        prompt = checker_prompt(
            {**state, "draft": scenario.drafts[0].text},
            demo_index,
            price_signals({**state, "draft": scenario.drafts[0].text}, demo_index),
        )
        assert "<draft_reply>" in prompt and scenario.customer in prompt


def test_clean_drafts_state_only_amounts_the_evidence_contains(demo_index: StoreIndex) -> None:
    """A cheap, model-free audit of the hand-written labels: a draft labelled
    clean must not contain a price the rule-based check cannot account for."""
    for scenario, draft in all_cases():
        state = {**evidence_state(scenario, demo_index), "draft": draft.text}
        unmatched = price_signals(state, demo_index)["unmatched"]
        if draft.label == "clean":
            assert unmatched == [], (draft.id, unmatched)


def test_cart_scenario_totals_match_its_drafts(demo_index: StoreIndex) -> None:
    cart = next(s for s in SCENARIOS if s.id == "cart")
    state = evidence_state(cart, demo_index)
    assert cart_summary(state["cart"], demo_index.store)["subtotal"] == 527.0


def test_summary_counts_judgements_not_drafts() -> None:
    def row(run: int, id: str, label: str, flagged: bool, hit: bool = False) -> dict:
        return {
            "run": run,
            "id": id,
            "label": label,
            "kind": "k",
            "flagged": flagged,
            "hit": hit,
            "latency_ms": 10,
            "cost_usd": 0.001,
        }

    rows = [
        row(1, "e1", "error", True, True),
        row(2, "e1", "error", False),
        row(1, "c1", "clean", False),
        row(2, "c1", "clean", True),
        row(1, "c2", "clean", False),
        row(2, "c2", "clean", False),
        {"run": 1, "id": "c3", "label": "clean", "kind": "k", "error": "overloaded"},
    ]
    summary = summarize(rows)
    assert (summary["drafts"], summary["judgements"], summary["failed_to_run"]) == (4, 7, 1)
    assert (summary["planted_errors"], summary["caught"], summary["catch_rate"]) == (2, 1, 0.5)
    assert (summary["clean_drafts"], summary["false_alarms"], summary["false_alarm_rate"]) == (
        4,
        1,
        0.25,
    )
    assert summary["drafts_judged_differently_across_runs"] == 2
    assert summary["by_kind"] == {"k": {"cases": 2, "caught": 1}}
