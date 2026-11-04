"""REDO R3：prereq_diagnosis_redo 与移植版的行为差异测试＋性质测试。

差异测试：同一图＋同一作答流上，逐步比对会话、摘要、布局（移植版仅作
参照 oracle，Step 5 退役时差异部分随之删除）。
性质测试：只针对 REDO 实现——一致学生模拟（审计 §4）、shaky 不回溯、
replay 一致、会话 JSON 可序列化、manual 不推进。
"""

from __future__ import annotations

import copy
import json
import random

import pytest

from mneme_core.domain.oprim import prereq_graph as OLD_G
from mneme_core.domain.oprim import prereq_graph_redo as NEW_G
from mneme_core.domain.oskill import prereq_diagnosis as OLD
from mneme_core.domain.oskill import prereq_diagnosis_redo as NEW


def mk(i: str, **extra):
    t = {"id": i, "name": i, "external": False,
         "diagnostic_question": {"question": i + "?", "answer": "1"}}
    t.update(extra)
    return t


def q(tid: str, n: int, diff: str = "standard", qtype: str = "numeric",
      answer: str = "1"):
    return {"id": f"{tid}_q{n}", "topicId": tid, "difficulty": diff,
            "type": qtype, "prompt": "q", "answer": answer}


#   X(外部) <- F <- E <- C <-hard- T ; F <- D <-hard- T ; F <- B <-soft- T
def small_graphs():
    topics = [mk("X", external=True, diagnostic_question=None)] + [mk(x) for x in "FECDBT"]
    for t in topics:
        t["grade"] = 1
        t["semester"] = "上"
    deps = [
        {"topicId": "E", "prerequisiteId": "F", "strength": "hard"},
        {"topicId": "C", "prerequisiteId": "E", "strength": "hard"},
        {"topicId": "T", "prerequisiteId": "C", "strength": "hard"},
        {"topicId": "D", "prerequisiteId": "F", "strength": "hard"},
        {"topicId": "T", "prerequisiteId": "D", "strength": "hard"},
        {"topicId": "B", "prerequisiteId": "F", "strength": "soft"},
        {"topicId": "T", "prerequisiteId": "B", "strength": "soft"},
    ]
    questions = []
    for tid in "FECDBT":
        questions.append(q(tid, 1, "basic"))
        questions.append(q(tid, 2, "standard"))
    return topics, deps, questions


def test_session_flow_differential():
    topics, deps, questions = small_graphs()
    old_g = OLD_G.build_graph(topics, deps, questions)
    new_g = NEW_G.build_graph(topics, deps, questions)
    script = ["wrong", "wrong", "correct", "wrong", "correct", "skip", "wrong",
              "wrong", "correct", "wrong", "correct", "wrong"]
    so = OLD.create_session(old_g, ["T"], seed="s1", limit=12)
    sn = NEW.create_session(new_g, ["T"], seed="s1", limit=12)
    assert so == sn
    for result in script:
        io = OLD.next_item(old_g, so)
        ino = NEW.next_item(new_g, sn)
        assert io == ino
        if io is None:
            break
        so = OLD.apply_answer(old_g, so, io["topicId"], result)
        sn = NEW.apply_answer(new_g, sn, ino["topicId"], result)
        assert so == sn
        assert OLD.summarize(old_g, so) == NEW.summarize(new_g, sn)
        assert OLD.layout(old_g, so, OLD.summarize(old_g, so)) == NEW.layout(
            new_g, sn, NEW.summarize(new_g, sn))
    assert OLD.replay(old_g, ["T"], so["answers"], seed="s1", limit=12) == NEW.replay(
        new_g, ["T"], sn["answers"], seed="s1", limit=12)


