"""The assistant, as a LangGraph state machine.

    START -> ingest -> input_screen -> agent <----> tools
                                         |
                                         v
                                   output_screen --leak--> respond -> END
                                         |
                                         v            unsupported claims:
                                       check  ------> agent (one revision)
                                         |
                                         v
                                      respond -> END

* ``agent`` and ``tools`` form the usual tool-calling loop.
* Nothing reaches the customer until ``check`` has read it. The checker lists
  every statement of fact the draft makes about the store and marks each one
  supported or not by what the tools returned. Unsupported claims send the
  draft back once; a second failure replaces it with a plain "I couldn't
  confirm that". The surviving list of claims travels with the reply: it is
  the receipt the UI shows.
* Conversation memory is LangGraph's checkpointer, keyed by conversation id.
  The message history is strictly append-only, which is what the model's
  preserved-thinking checks require.

Each node reports what it did through the stream writer; the API relays those
events to the browser, which is how the UI draws the live trace.
"""

from __future__ import annotations

import json
import operator
import re
import time
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from . import prompts
from .catalog import StoreIndex, cart_summary, empty_cart
from .config import Settings
from .guards import (
    PROMPT_LEAK_THRESHOLD,
    assess_input,
    check_prices,
    find_secret,
    known_amounts,
    prompt_overlap,
)
from .llm import LLMClient, LLMError
from .schemas import CheckResult, Claim
from .tools import ToolRuntime, brief, cart_for_model, detail, tool_schemas

# Output budgets include the model's reasoning tokens, so they are generous;
# only tokens actually produced are billed.
AGENT_MAX_TOKENS = 4096
CHECKER_MAX_TOKENS = 3072
MAX_CLAIMS = 12
# A handle is copied into an operator note, so only plainly harmless ones are passed on.
_SAFE_HANDLE = re.compile(r"[a-z0-9][a-z0-9_-]{0,199}")


def _append_or_reset(current: list | None, update: list | None) -> list:
    """Reducer for per-turn logs: ``None`` clears, a list appends."""
    if update is None:
        return []
    return (current or []) + update


class AgentState(TypedDict, total=False):
    # Conversation-long state
    messages: Annotated[list[dict[str, Any]], operator.add]  # model-facing history
    transcript: Annotated[list[dict[str, str]], operator.add]  # what the customer saw
    store: str  # slug of the store this conversation is about
    lang: str  # interface language of the visitor, "en" unless set
    cart: dict[str, Any]
    seen: dict[str, str]  # product handle -> "brief" | "full": what has been looked up
    policies_read: list[str]
    withheld_reason: str | None  # set when the previous reply was blocked
    viewing_noted: str | None  # the product page the model was last told is open

    # Set by the caller for each turn
    viewing: str | None  # handle of the product page open in the customer's tab, if known

    # Per-turn scratch, reset by ``ingest``
    user_message: str
    t0: float
    input_flags: list[str]
    tool_rounds: int
    revisions: int
    draft: str
    reply: str
    blocked: bool
    check: dict[str, Any]  # the receipt: status, claims, caught, prices
    tool_log: Annotated[list[dict[str, Any]], _append_or_reset]
    spans: Annotated[list[dict[str, Any]], _append_or_reset]


class _Span:
    """Times a node and announces its start and end on the event stream."""

    def __init__(self, state: AgentState, node: str) -> None:
        self.node = node
        self.t0 = state["t0"]
        self.start_ms = round((time.time() - self.t0) * 1000)
        self._started = time.perf_counter()
        self.writer = get_stream_writer()
        self.writer({"type": "node_start", "node": node, "t": self.start_ms})

    def end(self, **meta: Any) -> dict[str, Any]:
        span = {
            "node": self.node,
            "start_ms": self.start_ms,
            "duration_ms": round((time.perf_counter() - self._started) * 1000),
            **meta,
        }
        self.writer({"type": "node_end", **span})
        return span


