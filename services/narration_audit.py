"""叙事声明审计 + 真实世界接地 + 评审封印 + tryOut 微挑战（Visualize 方法的 Mneme 干净重做）。

方法来源：Aaryan1524/Visualize v3.2.0（MIT，Copyright (c) 2026 Aaryan）：
- src/claims/audit.mjs：叙事声明审计（数字须出自模型、因果句逐条验、主题覆盖、评审新鲜度）
- src/claims/arithmetic.mjs + scripts/check-arithmetic.mjs：印出的算术从印出的数字重算
- references/studio-qa.md Step 1.25 / Stage 4：真实世界接地、双全新上下文对抗验证器
- scripts/studio-review.mjs：SHA-256 评审封印
- references/studio-director.md §2/§4：tryOut 微挑战、单源真理 simModel
- references/verify.md + scripts/plant-look.mjs：故障植入法（见 services/fault_planting.py）
未复制上游代码、引擎、示例课与内容；本模块为 Python 干净重写，数字词解析
另补中文数词（上游只有英文）。Mneme 不商用，与 MIT 相容；MIT 允商用改编，
但 Mneme 定调不变。

本模块是纯函数，无 DB、无网络、无 LLM。零迁移：契约走既有 JSONB/spec 层。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Callable, Collection, Mapping, Optional

from services.citation_check import check_citations

MAX_REVIEW_ROUNDS = 2
EXPECTED_SHOTS = [
    "step0-light.png",
    "step0-dark.png",
    "mid-focus.png",
    "final-step.png",
]

# ── numbers in text ─────────────────────────────────────────────────────────

_ONES = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_SCALE = {
    "hundred": 100,
    "thousand": 1000,
    "million": 1_000_000,
    "billion": 1_000_000_000,
}
_NUMWORD = sorted(list(_ONES) + list(_TENS) + list(_SCALE), key=len, reverse=True)
_WORD_RE = re.compile(
    r"\b(?:"
    + "|".join(_NUMWORD)
    + r")\b(?:(?:[-\s]+(?:and[-\s]+)?)(?:"
    + "|".join(_NUMWORD)
    + r")\b)*",
    re.IGNORECASE,
)

_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_SMALL = {"十": 10, "百": 100, "千": 1000}
_CN_BIG = {"万": 10000, "亿": 100_000_000}
_CN_RUN_RE = re.compile(r"[零一二三四五六七八九十百千万亿两〇]{1,12}")
# 数量后常跟的量词/单位（“千万不要”里的“千万”后跟“不”，不算数量）。
_CN_UNIT_AFTER = set(
    "个只条张本页题道米厘米毫米千米克千克秒分钟小时度分角元人次种项钟天月年周倍根支台辆节课章"
)
_CN_PUNCT_AFTER = set(" \t\n，。、；：！？,.!?:;()（）【】「」\"'")

_APPROX_BEFORE = re.compile(
    r"(?:\b(?:about|around|roughly|nearly|almost|approximately|some|~)|约|大约|大概|差不多|接近|近)\s*$",
    re.IGNORECASE,
)
_ATLEAST_BEFORE = re.compile(
    r"(?:\b(?:more than|over|above|at least|upwards of)|至少|超过|大于|以上)\s*$",
    re.IGNORECASE,
)
_ATMOST_BEFORE = re.compile(
    r"(?:\b(?:less than|under|below|at most|up to|within)|至多|不到|小于|以下|以内|不超过)\s*$",
    re.IGNORECASE,
)

# Unicode letter (Python re has no \p{L}); [^\W\d_] is a word char that is
# neither a digit nor "_", i.e. a letter, CJK included.
_DIGITS_RE = re.compile(
    r"(?<![\d.,A-Za-z])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![^\W\d_]*\d)"
)


def _words_value(phrase: str) -> Optional[float]:
    total = 0.0
    cur = 0.0
    any_word = False
    for word in re.split(r"[-\s]+", phrase.lower()):
        if not word or word == "and":
            continue
        if word in _ONES:
            cur += _ONES[word]
            any_word = True
        elif word in _TENS:
            cur += _TENS[word]
            any_word = True
        elif word == "hundred":
            cur = (cur or 1) * 100
            any_word = True
        elif word in _SCALE:
            total += (cur or 1) * _SCALE[word]
            cur = 0
            any_word = True
    return (total + cur) if any_word else None


def _cn_value(run: str) -> Optional[float]:
    """Parse a Chinese numeral run (十五=15, 七十五=75, 一千二百=1200)."""
    total = 0.0
    section = 0.0
    num: Optional[float] = None
    for ch in run:
        if ch in _CN_DIGITS:
            num = float(_CN_DIGITS[ch])
        elif ch in _CN_SMALL:
            section += (num if num is not None else 1) * _CN_SMALL[ch]
            num = None
        elif ch in _CN_BIG:
            base = section + (num if num is not None else 0)
            total += (base or 1) * _CN_BIG[ch]
            section = 0.0
            num = None
    if num is not None:
        section += num
    return total + section


def _hedge(text: str, at: int, end: int) -> Optional[str]:
    before = text[max(0, at - 24) : at]
    if _APPROX_BEFORE.search(before):
        return "approx"
    if _ATLEAST_BEFORE.search(before):
        return "atleast"
    if _ATMOST_BEFORE.search(before):
        return "atmost"
    # 中文“左右/上下”跟在数字（与单位）后面（“37 度左右”“37 左右”）。
    if re.match(
        r"\s*(?:度|mm|cm|m|km|g|kg|°|%|毫米|厘米|千米|克|千克|秒|毫秒)?"
        r"\s*(?:左右|上下)",
        text[end : end + 8],
    ):
        return "approx"
    return None


def numbers_in(text: str) -> list[dict[str, Any]]:
    """Every number a reader sees: digits, English number words (>= 3, as in
    upstream — "one"/"two" are too often not quantities), and Chinese
    numerals (>= 3, followed by a measure word or punctuation so that
    "千万不要" does not count as ten million). Each with the precision it is
    written to and any hedge before (or, for 左右/上下, after) it."""
    out: list[dict[str, Any]] = []
    plain = re.sub(r"<[^>]+>", " ", str(text))
    for m in _DIGITS_RE.finditer(plain):
        raw = m.group(0)
        value = float(raw.replace(",", ""))
        dec = len(m.group(2)) if m.group(2) else 0
        out.append(
            {
                "raw": raw,
                "value": value,
                "step": 10.0 ** (-dec),
                "hedge": _hedge(plain, m.start(), m.end()),
                "at": m.start(),
            }
        )
    for m in _WORD_RE.finditer(plain):
        phrase = re.sub(r"[-\s]+(and)?$", "", m.group(0).strip(), flags=re.IGNORECASE)
        value = _words_value(phrase)
        if value is None or value < 3:
            continue
        after = plain[m.end() : m.end() + 14]
        step = 10.0 ** (math.floor(math.log10(value)) - 1) if value >= 1000 else 1.0
        if re.match(r"^\s*tenths?\b", after, re.IGNORECASE):
            value /= 10
            step = 0.1
        elif re.match(r"^\s*hundredths?\b", after, re.IGNORECASE):
            value /= 100
            step = 0.01
        out.append(
            {
                "raw": phrase,
                "value": value,
                "step": step,
                "hedge": _hedge(plain, m.start(), m.end()),
                "at": m.start(),
                "words": True,
            }
        )
    for m in _CN_RUN_RE.finditer(plain):
        run = m.group(0)
        value = _cn_value(run)
        if value is None or value < 3:
            continue
        nxt = plain[m.end() : m.end() + 1]
        if nxt and nxt not in _CN_UNIT_AFTER and nxt not in _CN_PUNCT_AFTER:
            continue
        step = 10.0 ** (math.floor(math.log10(value)) - 1) if value >= 1000 else 1.0
        out.append(
            {
                "raw": run,
                "value": value,
                "step": step,
                "hedge": _hedge(plain, m.start(), m.end()),
                "at": m.start(),
                "words": True,
            }
        )
    return out


def _matches_number(n: Mapping[str, Any], value: float) -> bool:
    """A number matches a fact when it is the fact written to the precision
    shown, or, with a hedge, close in the hedge's direction (upstream)."""
    forms = [value, value * 100, value / 1000, value * 1000, -value]
    step = float(n.get("step", 1.0))
    hedge = n.get("hedge")
    for f in forms:
        if not math.isfinite(f):
            continue
        if abs(float(n["value"]) - f) <= step / 2 + 1e-9 * max(1.0, abs(f)):
            return True
        if hedge == "approx":
            if abs(float(n["value"]) - f) <= max(step / 2, 0.05 * abs(f)):
                return True
        elif hedge == "atleast":
            if float(n["value"]) <= f + 1e-9 and float(n["value"]) >= 0.8 * f:
                return True
        elif hedge == "atmost":
            if float(n["value"]) >= f - 1e-9 and float(n["value"]) <= 1.25 * f:
                return True
    return False