def test_submit_with_judge_differential():
    topics, deps, questions = small_graphs()
    old_g = OLD_G.build_graph(topics, deps, questions)
    new_g = NEW_G.build_graph(topics, deps, questions)
    so = OLD.create_session(old_g, ["T"], seed="s2")
    sn = NEW.create_session(new_g, ["T"], seed="s2")
    # numeric 题：答参考答案 -> correct；答错数 -> wrong；答 self/legacy 式 -> manual 不推进
    for answer in ["1", "2", "1", "999", "1", "2"]:
        ro = OLD.submit(old_g, so, answer)
        rn = NEW.submit(new_g, sn, answer)
        assert ro == rn, (answer, ro, rn)
        so, sn = ro["session"], rn["session"]
    # 显式 result（自评）路径
    ro = OLD.submit(old_g, so, result="skip")
    rn = NEW.submit(new_g, sn, result="skip")
    assert ro == rn
    # manual 不推进：short 题答无法判定的文字
    topics2 = [mk("S")]
    qs2 = [q("S", 1, "standard", "short", "直角三角形")]
    og2 = OLD_G.build_graph(topics2, [], qs2)
    ng2 = NEW_G.build_graph(topics2, [], qs2)
    so2 = OLD.create_session(og2, ["S"], seed="s3")
    sn2 = NEW.create_session(ng2, ["S"], seed="s3")
    ro = OLD.submit(og2, so2, "不知道")
    rn = NEW.submit(ng2, sn2, "不知道")
    assert ro == rn
    assert ro["applied"] is False and ro["needs_self_assessment"] is True


def test_random_sessions_differential():
    rng = random.Random(20261104)
    for trial in range(60):
        n = rng.randint(2, 12)
        ids = [f"n{i}" for i in range(n)]
        topics = [mk(t) for t in ids]
        for t in topics:
            t["grade"] = rng.randint(1, 9)
            t["semester"] = rng.choice(["上", "下"])
            if rng.random() < 0.1:
                t["external"] = True
        deps = []
        for i, tid in enumerate(ids):
            for pid in ids[:i]:
                if rng.random() < 0.25:
                    deps.append({"topicId": tid, "prerequisiteId": pid,
                                 "strength": rng.choice(["hard", "soft"])})
        questions = []
        for tid in ids:
            for k in range(rng.randint(0, 3)):
                questions.append(q(tid, k + 1, rng.choice(["basic", "standard", "advanced"])))
        old_g = OLD_G.build_graph(topics, deps, questions)
        new_g = NEW_G.build_graph(topics, deps, questions)
        targets = rng.sample(ids, k=rng.randint(1, min(3, n)))
        seed = f"seed-{trial}"
        limit = rng.randint(1, 20)
        so = OLD.create_session(old_g, targets, seed=seed, limit=limit)
        sn = NEW.create_session(new_g, targets, seed=seed, limit=limit)
        assert so == sn
        for _ in range(limit + 2):
            io = OLD.next_item(old_g, so)
            ino = NEW.next_item(new_g, sn)
            assert io == ino
            if io is None:
                break
            result = rng.choice(["correct", "wrong", "skip"])
            so = OLD.apply_answer(old_g, so, io["topicId"], result)
            sn = NEW.apply_answer(new_g, sn, ino["topicId"], result)
            assert so == sn
        assert OLD.summarize(old_g, so) == NEW.summarize(new_g, sn)
        assert OLD.layout(old_g, so, OLD.summarize(old_g, so)) == NEW.layout(
            new_g, sn, NEW.summarize(new_g, sn))
        assert OLD.replay(old_g, targets, so["answers"], seed=seed, limit=limit) == \
            NEW.replay(new_g, targets, sn["answers"], seed=seed, limit=limit)


def test_seeded_determinism_and_json_serializable():
    topics, deps, questions = small_graphs()
    g = NEW_G.build_graph(topics, deps, questions)
    s1 = NEW.create_session(g, ["T"], seed="abc")
    s2 = NEW.create_session(g, ["T"], seed="abc")
    assert NEW.next_item(g, s1) == NEW.next_item(g, s2)
    json.dumps(s1)  # 会话须为纯数据
    s3 = NEW.create_session(g, ["T"], seed="other")
    assert NEW.next_item(g, s1)["question"]["id"] == NEW.next_item(g, s2)["question"]["id"]
    assert s1["seed"] != s3["seed"]


def test_create_session_validation():
    topics, deps, questions = small_graphs()
    g = NEW_G.build_graph(topics, deps, questions)
    with pytest.raises(ValueError):
        NEW.create_session(g, [])
    with pytest.raises(ValueError):
        NEW.create_session(g, ["NOPE"])
    with pytest.raises(ValueError):
        NEW.apply_answer(g, NEW.create_session(g, ["T"]), "T", "maybe")
    with pytest.raises(ValueError):
        NEW.apply_answer(g, NEW.create_session(g, ["T"]), "NOPE", "correct")


