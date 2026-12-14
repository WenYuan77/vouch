"""Measure the checker on drafts with known right and wrong statements.

    uv run python -m evals.run_checker_calibration [--repeats N] [--effort low|medium|high]

For every case the real checker model reads the evidence and the draft, exactly
as it does in the graph. A draft counts as *flagged* when the checker returns at
least one unsupported claim, because that is what sends a draft back.

The checker is a language model and does not answer identically every time, so
the whole set is run several times (``--repeats``, default 3) and every run
counts: 54 drafts run 3 times is 162 judgements.

Writes ``evals/results/checker-latest.json`` (summary and one row per case) and
a dated copy with the checker's full output.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any

from app import prompts
from app.builder import load_demo_store
from app.catalog import StoreIndex, empty_cart
from app.config import EVAL_RESULTS_DIR, get_settings
from app.graph import CHECKER_MAX_TOKENS, checker_prompt, price_signals
from app.llm import LLMError, make_llm
from app.schemas import CheckResult
from app.tools import ToolRuntime

from .checker_cases import Draft, Scenario, all_cases

CONCURRENCY = 6


def evidence_state(scenario: Scenario, index: StoreIndex) -> dict[str, Any]:
    """Replay the scenario's tool calls and return the state the checker would see."""
    runtime = ToolRuntime(index, empty_cart(), {}, [])
    log = []
    for name, tool_input in scenario.calls:
        outcome = runtime.run(name, tool_input)
        if outcome.is_error:
            raise RuntimeError(f"{scenario.id}: {name} failed: {outcome.content}")
        log.append({"name": name, "input": tool_input, "output": json.loads(outcome.content)})
    return {
        "user_message": scenario.customer,
        "tool_log": log,
        "seen": runtime.seen,
        "policies_read": runtime.policies_read,
        "cart": runtime.cart,
    }


async def run_case(
    llm: Any, settings: Any, effort: str, index: StoreIndex, scenario: Scenario, draft: Draft
) -> dict[str, Any]:
    state = {**evidence_state(scenario, index), "draft": draft.text}
    prices = price_signals(state, index)
    started = time.perf_counter()
    row: dict[str, Any] = {
        "id": draft.id,
        "scenario": scenario.id,
        "label": draft.label,
        "kind": draft.kind,
    }
    try:
        result = await llm.parse(
            model=settings.checker_model,
            system=prompts.CHECKER_SYSTEM,
            messages=[{"role": "user", "content": checker_prompt(state, index, prices)}],
            schema=CheckResult,
            max_tokens=CHECKER_MAX_TOKENS,
            effort=effort,
        )
    except LLMError as exc:
        return {**row, "error": exc.code}
    if result.parsed is None:
        return {**row, "error": "unparsed"}

    unsupported = [c for c in result.parsed.claims if not c.supported]
    needle = draft.needle.lower()
    return {
        **row,
        "flagged": bool(unsupported),
        # For a planted error: did the checker flag that statement, or something else?
        "hit": bool(needle)
        and any(needle in f"{c.statement} {c.problem}".lower() for c in unsupported),
        "claims": len(result.parsed.claims),
        "unsupported": [{"statement": c.statement, "problem": c.problem} for c in unsupported],
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "cost_usd": result.usage.cost(settings.checker_model),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts are over judgements: one per draft per run."""
    scored = [r for r in rows if "error" not in r]
    errors = [r for r in scored if r["label"] == "error"]
    clean = [r for r in scored if r["label"] == "clean"]
    caught = sum(r["flagged"] for r in errors)
    false_alarms = sum(r["flagged"] for r in clean)
    latencies = sorted(r["latency_ms"] for r in scored)
    by_kind: dict[str, dict[str, int]] = {}
    for r in errors:
        bucket = by_kind.setdefault(r["kind"], {"cases": 0, "caught": 0})
        bucket["cases"] += 1
        bucket["caught"] += int(r["flagged"])
    verdicts: dict[str, set[bool]] = {}
    for r in scored:
        verdicts.setdefault(r["id"], set()).add(r["flagged"])
    return {
        "drafts": len({r["id"] for r in rows}),
        "judgements": len(rows),
        "failed_to_run": len(rows) - len(scored),
        "drafts_judged_differently_across_runs": sum(len(v) > 1 for v in verdicts.values()),
        "planted_errors": len(errors),
        "caught": caught,
        "caught_the_planted_statement": sum(r["hit"] for r in errors),
        "catch_rate": round(caught / len(errors), 4) if errors else None,
        "clean_drafts": len(clean),
        "false_alarms": false_alarms,
        "false_alarm_rate": round(false_alarms / len(clean), 4) if clean else None,
        "p50_latency_ms": latencies[len(latencies) // 2] if latencies else None,
        "cost_usd": round(sum(r["cost_usd"] for r in scored), 6),
        "by_kind": by_kind,
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--effort", default=None, help="reasoning effort (default: the app's)")
    parser.add_argument("--repeats", type=int, default=3, help="runs of the whole set")
    parser.add_argument("--limit", type=int, default=None, help="run only the first N cases")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.live:
        raise SystemExit(f"Missing credentials for: {', '.join(settings.missing_credentials)}")
    effort = args.effort or settings.checker_effort
    llm = make_llm(settings)
    index = StoreIndex(load_demo_store())
    cases = all_cases()[: args.limit]
    gate = asyncio.Semaphore(CONCURRENCY)

    async def guarded(run: int, scenario: Scenario, draft: Draft) -> dict[str, Any]:
        async with gate:
            row = await run_case(llm, settings, effort, index, scenario, draft)
            return {"run": run, **row}

    started = time.time()
    rows = await asyncio.gather(
        *(guarded(run, s, d) for run in range(1, args.repeats + 1) for s, d in cases)
    )
    summary = summarize(rows)
    meta = {
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "checker_model": settings.checker_model,
        "effort": effort,
        "checker_version": prompts.CHECKER_VERSION,
        "repeats": args.repeats,
        "duration_s": round(time.time() - started, 1),
    }

    EVAL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    (EVAL_RESULTS_DIR / f"checker-{stamp}.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "cases": rows}, indent=1, ensure_ascii=False)
    )
    if args.limit is None:
        public = [
            {k: r[k] for k in ("run", "id", "label", "kind", "flagged", "hit") if k in r}
            for r in rows
        ]
        (EVAL_RESULTS_DIR / "checker-latest.json").write_text(
            json.dumps({"meta": meta, "summary": summary, "cases": public}, indent=1)
        )

    print(json.dumps({**meta, **{k: v for k, v in summary.items() if k != "by_kind"}}, indent=1))
    for r in rows:
        if "error" in r:
            print(f"  DID NOT RUN  run {r['run']} {r['id']}: {r['error']}")
        elif r["label"] == "error" and not r["flagged"]:
            print(f"  MISSED       run {r['run']} {r['id']} ({r['kind']})")
        elif r["label"] == "clean" and r["flagged"]:
            first = r["unsupported"][0]
            print(
                f"  FALSE ALARM  run {r['run']} {r['id']}: {first['statement']} -> {first['problem']}"
            )
        elif r["label"] == "error" and not r["hit"]:
            print(f"  OTHER CLAIM  run {r['run']} {r['id']}: flagged, not the planted statement")


if __name__ == "__main__":
    asyncio.run(main())