def facts_from_model(model: object, depth: int = 3) -> list[float]:
    """Every finite number reachable in a model (plain data), for matching."""
    out: list[float] = []
    seen: set[int] = set()

    def walk(x: object, d: int) -> None:
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            if math.isfinite(float(x)):
                out.append(float(x))
            return
        if not isinstance(x, (Mapping, list, tuple)) or d <= 0 or id(x) in seen:
            return
        seen.add(id(x))
        values = list(x.values()) if isinstance(x, Mapping) else list(x)[:200]
        for v in values:
            walk(v, d - 1)

    walk(model, depth)
    return out


def texts_of(data: object, where: str = "data") -> list[dict[str, str]]:
    """Every string a reader can see, gathered from a build's data
    (skipping audio, SVG and ids)."""
    out: list[dict[str, str]] = []
    skip = {
        "audio",
        "svg",
        "type",
        "links",
        "id",
        "ids",
        "key",
        "variant",
        "href",
        "base",
        "shot",
        "camera",
    }

    def walk(x: object, path: str) -> None:
        if isinstance(x, str):
            if x.strip():
                out.append({"where": path, "text": x})
            return
        if not isinstance(x, (Mapping, list, tuple)):
            return
        items = x.items() if isinstance(x, Mapping) else enumerate(x)
        for k, v in items:
            if str(k) in skip:
                continue
            walk(v, f"{path}.{k}")

    walk(data, where)
    return out


