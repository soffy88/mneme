"""REDO R2：prereq_judge_redo 与移植版的行为差异测试＋单源收敛守卫。

差异测试：同一（题，作答）上逐项比对新旧 verdict（移植版仅作参照 oracle，
Step 5 退役时差异部分随之删除）。
守卫：REDO 判题不 import 通用判题/符号判题（verdict 域互不重叠），且在
边界用例上行为分工明确（短答模糊比对归 grade、符号等价归 sympy，
本题库判题遇符号变形一律 manual）。
"""

from __future__ import annotations

from pathlib import Path

from mneme_core.domain.oprim import prereq_judge as OLD
from mneme_core.domain.oprim.grade import answer_match
from mneme_core.domain.oprim.prereq_judge_redo import (
    judge_answer,
    judge_question,
    normalize_text,
)

CHOICE_Q = {
    "type": "choice",
    "answer": "B",
    "choices": [
        {"key": "A", "text": "苹果"},
        {"key": "B", "text": "香蕉"},
        {"key": "C", "text": "橙子"},
    ],
}

NUMERIC_CASES = [
    # (question, [answers...]) —— 覆盖等价变形与各类分支
    ({"type": "numeric", "answer": "1/2"},
     ["1/2", "0.5", "2/4", "50%", "0.50", "1/3", "2", "", "  1/2  ", "1／2"]),
    ({"type": "numeric", "answer": "3/2"},
     ["3/2", "1.5", "1又1/2", "1 1/2", "150%", "3 / 2", "-3/2", "(3/2)"]),
    ({"type": "numeric", "answer": "-2"},
     ["-2", "－2", "(-2)", "+(-2)", "-(2)", "2", "--2"]),
    ({"type": "numeric", "answer": "30°"},
     ["30°", "30度", "30 度", "30", "30°角", "31°"]),
    ({"type": "numeric", "answer": "5米"},
     ["5米", "5m", "5 米", "500厘米", "5", "5千米", "5秒"]),
    ({"type": "numeric", "answer": "1,000"},
     ["1000", "1,000", "1,00", "10,00"]),
    ({"type": "numeric", "answer": "x=2"},
     ["x=2", "x = 2", "2", "x=3", "y=2"]),
    ({"type": "numeric", "answer": "x=2,y=3"},
     ["x=2,y=3", "y=3,x=2", "x=2, y=3", "2,3", "x=3,y=2", "x=2", "x=2,y=3,z=4"]),
    ({"type": "numeric", "answer": "x=2,y=3", "unordered": True},
     ["y=3,x=2", "x=2,y=3", "2,3"]),
    ({"type": "numeric", "answer": "(1,2)"},
     ["(1,2)", "(1, 2)", "（1,2）", "(2,1)", "(1,2,3)"]),
    ({"type": "numeric", "answer": "2,3"},
     ["2,3", "3,2", "2, 3", "2和3", "2或3", "2；3", "2", "2,4"]),
    ({"type": "numeric", "answer": "2,3", "unordered": True},
     ["3,2", "2,3", "2,4"]),
    ({"type": "numeric", "answer": "1/3", "accept": ["0.33"]},
     ["1/3", "0.33", "0.333", "33%"]),
    ({"type": "numeric", "answer": "2"},
     ["2^2", "2²", "4", "2³", "8"]),
    ({"type": "numeric", "answer": "1≤x≤2"},
     ["1≤x≤2", "1<=x<=2", "1≦x≦2", "x≥1"]),
    ({"type": "numeric", "answer": "答：5"},
     ["5", "答：5", "答案：5", "答案=5"]),
    ({"type": "numeric", "answer": "5"},
     ["5.", "5!", "5。", "5、", "5,"]),
    ({"type": "numeric", "answer": "1/2"},
     ["1/0", "0/0", "1/", "/2", "abc", "1/2米", "1/2未知单位"]),
]

SHORT_CASES = [
    ({"type": "short", "answer": "直角三角形"},
     ["直角三角形", "直角 三角形", "直角三角形。", "锐角三角形", ""]),
    ({"type": "short", "answer": "勾股定理", "accept": ["毕达哥拉斯定理"]},
     ["勾股定理", "毕达哥拉斯定理", "勾股定理或毕达哥拉斯定理"]),
    ({"type": "short", "answer": "1/2"},
     ["1/2", "0.5", "2/4", "一分之二"]),
]

LEGACY_CASES = [
    ({"answer": "4"}, ["4", "4.0", "5", "", "四"]),
    ({"answer": "1/2"}, ["0.5", "1/2", "50%"]),
    ({"answer": None}, ["4", ""]),
    ({"answer": ""}, ["4", ""]),
    ({"type": "self", "answer": "anything"}, ["anything", ""]),
    ({"type": "weird", "answer": "7"}, ["7", "8"]),
]