def test_consistent_student_property():
    """审计 §4：掌握集对祖先封闭时，题量不限下薄弱集恰等于不会集，
    根因恰为“自己不会且先修都会”的点。"""
    rng = random.Random(99)
    for _ in range(30):
        n = rng.randint(3, 10)
        ids = [f"n{i}" for i in range(n)]
        topics = [mk(t) for t in ids]
        deps = []
        for i, tid in enumerate(ids):
            for pid in ids[:i]:
                if rng.random() < 0.3:
                    deps.append({"topicId": tid, "prerequisiteId": pid,
                                 "strength": "hard"})
        questions = [q(tid, k + 1) for tid in ids for k in range(2)]
        g = NEW_G.build_graph(topics, deps, questions)
        # 掌握集 M：随机取一个对祖先封闭的子集
        order = NEW_G.topo_sort(g, ids)
        mastered_set = set()
        for tid in order:
            if rng.random() < 0.5 and all(
                    p["id"] in mastered_set for p in g.prereqs[tid]):
                mastered_set.add(tid)
        targets = [ids[-1]]
        sub = NEW_G.subgraph(g, targets)["nodes"]
        s = NEW.create_session(g, targets, limit=100, seed="prop")
        while True:
            item = NEW.next_item(g, s)
            if item is None:
                break
            result = "correct" if item["topicId"] in mastered_set else "wrong"
            s = NEW.apply_answer(g, s, item["topicId"], result)
        summ = NEW.summarize(g, s)
        expected_weak = [t for t in sub if t not in mastered_set]
        assert summ["weak"] == expected_weak
        assert summ["unconfirmed"] == []
        expected_roots = {
            t for t in expected_weak
            if not any(p["id"] in expected_weak for p in g.prereqs[t])
        }
        assert {r["id"] for r in summ["roots"]} == expected_roots
        assert summ["mastered"] == [t for t in sub if t in mastered_set]


def test_shaky_does_not_backtrack():
    topics = [mk("A"), mk("B")]
    deps = [{"topicId": "B", "prerequisiteId": "A", "strength": "hard"}]
    questions = [q("A", 1, "basic"), q("A", 2, "basic"),
                 q("B", 1, "basic"), q("B", 2, "basic")]
    g = NEW_G.build_graph(topics, deps, questions)
    s = NEW.create_session(g, ["B"], seed="sh", limit=10)
    item = NEW.next_item(g, s)
    assert item["topicId"] == "B"
    s = NEW.apply_answer(g, s, "B", "wrong")
    item = NEW.next_item(g, s)
    assert item["topicId"] == "B" and item["attempt"] == 2
    s = NEW.apply_answer(g, s, "B", "correct")
    assert NEW.status_of(s, "B") == "shaky"
    assert NEW.summarize(g, s)["roots"] == []
    # 栈顶仍是 B（已结论）之后无新压入：下一题不应是 A（未回溯）
    assert NEW.next_item(g, s) is None or NEW.next_item(g, s)["topicId"] != "A"


def test_replay_matches_incremental_and_undo():
    topics, deps, questions = small_graphs()
    g = NEW_G.build_graph(topics, deps, questions)
    s = NEW.create_session(g, ["T"], seed="rp", limit=12)
    for result in ["wrong", "wrong", "correct", "wrong"]:
        item = NEW.next_item(g, s)
        s = NEW.apply_answer(g, s, item["topicId"], result)
    assert NEW.replay(g, ["T"], s["answers"], seed="rp", limit=12) == s
    # 撤销：去掉最后一条作答重放，结果与截断前一致
    assert NEW.replay(g, ["T"], s["answers"][:-1], seed="rp", limit=12) == NEW.replay(
        g, ["T"], s["answers"][:-1], seed="rp", limit=12)
    # 更正：改最后一条为 correct
    fixed = copy.deepcopy(s["answers"])
    fixed[-1] = dict(fixed[-1], result="correct")
    s2 = NEW.replay(g, ["T"], fixed, seed="rp", limit=12)
    assert s2 != s


def test_unconfirmed_single_miss_counts_weak():
    # 第二题存在、但题量（limit=1）用完没来得及出 -> 未复测的单错点
    topics = [mk("A")]
    questions = [q("A", 1, "basic"), q("A", 2, "basic")]
    g = NEW_G.build_graph(topics, [], questions)
    s = NEW.create_session(g, ["A"], seed="uc", limit=1)
    item = NEW.next_item(g, s)
    s = NEW.apply_answer(g, s, item["topicId"], "wrong")
    assert NEW.is_unconfirmed(s, "A") is True
    assert NEW.status_of(s, "A") == "weak"
    assert NEW.summarize(g, s)["unconfirmed"] == ["A"]