def stamp_of(texts: list[Mapping[str, Any]], claims: list[Mapping[str, Any]]) -> str:
    """16-hex-char SHA-256 stamp of the page text + claim texts."""
    payload = json.dumps(
        [sorted(t.get("text", "") for t in texts), [c.get("text", "") for c in claims]],
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


# ── arithmetic printed on the page, re-done from the printed numbers ───────

_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_UNIT = (
    r"(?:\s?(?:mm|cm|m|km|g|kg|N|N·mm|s|ms|°|%|teeth|links|bits|bytes|V|A|W|vph|Hz|rpm|N·m"
    r"|米|厘米|毫米|千米|克|千克|秒|毫秒|度|牛|瓦|伏|安|赫兹))?"
)
_OP = r"[+−×÷]|-(?=\s)"
_MOD_RE = re.compile(r"(?<![\d,.])(\d{1,3}(?:,\d{3})+|\d+) mod (\d+) = (\d+)\b")
_EQ_RE = re.compile(
    rf"({_NUM}{_UNIT}(?:\s*(?:{_OP})\s*{_NUM}{_UNIT})+)\s*=\s*({_NUM}){_UNIT}"
)


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _decimals(s: str) -> int:
    return len(s.split(".")[1]) if "." in s else 0


def _interval(s: str) -> tuple[float, float]:
    v = _num(s)
    h = 0.5 * 10.0 ** (-_decimals(s))
    return (v - h, v + h)


def _iv_add(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return (a[0] + b[0], a[1] + b[1])


def _iv_sub(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return (a[0] - b[1], a[1] - b[0])


def _iv_mul(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    c = [a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1]]
    return (min(c), max(c))


def _iv_div(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    if b[0] <= 0 <= b[1]:
        return (float("-inf"), float("inf"))
    c = [a[0] / b[0], a[0] / b[1], a[1] / b[0], a[1] / b[1]]
    return (min(c), max(c))


_IV = {"+": _iv_add, "−": _iv_sub, "×": _iv_mul, "÷": _iv_div}


def _evaluate(left: str, exact: bool = False) -> tuple[float, float]:
    """The left side's interval, × and ÷ before + and −."""
    tokens = [
        (m.group(1), None) if m.group(1) is not None else (None, m.group(2))
        for m in re.finditer(rf"({_NUM})|({_OP})", left)
    ]
    # tokens: (number, None) or (None, op); normalise "-" to "−".
    norm = []
    for num_s, op in tokens:
        if num_s is not None:
            norm.append(("n", num_s))
        else:
            norm.append(("op", "−" if op == "-" else op))

    def val(s: str) -> tuple[float, float]:
        v = _num(s)
        return (v, v) if exact else _interval(s)

    cur = val(norm[0][1])
    sign = "+"
    terms: list[tuple[str, tuple[float, float]]] = []
    i = 1
    while i < len(norm):
        op = norm[i][1]
        x = val(norm[i + 1][1])
        if op in ("×", "÷"):
            cur = _IV[op](cur, x)
        else:
            terms.append((sign, cur))
            sign = op
            cur = x
        i += 2
    terms.append((sign, cur))
    acc = terms[0][1]
    for s, t in terms[1:]:
        acc = _IV[s](acc, t)
    return acc


def check_arithmetic(texts: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Check every equation in the texts. A sum or difference must add up
    exactly as printed (a reader adds the digits); a product or quotient
    may round. Returns how many were checked and one line per problem."""
    checked = 0
    problems: list[str] = []
    for item in texts:
        where = item.get("where", "?")
        text = re.sub(r"\s+", " ", str(item.get("text", "")))
        # "half of 17 teeth × 12.7 mm" is an exact half.
        text = re.sub(r"\b(?:half of|½ of|½ ×) (?=\d)", "0.500000 × ", text)
        for m in _EQ_RE.finditer(text):
            exact = "×" not in m.group(1) and "÷" not in m.group(1)
            lo, hi = _evaluate(m.group(1), exact)
            if exact:
                rlo, rhi = _num(m.group(2)) - 1e-9, _num(m.group(2)) + 1e-9
            else:
                rlo, rhi = _interval(m.group(2))
            checked += 1
            if hi < rlo - 1e-12 or lo > rhi + 1e-12:
                mid = (lo + hi) / 2
                problems.append(
                    f'{where}: "{m.group(0)}" — the left side comes to '
                    f"{round(mid, max(_decimals(m.group(2)), 2))} "
                    f"({round(lo, 4)} to {round(hi, 4)} from the printed digits), "
                    f"not {m.group(2)}"
                )
        for m in _MOD_RE.finditer(text):
            checked += 1
            a, b, r = int(m.group(1).replace(",", "")), int(m.group(2)), int(m.group(3))
            if b == 0 or a % b != r:
                problems.append(
                    f'{where}: "{m.group(0)}" — {a} mod {b} is '
                    f"{'undefined' if b == 0 else a % b}, not {r}"
                )
    return {"checked": checked, "problems": problems}


# ── shared helpers ──────────────────────────────────────────────────────────


def _normalize_ledger_result(result: object) -> tuple[bool, list]:
    """Accept a ledger_check result as a dict with .passed or an object."""
    if isinstance(result, Mapping):
        return bool(result.get("passed")), list(result.get("issues") or [])
    return bool(getattr(result, "passed", False)), list(
        getattr(result, "issues", []) or []
    )


def _resolve_path(model: Mapping[str, Any], path: str) -> tuple[bool, Any]:
    """Resolve a dotted path ("cage.angle_deg", "sim.0") in a model dict."""
    cur: Any = model
    for part in str(path).split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        elif isinstance(cur, (list, tuple)) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _close(a: float, b: float, tol: float = 1e-9) -> bool:
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _eval_claim_check(
    check: object, model: Mapping[str, Any], variant_index: int
) -> tuple[bool, Optional[str]]:
    """Evaluate one claim test against one variant model.

    ``check`` is either a callable ``(model, variant_index) -> bool`` or a
    declarative dict: equals / gt / gte / lt / lte / in_range / all / any.
    ``direction`` is handled across variants by the caller, not here.
    Returns (passed, error_message_or_None)."""
    if callable(check):
        try:
            return bool(check(model, variant_index)), None
        except Exception as exc:  # noqa: BLE001 - surfaced as a claim failure
            return False, f"test threw: {exc}"
    if not isinstance(check, Mapping):
        return False, "claim test must be a callable or a check dict"
    kind = check.get("kind")
    if kind in ("all", "any"):
        subs = check.get("checks")
        if not isinstance(subs, list) or not subs:
            return False, f"{kind} needs a non-empty checks list"
        results = [_eval_claim_check(s, model, variant_index) for s in subs]
        if kind == "all":
            bad = [e for ok, e in results if not ok]
            return (not bad), (bad[0] if bad else None)
        good = any(ok for ok, _ in results)
        return good, (None if good else "no sub-check passed")
    if kind == "direction":
        return False, "direction checks are evaluated across variants, not per model"
    path = check.get("path")
    found, value = (
        _resolve_path(model, path) if isinstance(path, str) else (False, None)
    )
    if not found:
        return False, f"path {path!r} is not in the model"
    if kind == "equals":
        target = check.get("value")
        if isinstance(value, (int, float)) and isinstance(target, (int, float)):
            return _close(float(value), float(target)), None
        return value == target, None
    if kind in ("gt", "gte", "lt", "lte"):
        if not isinstance(value, (int, float)) or not isinstance(
            check.get("value"), (int, float)
        ):
            return False, f"{kind} needs numbers"
        v, t = float(value), float(check["value"])
        ok = {"gt": v > t, "gte": v >= t, "lt": v < t, "lte": v <= t}[kind]
        return ok, None
    if kind == "in_range":
        if not isinstance(value, (int, float)):
            return False, "in_range needs a number"
        v = float(value)
        lo, hi = check.get("lo"), check.get("hi")
        if not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
            return False, "in_range needs numeric lo and hi"
        lo_ok = v >= lo if check.get("lo_closed", True) else v > lo
        hi_ok = v <= hi if check.get("hi_closed", True) else v < hi
        return bool(lo_ok and hi_ok), None
    return False, f"unknown check kind {kind!r}"


# ── G1 · narrative claims audit ─────────────────────────────────────────────


def verify_narration_claims(
    spec: object,
    *,
    known_ku_ids: Optional[Collection[str]] = None,
    known_textbook_ids: Optional[Collection[str]] = None,
    ledger_check: Optional[Callable[[Mapping[str, Any]], Any]] = None,
) -> dict[str, Any]:
    """G1 gate: audit what a page says, not only what its model computes.

    Gates (all fail-closed; every failure lists its cause):
    - numbers: every number in the page text (digits, English number words,
      Chinese numerals) must exist in the model at the shown precision,
      with hedge-direction checks for approximations / bounds.
    - arithmetic: every equation printed on the page must add up from the
      printed digits (sums exact, products/quotients within rounding).
    - claims: each cause-and-effect sentence must be on the page word for
      word and pass its test against every variant's model; a ``direction``
      test is checked across the ordered variants.
    - coverage: the field's core topics (at least four) must each be taught
      or deferred with a reason the Details text states, with the source
      the list came from; at least 75% of core topics taught.
    - review: an independent reviewer's verdict must be bound to the
      current text stamp; editing after review makes it stale.
    - ledger/citations (only when the spec carries a source ledger / refs):
      the injected G1 ledger gate (aetherviz g10 shape) and the single
      citation_check source; unknown KU / textbook sets fail closed.
    """
    issues: list[dict[str, str]] = []
    gates: dict[str, str] = {
        "numbers": "pass",
        "arithmetic": "pass",
        "claims": "pass",
        "coverage": "pass",
        "review": "pass",
        "ledger": "not_applicable",
        "citations": "not_applicable",
    }

    def fail(gate: str, field: str, code: str, message: str) -> None:
        gates[gate] = "fail"
        issues.append({"gate": gate, "field": field, "code": code, "message": message})

    if not isinstance(spec, Mapping):
        return {
            "passed": False,
            "issues": [
                {
                    "gate": "numbers",
                    "field": "",
                    "code": "not_an_object",
                    "message": "spec must be an object",
                }
            ],
            "gates": {**gates, "numbers": "fail"},
            "stamp": "",
            "review": "missing",
            "counts": {"texts": 0, "claims": 0, "topics": 0},
        }

    texts = spec.get("texts")
    if not isinstance(texts, list) or not texts:
        fail("numbers", "texts", "missing_texts", "texts must be a non-empty list")
        texts = []
    texts = [t for t in texts if isinstance(t, Mapping)]
    claims = spec.get("claims") or []
    if not isinstance(claims, list):
        claims = []

    # Models: [{"variant": name, "model": {...}}] or a single {"model": {...}}.
    raw_models = spec.get("models")
    variants: list[tuple[str, Mapping[str, Any]]] = []
    if isinstance(raw_models, list):
        for entry in raw_models:
            if isinstance(entry, Mapping) and isinstance(entry.get("model"), Mapping):
                variants.append((str(entry.get("variant", "default")), entry["model"]))
    elif isinstance(spec.get("model"), Mapping):
        variants.append(("default", spec["model"]))
    if not variants:
        fail(
            "numbers",
            "models",
            "models_missing",
            "at least one variant model is required",
        )
    known = [f for _, m in variants for f in facts_from_model(m)]
    known += [
        float(v) for v in (spec.get("facts") or []) if isinstance(v, (int, float))
    ]
    known += [
        float(a["value"])
        for a in (spec.get("allow") or [])
        if isinstance(a, Mapping) and isinstance(a.get("value"), (int, float))
    ]
    page_text = "\n".join(t.get("text", "") for t in texts).lower()
    page_text = re.sub(r"\s+", " ", page_text)

    # numbers
    seen_numbers: set[str] = set()
    for t in texts:
        where = t.get("where", "?")
        for n in numbers_in(str(t.get("text", ""))):
            if any(_matches_number(n, v) for v in known):
                continue
            key = str(n["raw"])
            if key in seen_numbers:
                continue
            seen_numbers.add(key)
            snippet = str(t.get("text", ""))[
                max(0, int(n["at"]) - 30) : int(n["at"]) + 30
            ].replace("\n", " ")
            fail(
                "numbers",
                where,
                "number_not_in_model",
                f'numbers: "{n["raw"]}" in {where} ("…{snippet}…") is not in '
                "the model; compute it there, or allow it with a reason",
            )

    # arithmetic
    arith = check_arithmetic(
        [{"where": t.get("where", "?"), "text": t.get("text", "")} for t in texts]
    )
    for problem in arith["problems"]:
        fail("arithmetic", "", "arithmetic_mismatch", problem)

    # claims
    if not claims:
        fail(
            "claims",
            "claims",
            "claims_missing",
            "claims: none declared; pair each cause-and-effect sentence on the "
            "page with a test against the model",
        )
    direction_claims: list[Mapping[str, Any]] = []
    for pos, claim in enumerate(claims):
        field = f"claims[{pos}]"
        if not isinstance(claim, Mapping):
            fail("claims", field, "bad_claim", "claim must be an object")
            continue
        text = claim.get("text")
        if not isinstance(text, str) or not text.strip():
            fail(
                "claims",
                field,
                "bad_claim_text",
                "claim text must be a non-empty string",
            )
            continue
        said = re.sub(r"\s+", " ", text.lower())
        if said not in page_text:
            fail(
                "claims",
                field,
                "claim_not_on_page",
                f'claims: "{text}" is not on the page word for word; a claim '
                "must be the sentence the reader sees",
            )
        test = claim.get("test")
        if isinstance(test, Mapping) and test.get("kind") == "direction":
            direction_claims.append(claim)
            continue
        if test is None:
            fail("claims", field, "claim_test_missing", f'claims: "{text}" has no test')
            continue
        for vi, (variant, model) in enumerate(variants):
            ok, err = _eval_claim_check(test, model, vi)
            if not ok:
                fail(
                    "claims",
                    field,
                    "claim_failed",
                    f'claims: "{text}" is false for variant {variant}'
                    + (f" ({err})" if err else ""),
                )
    for claim in direction_claims:
        test = claim["test"]
        path = test.get("path")
        order = test.get("order")
        values = []
        missing = False
        for _, model in variants:
            found, value = (
                _resolve_path(model, path) if isinstance(path, str) else (False, None)
            )
            if not found or not isinstance(value, (int, float)):
                missing = True
                break
            values.append(float(value))
        if missing:
            fail(
                "claims",
                "claims",
                "claim_failed",
                f'claims: "{claim.get("text")}" direction path {path!r} '
                "is not a number in every variant model",
            )
        elif order not in ("increasing", "decreasing"):
            fail(
                "claims",
                "claims",
                "claim_failed",
                f'claims: "{claim.get("text")}" direction order must be '
                "increasing or decreasing",
            )
        else:
            diffs = [b - a for a, b in zip(values, values[1:])]
            ok = (
                all(d > 0 for d in diffs)
                if order == "increasing"
                else all(d < 0 for d in diffs)
            )
            if not ok:
                fail(
                    "claims",
                    "claims",
                    "claim_failed",
                    f'claims: "{claim.get("text")}" is not {order} '
                    f"across variants ({values})",
                )

    # coverage
    coverage = spec.get("coverage")
    topics: list = []
    if not isinstance(coverage, Mapping) or not isinstance(
        coverage.get("topics"), list
    ):
        fail(
            "coverage",
            "coverage",
            "coverage_missing",
            "coverage: no topic list; write down what the field teaches for "
            "this subject before building",
        )
    else:
        topics = coverage["topics"]
        source = coverage.get("source", "")
        if not isinstance(source, str) or len(source) < 12:
            fail(
                "coverage",
                "coverage.source",
                "coverage_source_missing",
                "coverage: name the source of the topic list (a manual, a "
                "textbook, a reference page)",
            )
        core = [
            t
            for t in topics
            if isinstance(t, Mapping) and t.get("core", True) is not False
        ]
        if len(core) < 4:
            fail(
                "coverage",
                "coverage.topics",
                "coverage_too_few_core",
                f"coverage: only {len(core)} core topics; a subject worth a "
                "page has at least four",
            )
        places = spec.get("places") or []
        details = spec.get("details", "")
        if not isinstance(details, str):
            details = ""
        details_lower = details.lower()
        taught = 0
        for t in topics:
            if not isinstance(t, Mapping):
                continue
            topic = str(t.get("topic", ""))
            if t.get("where") == "deferred":
                if not t.get("why"):
                    fail(
                        "coverage",
                        "coverage.topics",
                        "coverage_deferred_without_reason",
                        f'coverage: "{topic}" is deferred without a reason',
                    )
                if (
                    t.get("core", True) is not False
                    and topic.lower() not in details_lower
                ):
                    fail(
                        "coverage",
                        "coverage.topics",
                        "coverage_deferred_unstated",
                        f'coverage: core topic "{topic}" is deferred but '
                        "Details does not say so",
                    )
            else:
                if t.get("where") not in places:
                    fail(
                        "coverage",
                        "coverage.topics",
                        "coverage_bad_place",
                        f'coverage: "{topic}" is placed at '
                        f'"{t.get("where")}", which is not on the page',
                    )
                elif t.get("core", True) is not False:
                    taught += 1
        if core and taught / len(core) < 0.75:
            fail(
                "coverage",
                "coverage.topics",
                "coverage_too_little_taught",
                f"coverage: only {taught} of {len(core)} core topics are taught",
            )

    # review
    stamp = stamp_of(texts, claims)
    review_status = "missing"
    review = spec.get("review")
    if review is None:
        fail(
            "review",
            "review",
            "missing_review",
            f"review: no independent review; give the brief to a fresh "
            f"reviewer (stamp {stamp})",
        )
    elif not isinstance(review, Mapping):
        fail("review", "review", "bad_review", "review must be an object")
        review_status = "invalid"
    else:
        if review.get("reviewer") != "independent":
            review_status = "invalid"
            fail(
                "review",
                "review.reviewer",
                "review_not_independent",
                f'review: reviewer must be "independent" (got '
                f"{review.get('reviewer')!r}); self-review does not count",
            )
        else:
            open_findings = [
                f
                for f in (review.get("findings") or [])
                if isinstance(f, Mapping)
                and not (
                    f.get("fixed") is True
                    or (
                        f.get("resolved")
                        and len(str(f.get("response") or "").strip()) > 8
                    )
                )
            ]
            check_problems = []
            checks = review.get("checks")
            if checks is not None:
                if not isinstance(checks, Mapping):
                    check_problems.append(
                        "review: checks must be an object with { conceptual, visual }"
                    )
                else:
                    for key in ("conceptual", "visual"):
                        if checks.get(key) is not None and checks.get(key) != "pass":
                            check_problems.append(
                                f"review: {key} check is {checks.get(key)!r} "
                                '(must be "pass" after fixing findings)'
                            )
            read = [review.get("stamp")] + list(review.get("stamps") or [])
            read = [s for s in read if s]
            if stamp not in read:
                review_status = "stale"
                fail(
                    "review",
                    "review.stamp",
                    "review_stale",
                    f"review: the text changed after the review (now stamp "
                    f"{stamp}); review again",
                )
            elif open_findings or check_problems:
                review_status = "open"
                for f in open_findings:
                    fail(
                        "review",
                        "review.findings",
                        "review_open_finding",
                        f"review: open finding: {f.get('finding')}",
                    )
                for problem in check_problems:
                    fail("review", "review.checks", "review_check_failed", problem)
            else:
                review_status = "current"

    # ledger / citations (only when the spec carries them)
    if "source_ledger" in spec:
        if ledger_check is None:
            fail(
                "ledger",
                "source_ledger",
                "ledger_gate_unavailable",
                "ledger: no ledger_check injected; a ledger-carrying page "
                "fails instead of passing silently",
            )
        else:
            try:
                ok, ledger_issues = _normalize_ledger_result(
                    ledger_check(spec["source_ledger"])
                )
            except Exception as exc:  # noqa: BLE001 - surfaced as a gate failure
                ok, ledger_issues = False, [f"ledger check raised: {exc}"]
            if not ok:
                if not ledger_issues:
                    # A plain False (or a ValidationResult with no issues)
                    # must still fail the gate, never pass silently.
                    fail(
                        "ledger",
                        "source_ledger",
                        "ledger_failed",
                        "ledger: ledger check failed",
                    )
                for item in ledger_issues:
                    message = (
                        item.get("message", str(item))
                        if isinstance(item, Mapping)
                        else str(item)
                    )
                    fail(
                        "ledger", "source_ledger", "ledger_failed", f"ledger: {message}"
                    )
            else:
                gates["ledger"] = "pass"
    if "refs" in spec:
        # check_citations takes segments ({text, refs}); a bare refs list
        # is not a segment. Its top-level issues are always empty — the
        # detail lives in segments[].issues (see physics_contracts).
        result = check_citations(
            [{"text": "", "refs": spec["refs"]}],
            known_ku_ids=set(known_ku_ids) if known_ku_ids is not None else None,
            known_textbook_ids=set(known_textbook_ids)
            if known_textbook_ids is not None
            else None,
        )
        if not result.get("passed"):
            seen = 0
            for seg in result.get("segments", []):
                for item in seg.get("issues", []):
                    seen += 1
                    message = (
                        item.get("message", str(item))
                        if isinstance(item, Mapping)
                        else str(item)
                    )
                    fail(
                        "citations", "refs", "citation_failed", f"citations: {message}"
                    )
            if seen == 0:
                fail(
                    "citations",
                    "refs",
                    "citation_failed",
                    "citations: refs do not resolve through citation_check",
                )
        else:
            gates["citations"] = "pass"

    passed = not any(state == "fail" for state in gates.values())
    return {
        "passed": passed,
        "issues": issues,
        "gates": gates,
        "stamp": stamp,
        "review": review_status,
        "counts": {"texts": len(texts), "claims": len(claims), "topics": len(topics)},
    }


# ── G2 · real-world reference grounding ─────────────────────────────────────

_GROUNDING_KINDS = {
    "machine",
    "vehicle",
    "hardware",
    "organ",
    "device",
    "instrument",
    "structure",
}


def verify_real_world_grounding(
    spec: object,
    *,
    known_ku_ids: Optional[Collection[str]] = None,
    known_textbook_ids: Optional[Collection[str]] = None,
) -> dict[str, Any]:
    """G2 gate: before authoring a model for a named real machine, verify the
    real thing first — never guess a symmetric textbook schematic from memory.

    Gates (all fail-closed):
    - rw1 schema: a named subject of a known kind.
    - rw2 placement/asymmetry: at least one sourced placement fact, plus an
      explicit asymmetry statement; a symmetry claim needs its own source.
    - rw3 paths: at least one flow / load / control path, each with >= 2 steps.
    - rw4 canonical numbers: 3–5 operating numbers, each named, valued,
      unit-tagged and sourced; when a model is supplied each must match a
      model fact; refs (if any) resolve through the single citation_check.
    - rw5 header note: a VERIFIED_ARCHITECTURE note naming the subject and
      at least one canonical number, at least one source, and an explicit
      attestation that nothing was guessed from memory.
    """
    issues: list[dict[str, str]] = []
    gates: dict[str, bool] = {f"rw{i}": True for i in range(1, 6)}

    def fail(gate: str, field: str, code: str, message: str) -> None:
        gates[gate] = False
        issues.append({"gate": gate, "field": field, "code": code, "message": message})

    if not isinstance(spec, Mapping):
        return {
            "passed": False,
            "issues": [
                {
                    "gate": "rw1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "spec must be an object",
                }
            ],
            "gates": {f"rw{i}": False for i in range(1, 6)},
        }
    arch = spec.get("verified_architecture")
    if not isinstance(arch, Mapping):
        arch = {}

    # rw1
    subject = spec.get("subject")
    subject_name = ""
    if not isinstance(subject, Mapping):
        fail("rw1", "subject", "bad_subject", "subject must be an object")
    else:
        subject_name = str(subject.get("name", ""))
        if subject.get("kind") not in _GROUNDING_KINDS:
            fail(
                "rw1",
                "subject.kind",
                "bad_subject_kind",
                f"subject kind must be one of {sorted(_GROUNDING_KINDS)}",
            )
        if not subject_name.strip():
            fail(
                "rw1",
                "subject.name",
                "bad_subject_name",
                "subject name must be a non-empty string",
            )

    # rw2
    placement = arch.get("placement") or []
    if not isinstance(placement, list) or not placement:
        fail(
            "rw2",
            "verified_architecture.placement",
            "placement_missing",
            "placement: at least one sourced placement fact is required",
        )
    else:
        for pos, item in enumerate(placement):
            field = f"verified_architecture.placement[{pos}]"
            if not isinstance(item, Mapping) or not str(item.get("fact", "")).strip():
                fail(
                    "rw2",
                    field,
                    "bad_placement",
                    "placement fact must be a non-empty string",
                )
            elif not str(item.get("source", "")).strip():
                fail(
                    "rw2",
                    field,
                    "placement_source_missing",
                    "placement fact needs a source",
                )
    asymmetry = arch.get("asymmetry")
    if not isinstance(asymmetry, str) or not asymmetry.strip():
        fail(
            "rw2",
            "verified_architecture.asymmetry",
            "asymmetry_missing",
            "asymmetry: state how the real thing is asymmetric (or that it "
            "was verified symmetric); never draw it symmetric by default",
        )
    elif (
        arch.get("symmetric") is True
        and not str(arch.get("symmetry_source", "")).strip()
    ):
        fail(
            "rw2",
            "verified_architecture.symmetry_source",
            "symmetry_unverified",
            "symmetry claimed without a source; a symmetric diagram needs "
            "evidence, not memory",
        )

    # rw3
    paths: list = []
    for key in ("flow_paths", "load_paths", "control_paths"):
        value = arch.get(key) or []
        if isinstance(value, list):
            paths.extend(value)
    if not paths:
        fail(
            "rw3",
            "verified_architecture",
            "paths_missing",
            "paths: at least one flow / load / control path is required",
        )
    else:
        for pos, path in enumerate(paths):
            field = f"verified_architecture.paths[{pos}]"
            if not isinstance(path, Mapping) or not str(path.get("name", "")).strip():
                fail("rw3", field, "bad_path", "path needs a name")
                continue
            steps = path.get("steps") or []
            if not isinstance(steps, list) or len(steps) < 2:
                fail("rw3", field, "path_too_short", "path needs at least two steps")
            elif any(not isinstance(s, str) or not s.strip() for s in steps):
                fail(
                    "rw3",
                    field,
                    "bad_path_step",
                    "path steps must be non-empty strings",
                )

    # rw4
    numbers = arch.get("canonical_numbers") or []
    if not isinstance(numbers, list) or not 3 <= len(numbers) <= 5:
        fail(
            "rw4",
            "verified_architecture.canonical_numbers",
            "bad_canonical_count",
            "canonical numbers: 3–5 operating numbers are required",
        )
    else:
        model_facts = (
            facts_from_model(spec["model"])
            if isinstance(spec.get("model"), Mapping)
            else []
        )
        for pos, item in enumerate(numbers):
            field = f"verified_architecture.canonical_numbers[{pos}]"
            if not isinstance(item, Mapping):
                fail(
                    "rw4",
                    field,
                    "bad_canonical_number",
                    "canonical number must be an object",
                )
                continue
            if not str(item.get("name", "")).strip():
                fail(
                    "rw4", field, "bad_canonical_name", "canonical number needs a name"
                )
            value = item.get("value")
            if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                fail(
                    "rw4",
                    field,
                    "bad_canonical_value",
                    "canonical number needs a finite value",
                )
            elif model_facts and not any(
                _close(float(value), f, 1e-6) for f in model_facts
            ):
                fail(
                    "rw4",
                    field,
                    "canonical_number_not_in_model",
                    f'canonical number "{item.get("name")}" ({value}) is not '
                    "in the model; compute it there",
                )
            if not str(item.get("unit", "")).strip():
                fail(
                    "rw4", field, "bad_canonical_unit", "canonical number needs a unit"
                )
            if not str(item.get("source", "")).strip():
                fail(
                    "rw4",
                    field,
                    "canonical_source_missing",
                    "canonical number needs a source",
                )
            if "refs" in item:
                result = check_citations(
                    [{"refs": item["refs"]}],
                    known_ku_ids=set(known_ku_ids)
                    if known_ku_ids is not None
                    else None,
                    known_textbook_ids=set(known_textbook_ids)
                    if known_textbook_ids is not None
                    else None,
                )
                if not result.get("passed"):
                    fail(
                        "rw4",
                        field,
                        "citation_failed",
                        "canonical number refs do not resolve through citation_check",
                    )

    # rw5
    note = arch.get("note")
    if not isinstance(note, str) or not note.strip():
        fail(
            "rw5",
            "verified_architecture.note",
            "architecture_note_missing",
            "VERIFIED_ARCHITECTURE note is required at the top of the model",
        )
    else:
        if subject_name and subject_name not in note:
            fail(
                "rw5",
                "verified_architecture.note",
                "architecture_note_missing_subject",
                "VERIFIED_ARCHITECTURE note must name the subject",
            )
        names = [
            str(n.get("name", ""))
            for n in numbers
            if isinstance(n, Mapping) and str(n.get("name", "")).strip()
        ]
        if names and not any(name in note for name in names):
            fail(
                "rw5",
                "verified_architecture.note",
                "architecture_note_missing_numbers",
                "VERIFIED_ARCHITECTURE note must name at least one canonical number",
            )
    sources = arch.get("sources") or []
    if (
        not isinstance(sources, list)
        or not sources
        or any(not isinstance(s, str) or len(s) < 12 for s in sources)
    ):
        fail(
            "rw5",
            "verified_architecture.sources",
            "sources_missing",
            "at least one named source (12+ chars) is required",
        )
    if "guessed_from_memory" not in spec:
        fail(
            "rw5",
            "guessed_from_memory",
            "grounding_attestation_missing",
            "attest guessed_from_memory: false — the author must state the "
            "grounding was verified, not guessed",
        )
    elif spec.get("guessed_from_memory") is True:
        fail(
            "rw5",
            "guessed_from_memory",
            "guessed_from_memory",
            "grounding was guessed from memory; verify the real thing first",
        )

    return {"passed": not issues, "issues": issues, "gates": gates}


# ── G3 · dual fresh-context verifier protocol + SHA-256 review seal ────────


def _sha256(data: object) -> str:
    if isinstance(data, bytes):
        buf = data
    elif isinstance(data, str):
        buf = data.encode("utf-8")
    else:
        buf = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(buf).hexdigest()


def build_review_brief(
    artefact_id: str,
    *,
    html: object,
    model: object = None,
    shots: Optional[Mapping[str, object]] = None,
    round_no: int = 1,
) -> dict[str, Any]:
    """Build the dispatch packet for two disjoint fresh-context verifiers.

    The builder never self-reviews: the brief binds the exact SHA-256 of the
    artefact, the model and every expected screenshot, and names the two
    verifier roles (concept/physics auditor, facts-first; visual design
    director, PNGs only). ``round_no`` is capped at MAX_REVIEW_ROUNDS."""
    shot_hashes = {name: _sha256(content) for name, content in (shots or {}).items()}
    return {
        "artefact_id": artefact_id,
        "reviewer_required": "independent",
        "html_sha256": _sha256(html),
        "model_sha256": _sha256(model) if model is not None else None,
        "shot_sha256s": shot_hashes,
        "expected_shots": list(EXPECTED_SHOTS),
        "round": min(round_no, MAX_REVIEW_ROUNDS),
        "max_rounds": MAX_REVIEW_ROUNDS,
        "verifier_briefs": {
            "concept_physics": (
                "Facts-first adversarial audit (read-only, zero prior build "
                "context): state 3–5 non-negotiable real-world facts first, "
                "then actively try to falsify the math, the narration, the "
                "tryOut challenges and the real layout against them. "
                "Stylised or fabricated topology is a blocker."
            ),
            "visual_design": (
                "Visual design director (PNGs only, zero code bias): judge "
                "silhouette, proportions and framing from the four fresh "
                "screenshots; zero floating, clipped or implausible joints; "
                "zero overlapping labels; crisp light and dark contrast."
            ),
        },
    }


def verify_review_seal(
    review: object,
    *,
    html: object,
    model: object = None,
    shots: Optional[Mapping[str, object]] = None,
) -> dict[str, Any]:
    """G3 gate: verify a review seal against the current artefact.

    Gates (all fail-closed):
    - seal1 reviewer must be "independent" (self-review does not count).
    - seal2 every hash in the review must match the current artefact,
      model and shots; a missing hash refuses verification.
    - seal3 conceptual and visual checks (when present) must be "pass".
    - seal4 no open blockers (a finding is closed when fixed, or resolved
      with a response saying why the text stands); nits never block.
    - seal5 the fix loop is capped at MAX_REVIEW_ROUNDS rounds.
    """
    issues: list[dict[str, str]] = []
    gates: dict[str, bool] = {f"seal{i}": True for i in range(1, 6)}

    def fail(gate: str, field: str, code: str, message: str) -> None:
        gates[gate] = False
        issues.append({"gate": gate, "field": field, "code": code, "message": message})

    if html is None:
        fail(
            "seal2", "html", "missing_artefact", "no artefact supplied to seal against"
        )
        return {"passed": False, "issues": issues, "gates": gates, "review": "invalid"}
    if not isinstance(review, Mapping):
        return {
            "passed": False,
            "issues": [
                {
                    "gate": "seal1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "review must be an object",
                }
            ],
            "gates": {f"seal{i}": False for i in range(1, 6)},
            "review": "invalid",
        }
    status = "current"

    # seal1
    if review.get("reviewer") != "independent":
        status = "invalid"
        fail(
            "seal1",
            "review.reviewer",
            "review_not_independent",
            f'review: reviewer must be "independent" (got '
            f"{review.get('reviewer')!r}); self-review does not count",
        )

    # seal2
    if review.get("html_sha256") is None:
        status = "invalid"
        fail(
            "seal2",
            "review.html_sha256",
            "missing_hash",
            "review carries no html_sha256; verification refuses",
        )
    elif review["html_sha256"] != _sha256(html):
        status = "stale"
        fail(
            "seal2",
            "review.html_sha256",
            "hash_mismatch",
            "review: html changed after the review; review again",
        )
    if model is not None:
        if review.get("model_sha256") is None:
            status = "invalid"
            fail(
                "seal2",
                "review.model_sha256",
                "missing_hash",
                "review carries no model_sha256; verification refuses",
            )
        elif review["model_sha256"] != _sha256(model):
            status = "stale"
            fail(
                "seal2",
                "review.model_sha256",
                "hash_mismatch",
                "review: model changed after the review; review again",
            )
    review_shots = review.get("shot_sha256s") or {}
    for name in EXPECTED_SHOTS:
        if shots is not None and name in shots:
            if review_shots.get(name) is None:
                status = "invalid"
                fail(
                    "seal2",
                    f"review.shot_sha256s.{name}",
                    "missing_hash",
                    f"review carries no sha256 for shot {name}",
                )
            elif review_shots[name] != _sha256(shots[name]):
                status = "stale"
                fail(
                    "seal2",
                    f"review.shot_sha256s.{name}",
                    "hash_mismatch",
                    f"review: shot {name} changed after the review",
                )

    # seal3
    checks = review.get("checks")
    if isinstance(checks, Mapping):
        for key in ("conceptual", "visual"):
            if checks.get(key) is not None and checks.get(key) != "pass":
                status = "open"
                fail(
                    "seal3",
                    f"review.checks.{key}",
                    "review_check_failed",
                    f"review: {key} check is {checks.get(key)!r} (must be "
                    '"pass" after fixing findings)',
                )

    # seal4
    for finding in review.get("findings") or []:
        if not isinstance(finding, Mapping):
            continue
        closed = finding.get("fixed") is True or (
            finding.get("resolved")
            and len(str(finding.get("response") or "").strip()) > 8
        )
        if finding.get("severity") == "blocker" and not closed:
            status = "open"
            fail(
                "seal4",
                "review.findings",
                "open_blocker",
                f"review: open blocker: {finding.get('finding')}",
            )

    # seal5
    round_no = review.get("round", 1)
    if isinstance(round_no, int) and round_no > MAX_REVIEW_ROUNDS:
        status = "open"
        fail(
            "seal5",
            "review.round",
            "review_rounds_exceeded",
            f"review: fix loop capped at {MAX_REVIEW_ROUNDS} rounds "
            f"(got round {round_no})",
        )

    return {"passed": not issues, "issues": issues, "gates": gates, "review": status}


# ── G4 · tryOut verified micro-challenge ────────────────────────────────────

_TRYOUT_STEPS = {"synthesis", "final_comparison"}
_EVIDENCE_PHASES = {"baseline", "immediate", "delayed", "transfer"}

_FORBIDDEN_CHECK_ROOTS = ("dom", "document", "window", "element", "html")


def _eval_tryout_check(
    check: object, sim: Mapping[str, Any], params: Mapping[str, Any], variant: str
) -> tuple[bool, Optional[str]]:
    """Evaluate a tryOut check against the sim only (single source of truth).

    A declarative check is a dict (equals / gt / gte / lt / lte / in_range /
    all / any) whose paths resolve in ``sim``; a callable is accepted
    in-process only and receives (sim, params, variant)."""
    if callable(check):
        try:
            return bool(check(sim, params, variant)), None
        except Exception as exc:  # noqa: BLE001 - surfaced as a check failure
            return False, f"check threw: {exc}"
    if not isinstance(check, Mapping):
        return False, "check must be a callable or a check dict"
    # Reuse the claim-check evaluator for the declarative kinds.
    ok, err = _eval_claim_check(check, sim, 0)
    return ok, err


def tryout_check_passes(
    spec: Mapping[str, Any],
    sim: Mapping[str, Any],
    params: Optional[Mapping[str, Any]] = None,
    variant: str = "default",
) -> tuple[bool, Optional[str]]:
    """Re-run a tryOut check against a fresh sim (slider drag / variant change)."""
    return _eval_tryout_check(spec.get("check"), sim, params or {}, variant)


def reevaluate_tryout(
    spec: Mapping[str, Any],
    sim: Mapping[str, Any],
    params: Optional[Mapping[str, Any]] = None,
    variant: str = "default",
) -> dict[str, Any]:
    """Re-evaluate a tryOut after a parameter or variant change. The check
    runs against the new sim only; the verdict is recomputed, never cached."""
    ok, err = tryout_check_passes(spec, sim, params, variant)
    return {"verified": ok, "issues": [err] if err else []}


def verify_tryout(
    spec: object,
    *,
    sim: Optional[Mapping[str, Any]] = None,
    params: Optional[Mapping[str, Any]] = None,
    variant: str = "default",
) -> dict[str, Any]:
    """G4 gate: a tryOut micro-challenge is predict-first and model-decided.

    Gates (all fail-closed):
    - t1 schema: on a synthesis / final-comparison step, with a prompt, a
      check and a success text.
    - t2 sim-only: the check tests ``sim.*`` only — an unknown sim key or a
      DOM/document/window reference fails; without a sim the check cannot
      be evaluated at all.
    - t3 auto-pause: playback must pause at a step with an unverified tryOut.
    - t4 re-evaluation: every slider drag or variant change re-runs simModel
      and re-evaluates the check.
    - t5 verified marking: "✓ Verified" + successText may only show after
      the check passes; a verified mark without a pass fails.
    """
    issues: list[dict[str, str]] = []
    gates: dict[str, bool] = {f"t{i}": True for i in range(1, 6)}

    def fail(gate: str, field: str, code: str, message: str) -> None:
        gates[gate] = False
        issues.append({"gate": gate, "field": field, "code": code, "message": message})

    if not isinstance(spec, Mapping):
        return {
            "passed": False,
            "issues": [
                {
                    "gate": "t1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "spec must be an object",
                }
            ],
            "gates": {f"t{i}": False for i in range(1, 6)},
        }

    # t1
    if spec.get("step_kind") not in _TRYOUT_STEPS:
        fail(
            "t1",
            "step_kind",
            "bad_step_kind",
            "tryOut belongs on a synthesis or final-comparison step",
        )
    if not isinstance(spec.get("prompt"), str) or not spec["prompt"].strip():
        fail("t1", "prompt", "bad_prompt", "tryOut prompt must be a non-empty string")
    if (
        not isinstance(spec.get("success_text"), str)
        or not spec["success_text"].strip()
    ):
        fail(
            "t1",
            "success_text",
            "bad_success_text",
            "tryOut success_text must be a non-empty string",
        )
    check = spec.get("check")
    if check is None:
        fail("t1", "check", "check_missing", "tryOut needs a check")

    # t2
    check_ok: Optional[bool] = None
    if sim is None:
        fail(
            "t2",
            "sim",
            "sim_missing",
            "tryOut check cannot be evaluated without the sim (single source of truth)",
        )
    elif check is not None:
        if isinstance(check, Mapping):
            bad_paths: list[str] = []

            def _walk_paths(node: object) -> None:
                if isinstance(node, Mapping):
                    path = node.get("path")
                    if isinstance(path, str):
                        root = path.split(".")[0]
                        if root in _FORBIDDEN_CHECK_ROOTS:
                            bad_paths.append(path)
                        elif not _resolve_path(sim, path)[0]:
                            bad_paths.append(path)
                    for value in node.values():
                        _walk_paths(value)
                elif isinstance(node, list):
                    for value in node:
                        _walk_paths(value)

            _walk_paths(check)
            for path in bad_paths:
                if path.split(".")[0] in _FORBIDDEN_CHECK_ROOTS:
                    fail(
                        "t2",
                        "check",
                        "check_references_dom_state",
                        f"check tests DOM state ({path!r}); only sim.* may be tested",
                    )
                else:
                    fail(
                        "t2",
                        "check",
                        "check_references_unknown_sim_key",
                        f"check path {path!r} is not in the sim",
                    )
            if not bad_paths:
                check_ok, err = _eval_tryout_check(check, sim, params or {}, variant)
                if err is not None:
                    fail("t2", "check", "check_error", f"check could not run: {err}")
        else:
            check_ok, err = _eval_tryout_check(check, sim, params or {}, variant)
            if err is not None:
                fail("t2", "check", "check_error", f"check could not run: {err}")

    # t3 / t4
    if spec.get("auto_pause") is not True:
        fail(
            "t3",
            "auto_pause",
            "auto_pause_missing",
            "playback must auto-pause at a step with an unverified tryOut",
        )
    if spec.get("reevaluate_on_change") is not True:
        fail(
            "t4",
            "reevaluate_on_change",
            "reevaluate_missing",
            "every slider drag or variant change must re-run simModel and "
            "re-evaluate the check",
        )

    # t5
    if spec.get("verified") is True and check_ok is False:
        fail(
            "t5",
            "verified",
            "verified_without_pass",
            "tryOut is marked verified but the check does not pass",
        )

    return {
        "passed": not issues,
        "issues": issues,
        "gates": gates,
        "verified": bool(check_ok),
    }


def tryout_to_evidence_sample(
    spec: Mapping[str, Any],
    sim: Mapping[str, Any],
    *,
    phase: str,
    evidence_location: str,
    params: Optional[Mapping[str, Any]] = None,
    variant: str = "default",
) -> dict[str, Any]:
    """Record a tryOut attempt as one evidence-chain sample (byoungd G1).

    A tryOut is a baseline / immediate sample under the four time points;
    it never starts a new schema. The sample shape is the one
    ``learner_evidence._check_sample`` accepts: task, independent_result,
    outcome, evidence_location."""
    if phase not in _EVIDENCE_PHASES:
        raise ValueError(f"phase must be one of {sorted(_EVIDENCE_PHASES)}")
    ok, _ = tryout_check_passes(spec, sim, params, variant)
    return {
        "phase": phase,
        "task": str(spec.get("prompt", "")),
        "independent_result": (
            f"tryOut check {'passed' if ok else 'failed'} against sim "
            f"{dict(sim)} at variant {variant}"
        ),
        "outcome": "pass" if ok else "fail",
        "evidence_location": evidence_location,
    }


# ── examples (synthetic demo data, never upstream content) ──────────────────


def example_narration_page() -> dict[str, Any]:
    """A passing narration page (synthetic derailleur-style demo).

    Every number in the text exists in the model at the shown precision;
    the arithmetic adds up; the direction claim is true; all four core
    topics are taught; the review stamp matches the current text."""
    texts = [
        {"where": "heading", "text": "Cage angle 37°"},
        {"where": "intro", "text": "The limit screw is 73 mm long."},
        {"where": "step:1", "text": "The chain has 116 links."},
        {
            "where": "step:2",
            "text": "The cage spring pulls the cage back, so the chain stays taut.",
        },
        {"where": "step:3", "text": "The shares add up: 29 + 12 − 5 − 10 = 26 mm."},
    ]
    claims = [
        {
            "text": "The cage spring pulls the cage back, so the chain stays taut.",
            "test": {"kind": "equals", "path": "spring_direction", "value": "back"},
        },
        {
            "text": "The cage angle is 37°.",
            "test": {"kind": "equals", "path": "cage_angle_deg", "value": 37},
        },
    ]
    # The heading sentence must also be a claim text on the page word for word;
    # the second claim's text is added to the page text below.
    texts.append({"where": "step:2", "text": "The cage angle is 37°."})
    stamp = stamp_of(texts, claims)
    return {
        "id": "demo-derailleur-page",
        "texts": texts,
        "models": [
            {
                "variant": "default",
                "model": {
                    "cage_angle_deg": 37,
                    "limit_screw_mm": 73,
                    "chain_links": 116,
                    "spring_direction": "back",
                    "share_a_mm": 29,
                    "share_b_mm": 12,
                    "share_c_mm": 5,
                    "share_d_mm": 10,
                    "total_mm": 26,
                },
            }
        ],
        "claims": claims,
        "coverage": {
            "source": "Shimano dealer manual, derailleur chapter",
            "topics": [
                {"topic": "cage angle", "core": True, "where": "step:1"},
                {"topic": "limit screws", "core": True, "where": "step:2"},
                {"topic": "chain tension", "core": True, "where": "step:3"},
                {"topic": "spring direction", "core": True, "where": "lab"},
            ],
        },
        "places": ["step:1", "step:2", "step:3", "lab", "whatif", "practice"],
        "details": "",
        "review": {
            "reviewer": "independent",
            "stamp": stamp,
            "findings": [],
            "checks": {"conceptual": "pass", "visual": "pass"},
        },
    }


def example_derailleur_failure_page() -> dict[str, Any]:
    """The documented derailleur failure modes, as one failing page.

    Heading says 60° where the readout says 37°; the intro says 75 mm
    where Details says 73 mm; the narration says the cage spring swings
    the cage forward (it pulls it back); limit screws were never taught
    because no topic list covered them; the shares do not add up.
    Each failure is a separate issue code, locked by tests."""
    import copy

    page = example_narration_page()
    page["texts"] = copy.deepcopy(page["texts"])
    page["claims"] = copy.deepcopy(page["claims"])
    page["coverage"] = copy.deepcopy(page["coverage"])
    for text in page["texts"]:
        if text["where"] == "heading":
            text["text"] = "Cage angle 60°"
        elif text["where"] == "intro":
            text["text"] = "The limit screw is 75 mm long."
        elif text["where"] == "step:2" and "spring" in text["text"]:
            text["text"] = (
                "The cage spring swings the cage forward, so the chain stays taut."
            )
        elif text["where"] == "step:3":
            text["text"] = "The shares add up: 29 + 12 − 5 − 10 = 27 mm."
    for claim in page["claims"]:
        if "spring" in claim["text"]:
            claim["text"] = (
                "The cage spring swings the cage forward, so the chain stays taut."
            )
    for claim in page["claims"]:
        if (
            isinstance(claim.get("test"), dict)
            and claim["test"].get("path") == "spring_direction"
        ):
            # The mutated narration asserts "forward"; the test must assert
            # what the text asserts, so it fails against the model ("back").
            claim["test"] = {
                "kind": "equals",
                "path": "spring_direction",
                "value": "forward",
            }
    page["coverage"]["topics"] = [
        {"topic": "cage angle", "core": True, "where": "step:1"},
        {"topic": "limit screws", "core": True, "where": "deferred"},
        {"topic": "chain tension", "core": True, "where": "step:3"},
        {"topic": "spring direction", "core": True, "where": "lab"},
    ]
    page["details"] = "This page covers the cage angle and chain tension."
    return page


def example_real_world_grounding() -> dict[str, Any]:
    """A passing real-world grounding record (synthetic demo device)."""
    return {
        "subject": {"kind": "machine", "name": "demo bicycle derailleur"},
        "verified_architecture": {
            "placement": [
                {
                    "fact": "The guide pulley sits below the cassette, offset rearward.",
                    "source": "Shimano dealer manual, derailleur chapter",
                },
                {
                    "fact": "The cage is asymmetric: the guide pulley arm is longer than the tension arm.",
                    "source": "Shimano dealer manual, derailleur chapter",
                },
            ],
            "asymmetry": "The cage is asymmetric; the guide pulley arm is longer.",
            "flow_paths": [
                {
                    "name": "chain path",
                    "steps": [
                        "chain leaves the cassette",
                        "chain wraps the guide pulley",
                        "chain wraps the tension pulley",
                        "chain returns to the chainring",
                    ],
                },
            ],
            "load_paths": [
                {
                    "name": "spring load",
                    "steps": [
                        "cage spring pulls the cage back",
                        "tension pulley takes up slack",
                    ],
                },
            ],
            "canonical_numbers": [
                {
                    "name": "cage angle",
                    "value": 37,
                    "unit": "deg",
                    "source": "Shimano dealer manual, derailleur chapter",
                },
                {
                    "name": "limit screw length",
                    "value": 73,
                    "unit": "mm",
                    "source": "Shimano dealer manual, derailleur chapter",
                },
                {
                    "name": "chain links",
                    "value": 116,
                    "unit": "links",
                    "source": "Shimano dealer manual, derailleur chapter",
                },
            ],
            "sources": ["Shimano dealer manual, derailleur chapter"],
            "note": "VERIFIED_ARCHITECTURE: demo bicycle derailleur — guide pulley "
            "below the cassette, asymmetric cage; cage angle 37 deg, "
            "limit screw 73 mm, chain 116 links.",
        },
        "model": {"cage_angle_deg": 37, "limit_screw_mm": 73, "chain_links": 116},
        "guessed_from_memory": False,
    }


def example_review_brief_and_seal() -> tuple[
    dict[str, Any], dict[str, Any], str, dict, dict
]:
    """A matching (brief, review, html, model, shots) tuple for G3 tests."""
    html = "<html><body>demo studio page</body></html>"
    model = {"cage_angle_deg": 37}
    shots = {name: f"png-bytes-{name}".encode() for name in EXPECTED_SHOTS}
    brief = build_review_brief("demo-page", html=html, model=model, shots=shots)
    review = {
        "reviewer": "independent",
        "html_sha256": brief["html_sha256"],
        "model_sha256": brief["model_sha256"],
        "shot_sha256s": dict(brief["shot_sha256s"]),
        "findings": [],
        "checks": {"conceptual": "pass", "visual": "pass"},
        "round": 1,
    }
    return brief, review, html, model, shots


def example_tryout() -> tuple[dict[str, Any], dict[str, Any]]:
    """A passing tryOut (turbofan-style demo numbers) and its sim."""
    spec = {
        "id": "demo-tryout-fighter",
        "step_kind": "final_comparison",
        "prompt": "Switch to Fighter (1:1) and push Throttle past 90% — watch the core jet take over thrust.",
        "check": {
            "kind": "all",
            "checks": [
                {"kind": "lte", "path": "bypass_ratio", "value": 2},
                {"kind": "gte", "path": "throttle_pct", "value": 90},
            ],
        },
        "success_text": "Verified! At 1:1 bypass and 90% throttle, the core jet delivers the thrust.",
        "auto_pause": True,
        "reevaluate_on_change": True,
        "verified": True,
        "params": {"bypass_ratio": 1, "throttle_pct": 95},
        "variant": "fighter",
    }
    sim = {"bypass_ratio": 1, "throttle_pct": 95, "core_push_pct": 65}
    return spec, sim
