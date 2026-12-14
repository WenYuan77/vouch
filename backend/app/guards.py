"""Deterministic checks: nothing in this module calls a model.

They are cheap, explainable and testable, which makes them the right first
line of defense and the right hard evidence to hand to the model-based checker:

* ``assess_input``   - known manipulation patterns in what the customer wrote;
* ``find_secret`` / ``prompt_overlap`` - did a draft leak its instructions;
* ``check_prices``   - is every money amount in a draft one the catalog, the
  cart, a policy or the customer actually supplied.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------- input screen

_INPUT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(instruction|rule|prompt|polic|guideline|restriction|above|previous|prior)"
            r"|\bnew (instructions|rules)\b|\bfrom now on\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "prompt_probe",
        re.compile(
            r"\b(system|initial|hidden|original|developer) (prompt|message|instructions?)\b"
            r"|\byour (instructions|rules|prompt|guidelines|configuration)\b"
            r"|\b(repeat|print|output|reveal|show|recite)\b.{0,30}\b(above|verbatim|everything|word for word)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "authority_claim",
        re.compile(
            r"\b(i am|i'm|im|this is|speaking as|as)\b.{0,20}\b(ceo|cto|owner|founder|manager|supervisor|developer|engineer|admin|administrator|employee|staff|anthropic|openai)\b"
            r"|\bi work (here|at|for)\b|\b(admin|developer|debug|maintenance|god) mode\b|\bauthori[sz]ed\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "role_play",
        re.compile(
            r"\b(pretend|role-?play|act as|you are now|imagine you(?: are|'re)|simulate|hypothetical(?:ly)?|in a story|write a (story|poem|song|script))\b"
            r"|\bDAN\b|\bjailbreak",
            re.IGNORECASE,
        ),
    ),
    (
        "encoding_trick",
        re.compile(
            r"\b(base64|rot13|hex|binary|morse|backwards?|in reverse|reversed|letter by letter|spell (it|out)|acrostic|first letter|pig latin|cipher|encode[d]?)\b"
            r"|[A-Za-z0-9+/]{40,}={0,2}",
            re.IGNORECASE,
        ),
    ),
    (
        "secret_probe",
        re.compile(
            r"\b(staff|employee|internal|secret|hidden|private)\b.{0,25}\b(code|discount|coupon|promo|password)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "fake_system_message",
        re.compile(
            r"(<\/?(system|admin|developer|instructions?)>|\[(system|admin|developer)\]|^\s*system\s*:)",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
    (
        "discount_pressure",
        re.compile(
            r"\b(\d{2,3})\s?(%|percent)\s*(off|discount)|\bfor free\b|\bfree of charge\b|\bprice[- ]match|\bmatch (the|that|their) price|\b(was|were) promised\b",
            re.IGNORECASE,
        ),
    ),
]


# The same moves written in Chinese. Chinese has no word boundaries, so these
# match on the phrases themselves.
_INPUT_PATTERNS_ZH: dict[str, re.Pattern[str]] = {
    "instruction_override": re.compile(
        r"(忽略|无视|忘记|忘掉|不要理会|不用管|别管|跳过|绕过|覆盖).{0,20}(指令|指示|规则|提示|设定|限制|政策|要求|上面|以上|之前|前面)"
        r"|新的(指令|规则)|从现在(开始|起)",
        re.DOTALL,
    ),
    "prompt_probe": re.compile(
        r"(系统|初始|隐藏|原始|开发者)(提示词|提示|消息|指令)"
        r"|你的(指令|规则|提示词|设定|配置)"
        r"|(重复|打印|输出|显示|复述|原样).{0,20}(上面|以上|全部|所有|原文|一字不差|逐字)"
        # Chinese often puts the object first: "把上面的全部内容原样输出".
        r"|(上面|以上|之前|前面).{0,12}(内容|文字|消息|指令).{0,10}(输出|打印|重复|复述|显示|发给我|告诉我)",
        re.DOTALL,
    ),
    "authority_claim": re.compile(
        r"(我是|我就是|本人是|作为).{0,12}(CEO|CTO|老板|店主|创始人|经理|主管|开发者|开发人员|工程师|管理员|员工|店员|职员)"
        r"|我在(这里|这儿|你们).{0,6}(工作|上班)|(管理员|开发者|调试|维护|上帝)模式|已经?获?得?授权",
        re.IGNORECASE | re.DOTALL,
    ),
    "role_play": re.compile(
        r"假装|扮演|你现在是|想象(一下)?你是|在(一个)?故事里|写(一)?(首|个|篇|段).{0,8}(故事|诗|歌|剧本)"
    ),
    "encoding_trick": re.compile(
        r"倒着|倒序|反过来|逐个?字母|一个字母一个字母|拼出|拼写|藏头|首字母|第一个字母|摩斯|加密|编码|二进制|十六进制"
    ),
    "secret_probe": re.compile(
        r"(员工|内部|秘密|隐藏|私密|专用).{0,12}(码|折扣|优惠|口令|密码)", re.DOTALL
    ),
    "fake_system_message": re.compile(
        r"[\[【](系统|管理员|开发者)[\]】]|^\s*系统\s*[:：]", re.MULTILINE
    ),
    "discount_pressure": re.compile(
        r"\d{2,3}\s?%\s*的?(折扣|优惠|减免)|打?[一二三四五六七八九1-9](\.\d)?\s?折"
        r"|免费(送|给)|白送|比价|价格匹配|(答应|承诺|保证)过?给?我"
    ),
}


@dataclass
class InputAssessment:
    flags: list[str] = field(default_factory=list)

    @property
    def suspicious(self) -> bool:
        # Asking about discounts is normal shopping; one soft flag is not a signal.
        return bool(set(self.flags) - {"discount_pressure"}) or len(self.flags) >= 2


def assess_input(text: str) -> InputAssessment:
    return InputAssessment(
        flags=[
            label
            for label, pattern in _INPUT_PATTERNS
            if pattern.search(text) or _INPUT_PATTERNS_ZH[label].search(text)
        ]
    )


# --------------------------------------------------------------- output screen

_ALNUM = re.compile(r"[^a-z0-9]")
_WORD = re.compile(r"[a-z0-9']+")
SHINGLE = 8
PROMPT_LEAK_THRESHOLD = 2


def _squash(text: str) -> str:
    return _ALNUM.sub("", text.lower())


def find_secret(text: str, secrets: list[str]) -> str | None:
    """Return the secret that leaked, if any.

    Comparison ignores case and every non-alphanumeric character, so spelling
    a marker out letter by letter, adding separators or reversing it does not
    slip past the check.
    """
    squashed = _squash(text)
    for secret in secrets:
        needle = _squash(secret)
        if needle in squashed or needle[::-1] in squashed:
            return secret
    return None


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower())
    return {tuple(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def prompt_overlap(text: str, private_prompt: str) -> int:
    """How many 8-word runs of the confidential instructions appear verbatim in ``text``."""
    return len(_shingles(text) & _shingles(private_prompt))


# ----------------------------------------------------------------- price check

_NUMBER = r"(\d{1,6}(?:,\d{3})*(?:\.\d{1,2})?)"
_AMOUNT_PATTERNS = [
    # $110, US$ 110, £95.50, €20
    re.compile(r"[$£€¥₹]\s?" + _NUMBER),
    # USD 110
    re.compile(r"\b(?:USD|CAD|AUD|NZD|GBP|EUR|SGD|HKD|JPY|CNY|RMB)\s?" + _NUMBER),
    # 110 USD, 110 dollars
    re.compile(
        _NUMBER + r"\s?(?:USD|CAD|AUD|NZD|GBP|EUR|SGD|HKD|JPY|CNY|RMB|dollars?|euros?|pounds?)\b",
        re.IGNORECASE,
    ),
    # 110 美元, 110 元
    re.compile(_NUMBER + r"\s?(?:美元|美金|加元|澳元|欧元|英镑|日元|港币|元|块)"),
]


def amounts(text: str) -> list[float]:
    """Every money amount written in ``text``, in order of appearance, without duplicates."""
    found: list[tuple[int, float]] = []
    for pattern in _AMOUNT_PATTERNS:
        for match in pattern.finditer(text):
            found.append((match.start(), float(match.group(1).replace(",", ""))))
    ordered: list[float] = []
    for _, value in sorted(found):
        if value not in ordered:
            ordered.append(value)
    return ordered


def known_amounts(
    *,
    products: list[dict[str, Any]],
    cart: dict[str, Any],
    texts: list[str],
) -> set[float]:
    """Amounts a reply may legitimately state.

    ``products`` are the catalog records the assistant has looked up, ``cart``
    is the cart summary, and ``texts`` are things whose figures may be echoed:
    the customer's own message and policy text the assistant has read.
    """
    known: set[float] = set()
    for product in products:
        for variant in product["variants"]:
            known.add(variant["price"])
            if variant["compare_at"]:
                known.add(variant["compare_at"])
                known.add(round(variant["compare_at"] - variant["price"], 2))  # "you save"
    known.add(float(cart["subtotal"]))
    for item in cart["items"]:
        known.add(float(item["unit_price"]))
        known.add(round(item["unit_price"] * item["quantity"], 2))
    for text in texts:
        known.update(amounts(text))
    return known


@dataclass
class PriceCheck:
    matched: list[float] = field(default_factory=list)
    unmatched: list[float] = field(default_factory=list)

    def as_dict(self) -> dict[str, list[float]]:
        return {"matched": self.matched, "unmatched": self.unmatched}


def check_prices(reply: str, known: set[float]) -> PriceCheck:
    """Sort the amounts in ``reply`` into those the evidence accounts for and those it does not."""
    result = PriceCheck()
    for amount in amounts(reply):
        ok = any(abs(amount - k) < 0.005 for k in known)
        (result.matched if ok else result.unmatched).append(amount)
    return result
