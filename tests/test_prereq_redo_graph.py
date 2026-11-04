"""REDO R1：prereq_graph_redo 与移植版的行为差异测试＋性质测试。

差异测试：同一输入上逐项比对新旧两实现（移植版仅作参照 oracle，Step 5 退役
时本文件的差异部分随之删除，性质部分保留）。
性质测试：只针对 REDO 实现（随机 DAG：祖先闭包、拓扑序合法性、确定性）。
"""

from __future__ import annotations

import random

import pytest

from mneme_core.domain.oprim import prereq_graph as OLD
from mneme_core.domain.oprim import prereq_graph_redo as NEW


def mk(i: str, **extra):
    t = {"id": i, "name": i, "external": False,
         "diagnostic_question": {"question": i + "?", "answer": "1"}}
    t.update(extra)
    return t


#   X(外部) <- F <- E <- C <-hard- T ; F <- D <-hard- T ; F <- B <-soft- T ; Z 无关
SMALL_T = [mk("X", external=True, diagnostic_question=None)] + [mk(x) for x in "FECDBTZ"]
SMALL_D = [
    {"topicId": "E", "prerequisiteId": "F", "strength": "hard"},
    {"topicId": "C", "prerequisiteId": "E", "strength": "hard"},
    {"topicId": "T", "prerequisiteId": "C", "strength": "hard"},
    {"topicId": "D", "prerequisiteId": "F", "strength": "hard"},
    {"topicId": "T", "prerequisiteId": "D", "strength": "hard"},
    {"topicId": "B", "prerequisiteId": "F", "strength": "soft"},
    {"topicId": "T", "prerequisiteId": "B", "strength": "soft"},
    {"topicId": "T", "prerequisiteId": "C", "strength": "hard"},  # 重复边
    {"topicId": "T", "prerequisiteId": "NOPE", "strength": "hard"},  # 未知端点
    {"topicId": "T", "prerequisiteId": "E", "strength": "weird"},  # 非 soft 一律 hard
]
SMALL_Q = [
    {"id": "T_q2", "topicId": "T", "difficulty": "advanced", "type": "numeric",
     "prompt": "t2", "answer": "2"},
    {"id": "T_q1", "topicId": "T", "difficulty": "basic", "type": "numeric",
     "prompt": "t1", "answer": "1"},
    {"id": "T_q10", "topicId": "T", "difficulty": "standard", "type": "numeric",
     "prompt": "t10", "answer": "10"},
    {"id": "X_q1", "topicId": "X", "difficulty": "basic", "type": "numeric",
     "prompt": "x", "answer": "0"},  # 外部点的题不收
]


def build_both(topics, deps, questions=None):
    return (
        OLD.build_graph(topics, deps, questions),
        NEW.build_graph(topics, deps, questions),
    )


def _adj(graph):
    return {
        tid: [(e["id"], e["strength"]) for e in edges]
        for tid, edges in graph.prereqs.items()
    }


def test_build_graph_matches_old():
    old, new = build_both(SMALL_T, SMALL_D, SMALL_Q)
    assert _adj(old) == _adj(new)
    assert {t: [(e["id"], e["strength"]) for e in es]
            for t, es in old.dependents.items()} == {
        t: [(e["id"], e["strength"]) for e in es]
        for t, es in new.dependents.items()
    }
    assert [q["id"] for q in old.bank["T"]] == [q["id"] for q in new.bank["T"]] == [
        "T_q1", "T_q2", "T_q10"]
    assert old.bank["X"] == new.bank["X"] == []
    assert old.has_bank == new.has_bank is True
    # 无题点的 legacy 合成题
    assert [q["id"] for q in old.bank["F"]] == [q["id"] for q in new.bank["F"]] == ["F_q1"]
    assert old.bank["F"][0]["type"] == new.bank["F"][0]["type"] == "legacy"
    # Z 无 file 题但有 diagnostic_question -> 合成 legacy 题（mk 默认带题面）
    assert [q["id"] for q in old.bank["Z"]] == [q["id"] for q in new.bank["Z"]] == ["Z_q1"]
    assert old.bank["Z"][0]["type"] == new.bank["Z"][0]["type"] == "legacy"


def test_ancestors_and_subgraph_match_old():
    old, new = build_both(SMALL_T, SMALL_D, SMALL_Q)
    for tid in "FECDBTZ":
        assert OLD.ancestor_set(old, tid) == NEW.ancestor_set(new, tid)
    assert OLD.ancestors(old, ["T", "B"]) == NEW.ancestors(new, ["T", "B"])
    assert OLD.ancestors(old, "T") == NEW.ancestors(new, "T")
    assert OLD.subgraph(old, ["T"]) == NEW.subgraph(new, ["T"])
    assert OLD.subgraph(old, ["T", "B", "T"]) == NEW.subgraph(new, ["T", "B", "T"])
    assert OLD.topo_sort(old, ["T", "C", "E", "F", "D", "B"]) == NEW.topo_sort(
        new, ["T", "C", "E", "F", "D", "B"])


def test_cycle_raises_both():
    cyc_t = [mk(x) for x in "ABC"]
    cyc_d = [
        {"topicId": "A", "prerequisiteId": "B", "strength": "hard"},
        {"topicId": "B", "prerequisiteId": "C", "strength": "hard"},
        {"topicId": "C", "prerequisiteId": "A", "strength": "hard"},
    ]
    old, new = build_both(cyc_t, cyc_d)
    with pytest.raises(ValueError):
        OLD.ancestor_set(old, "A")
    with pytest.raises(ValueError):
        NEW.ancestor_set(new, "A")
    with pytest.raises(ValueError):
        OLD.topo_sort(old, ["A", "B", "C"])
    with pytest.raises(ValueError):
        NEW.topo_sort(new, ["A", "B", "C"])


