"""REDO 全量差异测试：快照 JSON 只读比对（过渡性测试）。

读 ``data/cn_math_taxonomy`` 的 topics / dependencies / questions 全量，
同一输入上比对新旧两实现：祖先、拓扑序、题库、可测性、章节解析、
判题 verdict。快照为 BORROW 资产（Step 5 退役）；本文件随退役删除，
不进 Step 4 后的常驻套件。
"""

from __future__ import annotations

import json
import os

from mneme_core.domain.oprim import prereq_graph as OLD_G
from mneme_core.domain.oprim import prereq_graph_redo as NEW_G
from mneme_core.domain.oprim.prereq_judge import judge_question as old_judge
from mneme_core.domain.oprim.prereq_judge_redo import judge_question as new_judge

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                    "data", "cn_math_taxonomy")


def _load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def _graphs():
    topics = _load("topics.json")
    deps = _load("dependencies.json")
    questions = _load("questions.json")
    return (
        OLD_G.build_graph(topics, deps, questions),
        NEW_G.build_graph(topics, deps, questions),
        topics,
        questions,
    )


def test_snapshot_graph_full_differential():
    old, new, topics, _ = _graphs()
    assert len(topics) == 531
    ids = [t["id"] for t in topics]
    for tid in ids:
        assert OLD_G.ancestor_set(old, tid) == NEW_G.ancestor_set(new, tid)
        assert OLD_G.is_testable(old, tid) == NEW_G.is_testable(new, tid)
        assert OLD_G.grade_rank(old, tid) == NEW_G.grade_rank(new, tid)
        assert [q["id"] for q in old.bank[tid]] == [q["id"] for q in new.bank[tid]]
        assert OLD_G.parse_chapter(old.by_id[tid].get("chapter")) == \
            NEW_G.parse_chapter(new.by_id[tid].get("chapter"))
    assert OLD_G.topo_sort(old, ids) == NEW_G.topo_sort(new, ids)
    assert OLD_G.subgraph(old, ids) == NEW_G.subgraph(new, ids)
    assert old.has_bank == new.has_bank


def test_snapshot_judge_full_differential():
    _, _, _, questions = _graphs()
    assert len(questions) == 2271
    for question in questions:
        ref = question.get("answer")
        candidates = [ref, f" {ref} " if isinstance(ref, str) else ref]
        if isinstance(ref, str) and ref.lstrip("+-").isdigit():
            candidates.append(str(int(ref) + 1))
        if question.get("type") == "choice":
            candidates.append("Z")
        for user in candidates:
            assert old_judge(question, user) == new_judge(question, user), (
                question["id"], question.get("type"), user)