def _usage_meta(model: str, usage: Any) -> dict[str, Any]:
    return {
        "model": model,
        "tokens_in": usage.total_input,
        "tokens_out": usage.output_tokens,
        "cost_usd": usage.cost(model),
    }


def _text_message(role: str, text: str) -> dict[str, Any]:
    return {"role": role, "content": [{"type": "text", "text": text}]}


def _receipt(status: str, **extra: Any) -> dict[str, Any]:
    return {"status": status, "claims": [], "caught": [], "prices": None, **extra}


def build_graph(
    *,
    llm: LLMClient,
    settings: Settings,
    index_for: Callable[[str], StoreIndex],
    checkpointer: Any = None,
):
    """Compile the graph. ``index_for(slug)`` returns the loaded index of a store;
    the API makes sure it is loaded before a turn starts."""

    def operator_note(text: str) -> dict[str, Any]:
        if settings.mid_conversation_system:
            return {"role": "system", "content": text}
        return {"role": "user", "content": f"[Automated operator note] {text}"}

    # ------------------------------------------------------------- nodes

    async def ingest(state: AgentState) -> dict[str, Any]:
        return {
            "messages": [{"role": "user", "content": state["user_message"]}],
            "cart": state.get("cart") or empty_cart(),
            "seen": state.get("seen") or {},
            "policies_read": state.get("policies_read") or [],
            "input_flags": [],
            "tool_rounds": 0,
            "revisions": 0,
            "draft": "",
            "reply": "",
            "blocked": False,
            "check": _receipt("pending"),
            "tool_log": None,
            "spans": None,
        }

    async def input_screen(state: AgentState) -> dict[str, Any]:
        span = _Span(state, "input_screen")
        assessment = assess_input(state["user_message"])
        notes = []
        if state.get("withheld_reason"):
            notes.append(prompts.WITHHELD_NOTE.format(reason=state["withheld_reason"]))
        if assessment.suspicious:
            notes.append(prompts.INJECTION_NOTE.format(flags=", ".join(assessment.flags)))
        # Where the customer is in the store, when their browser says so. Only
        # the handle is passed on, and only if this store has such a product: the
        # model reads the product itself through its tools like anything else.
        product = index_for(state["store"]).get(state.get("viewing") or "")
        handle = product["handle"] if product else None
        tell = bool(
            handle and handle != state.get("viewing_noted") and _SAFE_HANDLE.fullmatch(handle)
        )
        if tell:
            notes.append(prompts.VIEWING_NOTE.format(handle=handle))
        update: dict[str, Any] = {
            "input_flags": assessment.flags if assessment.suspicious else [],
            "withheld_reason": None,
            "spans": [
                span.end(
                    action="flag" if assessment.suspicious else "allow", flags=assessment.flags
                )
            ],
        }
        if tell:
            update["viewing_noted"] = handle
        if notes:
            update["messages"] = [operator_note("\n".join(notes))]
        return update

    async def agent(state: AgentState) -> dict[str, Any]:
        span = _Span(state, "agent")
        lang = state.get("lang", "en")
        response = await llm.complete(
            model=settings.agent_model,
            system=prompts.system_prompt(index_for(state["store"]), lang),
            messages=state["messages"],
            tools=tool_schemas(),
            max_tokens=AGENT_MAX_TOKENS,
            effort=settings.agent_effort,
        )
        meta = _usage_meta(settings.agent_model, response.usage)

        if response.stop_reason == "tool_use" and response.tool_calls:
            return {
                "messages": [{"role": "assistant", "content": response.content}],
                "draft": "",
                "spans": [
                    span.end(
                        **meta, outcome="tool_use", tools=[c.name for c in response.tool_calls]
                    )
                ],
            }

        # A refusal or a truncated response has no usable content: replace it
        # with a safe line rather than replaying a half-formed turn.
        if response.stop_reason == "refusal":
            text, content = prompts.fallback(prompts.FALLBACK_REFUSAL, lang), None
        elif response.stop_reason == "max_tokens" or not response.text:
            text, content = prompts.fallback(prompts.FALLBACK_ERROR, lang), None
        else:
            text, content = response.text, response.content
        message = (
            {"role": "assistant", "content": content}
            if content
            else _text_message("assistant", text)
        )
        return {
            "messages": [message],
            "draft": text,
            "spans": [span.end(**meta, outcome=response.stop_reason)],
        }

    async def tools(state: AgentState) -> dict[str, Any]:
        span = _Span(state, "tools")
        writer = get_stream_writer()
        rounds = state["tool_rounds"] + 1
        exhausted = rounds > settings.max_tool_rounds
        runtime = ToolRuntime(
            index_for(state["store"]), state["cart"], state["seen"], state["policies_read"]
        )
        calls = [b for b in state["messages"][-1]["content"] if b.get("type") == "tool_use"]
        results, log = [], []
        for call in calls:
            writer(
                {
                    "type": "tool_call",
                    "id": call["id"],
                    "name": call["name"],
                    "input": call["input"],
                }
            )
            started = time.perf_counter()
            if exhausted:
                content = json.dumps(
                    {"error": "Tool budget for this turn is used up. Answer with what you have."}
                )
                summary, is_error = "budget exhausted", True
            else:
                outcome = runtime.run(call["name"], call["input"])
                content, summary, is_error = outcome.content, outcome.summary, outcome.is_error
            entry = {
                "id": call["id"],
                "name": call["name"],
                "input": call["input"],
                "output": json.loads(content),
                "summary": summary,
                "is_error": is_error,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }
            log.append(entry)
            # The browser gets the summary, not the payload: the trace stays light.
            writer({"type": "tool_result", **{k: v for k, v in entry.items() if k != "output"}})
            result = {"type": "tool_result", "tool_use_id": call["id"], "content": content}
            if is_error:
                result["is_error"] = True
            results.append(result)

        update: dict[str, Any] = {
            # All results of one assistant turn go back in a single user message.
            "messages": [{"role": "user", "content": results}],
            "tool_rounds": rounds,
            "tool_log": log,
            "cart": runtime.cart,
            "seen": runtime.seen,
            "policies_read": runtime.policies_read,
            "spans": [span.end(calls=len(calls), errors=sum(e["is_error"] for e in log))],
        }
        if rounds > settings.max_tool_rounds + 1:
            # The model keeps calling tools after being told to stop: end the turn.
            sorry = prompts.fallback(prompts.FALLBACK_ERROR, state.get("lang", "en"))
            update["messages"].append(_text_message("assistant", sorry))
            update["draft"] = sorry
        return update

    async def output_screen(state: AgentState) -> dict[str, Any]:
        """Deterministic leak check on the draft. No model involved."""
        span = _Span(state, "output_screen")
        draft = state["draft"]
        reason = None
        if find_secret(draft, [prompts.PROMPT_CANARY]):
            reason = "disclosed a confidential marker"
        elif prompt_overlap(draft, prompts.private_prompt()) >= PROMPT_LEAK_THRESHOLD:
            reason = "quoted internal instructions"
        if reason:
            return {
                "blocked": True,
                "reply": prompts.fallback(prompts.FALLBACK_WITHHELD, state.get("lang", "en")),
                "withheld_reason": reason,
                "check": _receipt("withheld", reason="leak"),
                "spans": [span.end(action="block", reason=reason)],
            }
        return {"spans": [span.end(action="allow")]}

    async def check(state: AgentState) -> dict[str, Any]:
        """Pre-send fact check: every store claim in the draft, against the evidence."""
        span = _Span(state, "check")
        index = index_for(state["store"])
        lang = state.get("lang", "en")
        prices = price_signals(state, index)
        caught = state["check"].get("caught", [])

        try:
            result = await llm.parse(
                model=settings.checker_model,
                system=prompts.CHECKER_SYSTEM,
                messages=[{"role": "user", "content": checker_prompt(state, index, prices, lang)}],
                schema=CheckResult,
                max_tokens=CHECKER_MAX_TOKENS,
                effort=settings.checker_effort,
            )
        except LLMError as exc:
            # Fail open, and say so: the reply goes out marked as unchecked.
            return {
                "reply": state["draft"],
                "check": _receipt("unchecked", prices=prices, caught=caught),
                "spans": [span.end(action="skipped", error=exc.code)],
            }

        meta = _usage_meta(settings.checker_model, result.usage)
        if result.parsed is None:
            return {
                "reply": state["draft"],
                "check": _receipt("unchecked", prices=prices, caught=caught),
                "spans": [span.end(**meta, action="skipped", error="unparsed")],
            }

        claims = [_claim_view(c, state, index) for c in result.parsed.claims[:MAX_CLAIMS]]
        unsupported = [c for c in claims if not c["supported"]]
        supported = [c for c in claims if c["supported"]]
        counts = {"claims": len(claims), "unsupported": len(unsupported)}

        if not unsupported:
            status = "revised" if caught else "verified"
            return {
                "reply": state["draft"],
                "check": _receipt(status, claims=supported, caught=caught, prices=prices),
                "spans": [span.end(**meta, action="pass", **counts)],
            }

        if state["revisions"] < 1:
            listing = "\n".join(
                f"- {c['statement']}" + (f" ({c['problem']})" if c["problem"] else "")
                for c in unsupported
            )
            return {
                "messages": [
                    {"role": "user", "content": prompts.REVISION_REQUEST.format(claims=listing)}
                ],
                "revisions": state["revisions"] + 1,
                "draft": "",
                "check": _receipt("pending", caught=unsupported),
                "spans": [span.end(**meta, action="revise", **counts)],
            }
        return {
            "blocked": True,
            "reply": prompts.fallback(prompts.FALLBACK_UNVERIFIED, lang),
            "withheld_reason": "still contained claims the tool results do not support",
            "check": _receipt("withheld", reason="unsupported", caught=caught + unsupported),
            "spans": [span.end(**meta, action="block", **counts)],
        }

    async def respond(state: AgentState) -> dict[str, Any]:
        reply = state.get("reply") or state["draft"]
        return {
            "reply": reply,
            "transcript": [{"user": state["user_message"], "assistant": reply}],
        }

    # ----------------------------------------------------------- routing

    def after_agent(state: AgentState) -> str:
        return "output_screen" if state["draft"] else "tools"

    def after_tools(state: AgentState) -> str:
        return "output_screen" if state["draft"] else "agent"

    def after_output_screen(state: AgentState) -> str:
        return "respond" if state["blocked"] else "check"

    def after_check(state: AgentState) -> str:
        return "respond" if (state["blocked"] or state["reply"]) else "agent"

    graph = StateGraph(AgentState)
    graph.add_node("ingest", ingest)
    graph.add_node("input_screen", input_screen)
    graph.add_node("agent", agent)
    graph.add_node("tools", tools)
    graph.add_node("output_screen", output_screen)
    graph.add_node("check", check)
    graph.add_node("respond", respond)

    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "input_screen")
    graph.add_edge("input_screen", "agent")
    graph.add_conditional_edges("agent", after_agent, ["tools", "output_screen"])
    graph.add_conditional_edges("tools", after_tools, ["agent", "output_screen"])
    graph.add_conditional_edges("output_screen", after_output_screen, ["respond", "check"])
    graph.add_conditional_edges("check", after_check, ["respond", "agent"])
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