def test_is_testable_question_by_id_grade_rank_match_old():
    old, new = build_both(SMALL_T, SMALL_D, SMALL_Q)
    for tid in "XFECDBTZ":
        assert OLD.is_testable(old, tid) == NEW.is_testable(new, tid)
        assert OLD.grade_rank(old, tid) == NEW.grade_rank(new, tid)
    for qid in ["T_q1", "T_q2", "T_q10", "F_q1", "X_q1", "T_q9", "T_q", "nope",
                None, "T_q1_q2"]:
        assert OLD.question_by_id(old, qid) == NEW.question_by_id(new, qid)


def test_grade_rank_values():
    topics = [
        mk("a", grade=1, semester="上"),
        mk("b", grade=1, semester="下"),
        mk("c", grade=3),
        mk("d", grade=True),
        mk("e", grade="2"),
        mk("f"),
    ]
    _, new = build_both(topics, [])
    assert [NEW.grade_rank(new, t) for t in "abcdef"] == [2, 3, 6, 0, 0, 0]


CHAPTER_CASES = [
    "一年级上册 第1单元 5以内数的认识和加、减法",
    "三年级下册 综合与实践 有趣的推理",
    "七上 第一章 有理数 1.1",
    "七上 第一章 有理数",
    "九下 第二十六章 反比例函数",
    "不是章节串",
    "",
    None,
    "一年级上册 第1单元",
]


def test_parse_chapter_matches_old():
    for s in CHAPTER_CASES:
        assert OLD.parse_chapter(s) == NEW.parse_chapter(s)


def test_resolve_targets_matches_old():
    aliases = {
        "old1": {"targets": ["A", "B"]},
        "old2": ["C"],
        "old3": {"targets": "notalist"},
        "old4": {},
        "old5": {"targets": []},
    }
    for raw in ["old1", ["old1", "old2", "ZZ", "old1"], ["old3", "old4", "old5"],
                "", [], ["A", "A"]]:
        assert OLD.resolve_targets(raw, aliases) == NEW.resolve_targets(raw, aliases)
    assert NEW.resolve_targets("A", None) == ["A"]


def _random_dag(rng: random.Random, n: int):
    order = [f"n{i}" for i in range(n)]
    rng.shuffle(order)
    topics = []
    for tid in order:
        t = mk(tid)
        if rng.random() < 0.15:
            t["external"] = True
        if rng.random() < 0.3:
            t["grade"] = rng.randint(1, 12)
            t["semester"] = rng.choice(["上", "下"])
        topics.append(t)
    pos = {tid: i for i, tid in enumerate(order)}
    deps = []
    for tid in order:
        for pid in order:
            if pos[pid] < pos[tid] and rng.random() < 0.12:
                deps.append({"topicId": tid, "prerequisiteId": pid,
                             "strength": rng.choice(["hard", "soft", "bogus"])})
    questions = []
    for tid in order:
        for k in range(rng.randint(0, 3)):
            questions.append({"id": f"{tid}_q{k + 1}", "topicId": tid,
                              "difficulty": rng.choice(["basic", "standard", "advanced"]),
                              "type": "numeric", "prompt": "q", "answer": "1"})
    rng.shuffle(questions)
    return topics, deps, questions


def test_random_dags_differential_and_properties():
    rng = random.Random(20261104)
    for trial in range(200):
        topics, deps, questions = _random_dag(rng, rng.randint(1, 60))
        old, new = build_both(topics, deps, questions)
        assert _adj(old) == _adj(new)
        assert {t: [q["id"] for q in qs] for t, qs in old.bank.items()} == {
            t: [q["id"] for q in qs] for t, qs in new.bank.items()}
        assert old.has_bank == new.has_bank
        ids = [t["id"] for t in topics]
        for tid in ids:
            assert OLD.ancestor_set(old, tid) == NEW.ancestor_set(new, tid)
            assert OLD.is_testable(old, tid) == NEW.is_testable(new, tid)
        order = NEW.topo_sort(new, ids)
        assert OLD.topo_sort(old, ids) == order
        # 性质：拓扑序合法（先修在前）＋祖先闭包
        seen: set[str] = set()
        for tid in order:
            for e in new.prereqs[tid]:
                assert e["id"] in seen
            seen.add(tid)
        for tid in ids:
            anc = NEW.ancestor_set(new, tid)
            assert tid not in anc
            for p in new.prereqs[tid]:
                assert p["id"] in anc
                assert NEW.ancestor_set(new, p["id"]) <= anc
        subset = rng.sample(ids, k=rng.randint(0, len(ids)))
        assert OLD.topo_sort(old, subset) == NEW.topo_sort(new, subset)
        assert OLD.subgraph(old, subset) == NEW.subgraph(new, subset)


def test_determinism_repeated_builds():
    topics, deps, questions = _random_dag(random.Random(7), 40)
    _, g1 = build_both(topics, deps, questions)
    _, g2 = build_both(topics, deps, questions)
    assert NEW.topo_sort(g1, [t["id"] for t in topics]) == NEW.topo_sort(
        g2, [t["id"] for t in topics])