def _assert_same(q, user):
    old = OLD.judge_question(q, user)
    new = judge_question(q, user)
    assert old == new, (q, user, old, new)


def test_choice_differential():
    for user in ["B", "b", "(B)", "B.", "B、", "香蕉", " 香蕉 ", "A", "D", "E",
                 "", "  ", "苹果", "橙子", "BB", "b)"]:
        _assert_same(CHOICE_Q, user)
    no_choices = {"type": "choice", "answer": "A", "choices": []}
    for user in ["A", "B"]:
        _assert_same(no_choices, user)


def test_numeric_differential():
    for q, users in NUMERIC_CASES:
        for user in users:
            _assert_same(q, user)


def test_short_and_legacy_differential():
    for q, users in SHORT_CASES + LEGACY_CASES:
        for user in users:
            _assert_same(q, user)


def test_judge_answer_differential():
    pairs = [
        ("1/2", "0.5"), ("1/2", "2/4"), ("x=1", "x=1"), ("x=1", "x=2"),
        ("", "1"), ("1", ""), ("1", None), (None, "1"), ("a", "a"), ("a", "b"),
        ("(1,2)", "(2,1)"), ("5米", "5m"), ("5米", "5千米"),
        ("1/2", "1/2"), ("3", "3.0"), ("1又1/2", "3/2"),
    ]
    for user, ref in pairs:
        assert OLD.judge_answer(user, ref) == judge_answer(user, ref), (user, ref)


def test_normalize_text_matches_old():
    samples = [
        "  ２ ＋ ３ ", "1 1/2", "1　1/2", "30 度", "30°", "1,000", "12,345.6",
        "答：42", "答案=42", "1<=x", "x>=1", "a×b÷c", "a·b", "[1,2]", "{1,2}",
        "“你好”", "‘单引’", "a。b、c", "3²+4³", "−5", "1º", "或者", "A 或者 B",
        "5.", "5!", "5...", "", None, 42, "x=2或x=3",
    ]
    for s in samples:
        assert OLD.normalize_text(s) == normalize_text(s), s


def test_numeric_equivalence_properties():
    # 自反：同一数值不同写法判 correct；数值不同判 wrong（全数值时）
    assert judge_question({"type": "numeric", "answer": "2/3"}, "0.6666667")[
        "verdict"] == "wrong"  # 全数值且不等 -> wrong（近似小数也不例外）
    assert judge_question({"type": "numeric", "answer": "1/2"}, "3/4") == {
        "verdict": "wrong", "reason": "numeric-mismatch"}
    assert judge_question({"type": "numeric", "answer": "1/2"}, "0.5")["verdict"] == "correct"
    # 单位未知时不判 wrong（已知单位 vs 未知单位 -> unsure -> manual）
    assert judge_question({"type": "numeric", "answer": "5米"}, "5帕")["verdict"] == "manual"
    # 单位都已知且不同 -> wrong
    assert judge_question({"type": "numeric", "answer": "5米"}, "5千克")["verdict"] == "wrong"


def test_single_source_guard_no_cross_imports():
    src = Path(__file__).resolve().parents[1] / (
        "packages/mneme-core/mneme_core/domain/oprim/prereq_judge_redo.py")
    text = src.read_text()
    import_lines = [ln for ln in text.splitlines()
                    if ln.startswith("import ") or ln.startswith("from ")]
    assert not any("grade" in ln for ln in import_lines), import_lines
    assert not any("math_grade" in ln or "sympy" in ln for ln in import_lines)
    assert "SequenceMatcher" not in text


def test_verdict_domain_boundaries():
    # 短答模糊比对归 grade：grade 判对的近似错别字，本判题一律 manual
    assert answer_match("helo", expected="hello", qtype="short").is_correct is True
    assert judge_question({"type": "short", "answer": "hello"}, "helo") == {
        "verdict": "manual", "reason": "unsure"}
    # 符号等价归 sympy：代数变形本判题不认（manual），不猜 wrong
    assert judge_question({"type": "short", "answer": "x+1"}, "1+x") == {
        "verdict": "manual", "reason": "unsure"}
    assert judge_question({"type": "numeric", "answer": "x+1"}, "1+x")["verdict"] == "manual"
    # 数值等价归本题库判题：grade 的 fill 精确比对不认 1/2==0.5
    assert answer_match("1/2", expected="0.5", qtype="fill").is_correct is False
    assert judge_question({"type": "numeric", "answer": "1/2"}, "0.5")["verdict"] == "correct"
    # choice 字母比对在本模块；grade 的 choice 是字符串比对
    assert judge_question(CHOICE_Q, "香蕉")["verdict"] == "correct"