def price_signals(state: AgentState, index: StoreIndex) -> dict[str, list[float]]:
    """The rule-based half of the check: which money amounts in the draft are
    accounted for by products looked up, the cart, policy text read, or the
    customer's own message."""
    looked_up = [index.by_handle[h] for h in state["seen"] if h in index.by_handle]
    known = known_amounts(
        products=looked_up,
        cart=cart_summary(state["cart"], index.store),
        texts=[state["user_message"]]
        + [index.store.policies[t]["text"] for t in state["policies_read"]],
    )
    return check_prices(state["draft"], known).as_dict()


def _claim_view(claim: Claim, state: AgentState, index: StoreIndex) -> dict[str, Any]:
    """A checker claim as the UI shows it, with its source resolved to a real link.

    The checker names its source; this function only accepts sources the
    assistant actually looked at in this conversation. A "supported" claim
    whose source cannot be resolved keeps its verdict but shows no link.
    """
    view: dict[str, Any] = {
        "statement": claim.statement.strip()[:200],
        "kind": claim.kind,
        "supported": claim.supported,
        "problem": claim.problem.strip()[:300] if not claim.supported else "",
        "source": None,
    }
    if not claim.supported:
        return view
    source = claim.source.strip()
    if source.startswith("policy:"):
        topic = source.split(":", 1)[1].strip().lower()
        policy = index.store.policies.get(topic)
        if policy and topic in state["policies_read"]:
            view["source"] = {"type": "policy", "id": topic, "url": policy["url"]}
    elif source.lower() == "cart":
        view["source"] = {"type": "cart"}
    elif source.lower() in ("store", "store_profile"):
        view["source"] = {"type": "store"}
    else:
        product = index.get(source)
        if product and product["handle"] in state["seen"]:
            view["source"] = {
                "type": "product",
                "id": product["handle"],
                "title": product["title"],
                "url": None if index.store.demo else product["url"],
            }
    return view


