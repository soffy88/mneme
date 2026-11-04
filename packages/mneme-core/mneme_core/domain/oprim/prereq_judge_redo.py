"""mneme-core prereq_judge_redo — 题库判题的干净室重做。

规则描述（本实现唯一的依据；与移植实现逐行无关）：

   verdict 三态：correct / wrong / manual。只在“可靠”时给 correct / wrong，
  其余一律 manual（交学生对照参考答案自评）。

  题型（q["type"]）：
  - choice：比字母（A/B/C…，也接受选项文字）；字母不在选项内 → manual。
  - numeric：数值等价——整数/小数/分数/带分数/百分数/角度/单位/坐标元组/
    多答案；等价即约分后有理数相等且单位相容；单位未知时 unsure。
  - short：规范化精确匹配＋accept 列表；再不行走数值等价；仍不行 → manual
    （文字/代数式写法太多，永不猜 wrong）。
  - self：永远 manual。
  - 无 type（legacy，来自 diagnostic_question）：按参考答案文本判。

  规范化（normalize_text，顺序固定）：上标折叠 → 度符号折叠 → NFKC 全半角 →
  破折号折叠 → 中文标点折叠 → 引号折叠 → 乘除号折叠 → 不等号折叠 →
  括号折叠 → “N度”折叠 → 带分数折叠（"1 1/2"）→ 去空白＋小写 → 去“答：”
  前缀＋“或者”→“或” → 去尾端 ./! → 千分位去逗号。

  数值模型：有理数（约分后分子/分母）＋单位（名／是否已知）。单位别名表
  （米→m、厘米→cm、千克→kg……）为事实映射；未见过的 1–4 字中文单位记为
  “未知单位”，与已知单位比对时出 unsure，不出 wrong。

  多答案：先按顶层逗号/分号切分（括号内不切；“和/或/与/及”先折成逗号），
  每段可带变量名（"x=2"）。参考答案变量名互不相同且齐全时：作答全带变量名
  → 按变量名多重集比对；作答全不带 → 按顺序比对；混带 → unsure。其余情况
  按多重集比对（忽略变量名）。有序多答案（unordered 未置且段数 >1）走顺序
  比对路径：段数不等时全数值 → wrong，否则 manual。

  单源收敛（审计 R2）：本模块只判“题库自带参考答案”的 verdict；通用客观题
  字符串比对归 ``grade.answer_match``，符号等价归服务层 sympy 内核
  （``services/math_grade.py``），三者 verdict 域互不重叠、互不 import。
  数学求解类结论仍以 sympy 内核为准。

Pure functions, no IO。行为等价于移植版 ``prereq_judge``（差异测试见
``tests/test_prereq_redo_judge.py``），切换前两者并存、互不 import。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import Any

__all__ = ["Verdict", "normalize_text", "judge_answer", "judge_question"]

Verdict = dict[str, str]  # {"verdict": correct|wrong|manual, "reason": ...}

_CJK = "一-龥"


class _Relation(Enum):
    EQ = "eq"
    NE = "ne"
    UNSURE = "unsure"


# ------------------------------------------------------------------ 规范化


def _fold_superscripts(s: str) -> str:
    return s.replace("²", "^2").replace("³", "^3")


def _fold_degree_marks(s: str) -> str:
    return re.sub("[º˚∘゜]", "°", s)


def _fold_dashes(s: str) -> str:
    return re.sub("[−‐-―﹣]", "-", s)


def _fold_cjk_punct(s: str) -> str:
    return s.replace("、", ",").replace("。", ".")


def _fold_quotes(s: str) -> str:
    return re.sub("[“”‘’]", '"', s)


def _fold_operators(s: str) -> str:
    return re.sub("[×·⋅∙]", "*", s).replace("÷", "/")


def _fold_inequalities(s: str) -> str:
    s = re.sub("[≦⩽]", "≤", s)
    s = re.sub("[≧⩾]", "≥", s)
    return s.replace("<=", "≤").replace(">=", "≥")


def _fold_brackets(s: str) -> str:
    return re.sub(r"[\[\]{}]", lambda m: "(" if m.group(0) in "[{" else ")", s)


def _fold_degree_suffix(s: str) -> str:
    return re.sub(r"([0-9])\s*度", r"\1°", s)


def _fold_mixed_number(s: str) -> str:
    return re.sub(r"([0-9])\s+([0-9]+\s*/\s*[0-9]+)", r"\1又\2", s)


def _strip_spaces_lower(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _strip_answer_prefix(s: str) -> str:
    return re.sub(r"^(答案|答)[:=]", "", s).replace("或者", "或")


def _strip_trailing_punct(s: str) -> str:
    return re.sub(r"[.!]+\Z", "", s)


def _strip_thousands(s: str) -> str:
    if re.fullmatch(r"[+-]?[0-9]{1,3}(,[0-9]{3})+(\.[0-9]+)?", s):
        return s.replace(",", "")
    return s


_NORMALIZE_STEPS = (
    _fold_superscripts,
    _fold_degree_marks,
    lambda s: unicodedata.normalize("NFKC", s),
    _fold_dashes,
    _fold_cjk_punct,
    _fold_quotes,
    _fold_operators,
    _fold_inequalities,
    _fold_brackets,
    _fold_degree_suffix,
    _fold_mixed_number,
    _strip_spaces_lower,
    _strip_answer_prefix,
    _strip_trailing_punct,
    _strip_thousands,
)


def normalize_text(value: Any) -> str:
    """规范化：全角转半角、去空格、中文标点、度、千分位、去“答：”前缀。"""
    s = "" if value is None else str(value)
    for step in _NORMALIZE_STEPS:
        s = step(s)
    return s


# ------------------------------------------------------------------ 数值模型


def _gcd(a: int, b: int) -> int:
    a, b = abs(a), abs(b)
    while b:
        a, b = b, a % b
    return a


def _ratio(n: int, d: int) -> tuple[int, int] | None:
    if d == 0:
        return None
    if d < 0:
        n, d = -n, -d
    g = _gcd(n, d) or 1
    return (n // g, d // g)


def _decimal_to_ratio(s: str) -> tuple[int, int] | None:
    if "." not in s:
        return _ratio(int(s), 1)
    whole, frac = s.split(".", 1)
    return _ratio(int((whole or "0") + frac), 10 ** len(frac))


@dataclass(frozen=True)
class _Unit:
    name: str
    known: bool


@dataclass(frozen=True)
class _NumericValue:
    key: str  # "分子/分母"（约分后）
    unit: _Unit


_UNIT_ALIASES = {
    "米": "m", "m": "m", "厘米": "cm", "cm": "cm", "毫米": "mm", "mm": "mm",
    "千米": "km", "公里": "km", "km": "km", "千克": "kg", "公斤": "kg",
    "kg": "kg", "克": "g", "g": "g", "秒": "s", "s": "s", "分钟": "min",
    "min": "min", "小时": "h", "h": "h", "平方米": "m^2", "m^2": "m^2",
    "平方厘米": "cm^2", "cm^2": "cm^2", "立方米": "m^3", "m^3": "m^3",
    "立方厘米": "cm^3", "cm^3": "cm^3", "元": "元", "度": "°", "°": "°",
}

_EMPTY_UNIT = _Unit(name="", known=True)


def _canon_unit(u: str) -> _Unit | None:
    if not u:
        return _EMPTY_UNIT
    if u in _UNIT_ALIASES:
        return _Unit(name=_UNIT_ALIASES[u], known=True)
    if re.fullmatch(f"[{_CJK}]{{1,4}}", u):
        return _Unit(name=u, known=False)
    return None  # 不像单位，说明这不是“数+单位”


_NUM_RE = re.compile(
    r"([+-]?)(?:([0-9]+)又)?([0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
    r"(?:/([0-9]+(?:\.[0-9]+)?|\.[0-9]+))?(%|°)?(.*)",
    re.DOTALL,
)


def _is_wrapped(t: str) -> bool:
    if not t or t[0] != "(" or t[-1] != ")":
        return False
    depth = 0
    for i, c in enumerate(t):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0 and i < len(t) - 1:
                return False
    return depth == 0


def _parse_numeric(s: str) -> _NumericValue | None:
    """整数、小数、分数、带分数、百分数、带符号/括号；末尾可带单位。"""
    t = s
    neg = False
    for _ in range(4):
        if _is_wrapped(t):
            t = t[1:-1]
            continue
        if t and t[0] in "+-" and _is_wrapped(t[1:]):
            if t[0] == "-":
                neg = not neg
            t = t[2:-1]
            continue
        break
    m = _NUM_RE.fullmatch(t)
    if not m:
        return None
    sign, whole, num_s, den_s, mark, rest = m.groups()
    rest = rest or ""
    if whole and not den_s:
        return None
    if whole:
        n0, d0 = _decimal_to_ratio(num_s), _decimal_to_ratio(den_s)
        if not n0 or not d0 or d0[0] == 0:
            return None
        frac = _ratio(n0[0] * d0[1], n0[1] * d0[0])
        w = _ratio(int(whole), 1)
        if frac is None or w is None:
            return None
        val = _ratio(w[0] * frac[1] + frac[0], frac[1])
    elif den_s:
        n0, d0 = _decimal_to_ratio(num_s), _decimal_to_ratio(den_s)
        if not n0 or not d0 or d0[0] == 0:
            return None
        val = _ratio(n0[0] * d0[1], n0[1] * d0[0])
    else:
        val = _decimal_to_ratio(num_s)
    if not val:
        return None
    if sign == "-":
        neg = not neg
    n, d = (-val[0], val[1]) if neg else val
    if mark == "%":
        scaled = _ratio(n, d * 100)
        if scaled is None or rest:
            return None
        n, d = scaled
        unit = _EMPTY_UNIT
    elif mark == "°":
        if not re.fullmatch(f"[{_CJK}]{{0,2}}", rest):
            return None
        unit = _Unit(name="°", known=True)
    elif rest:
        unit = _canon_unit(rest)
        if unit is None:
            return None
    else:
        unit = _EMPTY_UNIT
    return _NumericValue(key=f"{n}/{d}", unit=unit)


# ------------------------------------------------------------------ 答案结构


@dataclass(frozen=True)
class _Part:
    variable: str
    kind: str  # num | tuple | text
    key: str
    unit: _Unit


@dataclass(frozen=True)
class _ParsedAnswer:
    norm: str
    parts: tuple[_Part, ...]


def _split_top(s: str, seps: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    cur = ""
    for c in s:
        if c == "(":
            depth += 1
        elif c == ")":
            depth = max(0, depth - 1)
        if depth == 0 and c in seps:
            parts.append(cur)
            cur = ""
        else:
            cur += c
    parts.append(cur)
    return [p for p in parts if p != ""]


def _analyze_part(p: str) -> _Part:
    variable = ""
    body = p
    m = re.fullmatch(r"([a-z](?:\([a-z]\))?)=(.+)", p, re.DOTALL)
    if m:
        variable, body = m.group(1), m.group(2)
    num = _parse_numeric(body)
    if num:
        return _Part(variable=variable, kind="num", key=num.key, unit=num.unit)
    tm = re.fullmatch(r"\((.+)\)", body, re.DOTALL)
    if tm:
        items = _split_top(tm.group(1), ",")
        nums = [_parse_numeric(x) for x in items]
        if len(items) > 1 and all(nums):
            key = "t:" + ",".join(x.key for x in nums if x)
            return _Part(variable=variable, kind="tuple", key=key, unit=_EMPTY_UNIT)
    return _Part(variable=variable, kind="text", key=body, unit=_EMPTY_UNIT)


def _parse_answer(value: Any) -> _ParsedAnswer:
    norm = normalize_text(value)
    segments = _split_top(re.sub("[和或与及]", ",", norm), ",;")
    return _ParsedAnswer(norm=norm, parts=tuple(_analyze_part(p) for p in segments))


def _part_relation(a: _Part, b: _Part) -> _Relation:
    if a.kind != b.kind or a.key != b.key:
        return _Relation.NE
    ua, ub = a.unit, b.unit
    if not ua.name or not ub.name or ua.name == ub.name:
        return _Relation.EQ
    return _Relation.NE if ua.known and ub.known else _Relation.UNSURE


def _match_multiset(
    user: list[_Part], ref: list[_Part], respect_variables: bool
) -> _Relation | None:
    if len(user) != len(ref):
        return None
    left = list(ref)
    fuzzy = False
    for a in user:
        hit = -1
        for j, b in enumerate(left):
            if respect_variables and a.variable != b.variable:
                continue
            c = _part_relation(a, b)
            if c == _Relation.NE:
                continue
            if c == _Relation.UNSURE:
                fuzzy = True
            hit = j
            break
        if hit < 0:
            return None
        left.pop(hit)
    return _Relation.UNSURE if fuzzy else _Relation.EQ


def _all_numeric(parts: tuple[_Part, ...] | list[_Part]) -> bool:
    return all(p.kind in ("num", "tuple") for p in parts)


def _compare_parsed(u: _ParsedAnswer, r: _ParsedAnswer) -> str:
    res: _Relation | None = None
    up, rp = u.parts, r.parts
    if len(up) == len(rp):
        ref_vars = [p.variable for p in rp]
        distinct = len(rp) > 1 and all(ref_vars) and len(set(ref_vars)) == len(ref_vars)
        if distinct:
            if all(p.variable for p in up):
                res = _match_multiset(list(up), list(rp), True)
            elif all(not p.variable for p in up):
                # 未写变量名时按参考答案的出现顺序对应（x 在前 y 在后）
                res = _Relation.EQ
                for a, b in zip(up, rp):
                    c = _part_relation(a, b)
                    if c == _Relation.NE:
                        res = None
                        break
                    if c == _Relation.UNSURE:
                        res = _Relation.UNSURE
            else:
                return "unsure"
        else:
            res = _match_multiset(list(up), list(rp), False)
    if res == _Relation.EQ:
        return "equal"
    if res == _Relation.UNSURE:
        return "unsure"
    return "different" if _all_numeric(up) and _all_numeric(rp) else "unsure"


# ------------------------------------------------------------------ 判题


def judge_answer(user: Any, reference: Any) -> Verdict:
    """只按参考答案文本判（legacy 接口）。"""
    u = _parse_answer(user)
    r = _parse_answer(reference)
    if not u.norm:
        return {"verdict": "manual", "reason": "empty"}
    if u.norm == r.norm:
        return {"verdict": "correct", "reason": "identical"}
    if not r.parts:
        return {"verdict": "manual", "reason": "no-reference"}
    rel = _compare_parsed(u, r)
    if rel == "equal":
        return {"verdict": "correct", "reason": "equivalent"}
    if rel == "different":
        return {"verdict": "wrong", "reason": "numeric-mismatch"}
    return {"verdict": "manual", "reason": "unsure"}


def _manual_empty() -> Verdict:
    return {"verdict": "manual", "reason": "empty"}


def _judge_choice(user: Any, q: dict[str, Any]) -> Verdict:
    raw = ("" if user is None else str(user)).strip()
    if not raw:
        return _manual_empty()
    choices = q.get("choices") or []
    keys = [c.get("key") for c in choices]
    letter: str | None = None
    m = re.fullmatch(r"[(（]?([A-Za-z])[)）.．、:：]?", raw)
    if m:
        letter = m.group(1).upper()
    else:
        n = normalize_text(raw)
        hit = next((c for c in choices if normalize_text(c.get("text")) == n), None)
        if hit:
            letter = hit.get("key")
    if not letter or letter not in keys:
        return {"verdict": "manual", "reason": "unrecognized"}
    return {"verdict": "correct" if letter == q.get("answer") else "wrong", "reason": "choice"}


def _judge_numeric(user: Any, q: dict[str, Any]) -> Verdict:
    u = _parse_answer(user)
    if not u.norm:
        return _manual_empty()
    refs = [q.get("answer")] + list(q.get("accept") or [])
    for ref in refs:
        if _parse_answer(ref).norm == u.norm:
            return {"verdict": "correct", "reason": "identical"}
    main = _parse_answer(q.get("answer"))
    if not q.get("unordered") and len(main.parts) > 1:
        # 多个答案且顺序有关：逐项按顺序比较（变量名忽略）
        if len(u.parts) != len(main.parts):
            if _all_numeric(u.parts):
                return {"verdict": "wrong", "reason": "count-mismatch"}
            return {"verdict": "manual", "reason": "unsure"}
        res = _Relation.EQ
        for a, b in zip(u.parts, main.parts):
            c = _part_relation(a, b)
            if c == _Relation.NE:
                res = _Relation.NE
                break
            if c == _Relation.UNSURE:
                res = _Relation.UNSURE
        if res == _Relation.EQ:
            return {"verdict": "correct", "reason": "equivalent"}
        if res == _Relation.NE and _all_numeric(u.parts) and _all_numeric(main.parts):
            return {"verdict": "wrong", "reason": "numeric-mismatch"}
        return {"verdict": "manual", "reason": "unsure"}
    r = judge_answer(user, q.get("answer"))
    if r["verdict"] == "correct":
        return r
    for ref in refs[1:]:
        if judge_answer(user, ref)["verdict"] == "correct":
            return {"verdict": "correct", "reason": "accept"}
    return r


def _judge_short(user: Any, q: dict[str, Any]) -> Verdict:
    u = normalize_text(user)
    if not u:
        return _manual_empty()
    refs = [q.get("answer")] + list(q.get("accept") or [])
    for i, ref in enumerate(refs):
        if normalize_text(ref) == u:
            return {"verdict": "correct", "reason": "accept" if i else "identical"}
    for ref in refs:
        if judge_answer(user, ref)["verdict"] == "correct":
            return {"verdict": "correct", "reason": "equivalent"}
    return {"verdict": "manual", "reason": "unsure"}  # 文字/代数式写法太多，交自评


def judge_question(q: dict[str, Any], user: Any) -> Verdict:
    """按题型判题，返回 {"verdict": "correct"|"wrong"|"manual", "reason": str}。"""
    qtype = q.get("type")
    if qtype == "choice":
        return _judge_choice(user, q)
    if qtype == "numeric":
        return _judge_numeric(user, q)
    if qtype == "short":
        return _judge_short(user, q)
    if qtype == "self":
        return {"verdict": "manual", "reason": "self"}
    return judge_answer(user, q.get("answer"))  # legacy：来自 diagnostic_question