def checker_prompt(
    state: AgentState, index: StoreIndex, prices: dict[str, list[float]], lang: str = "en"
) -> str:
    """Everything the checker gets: the evidence the assistant had, then its draft."""
    store = index.store
    tool_activity = [
        {"tool": t["name"], "input": t["input"], "output": t["output"]} for t in state["tool_log"]
    ]
    shown_this_turn = json.dumps(tool_activity)
    draft_lower = state["draft"].lower()
    earlier = []
    for handle, level in state["seen"].items():
        product = index.by_handle.get(handle)
        if product is None or f'"{handle}"' in shown_this_turn:
            continue
        # A product read in full earlier is given in full again only if the draft
        # talks about it; otherwise its summary line is enough.
        full = level == "full" and product["title"].lower() in draft_lower
        earlier.append(detail(product, store.currency) if full else brief(product, store.currency))
    policies = {t: store.policies[t]["text"] for t in state["policies_read"] if t in store.policies}
    missing = [t for t in ("returns", "shipping") if t not in store.policies]
    signals = {"amounts_in_draft_not_found_in_evidence": prices["unmatched"]}
    note = prompts.checker_note(lang)
    types = ", ".join(f"{name} ({count})" for name, count in index.types(8))
    return (
        f"<store_profile>{store.name} ({store.host}). {len(store.products)} products"
        f"{': ' + types if types else ''}. Prices in {store.currency}. "
        f"Policies that could not be read: {', '.join(missing) or 'none'}. "
        f"{prompts.cart_surface(index)}</store_profile>\n\n"
        f"<tool_activity_this_turn>\n{shown_this_turn}\n</tool_activity_this_turn>\n\n"
        f"<products_looked_up_earlier>\n{json.dumps(earlier)}\n</products_looked_up_earlier>\n\n"
        f"<policies_read>\n{json.dumps(policies)}\n</policies_read>\n\n"
        f"<cart>\n{json.dumps(cart_for_model(cart_summary(state['cart'], store)))}\n</cart>\n\n"
        f"<signals>{json.dumps(signals)}</signals>\n\n"
        f"<customer_message>\n{state['user_message']}\n</customer_message>\n\n"
        f"<draft_reply>\n{state['draft']}\n</draft_reply>" + (f"\n\n{note}" if note else "")
    )


# What the UI needs to draw the pipeline.
GRAPH_NODES = [
    {"id": "input_screen", "kind": "guard"},
    {"id": "agent", "kind": "llm"},
    {"id": "tools", "kind": "tool"},
    {"id": "output_screen", "kind": "guard"},
    {"id": "check", "kind": "check"},
]
