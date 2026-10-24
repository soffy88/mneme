"""P1 边工作台测试：规范集构建/边草案解析/图校验/alias 匹配（纯函数层）
＋两张新表的 metadata 结构。图夹具全部手造小图，不使用任何上游数据。
"""

from __future__ import annotations

import json

import pytest

from services.prereq_workbench import (
    CanonicalSet,
    CanonicalUnit,
    build_aliases,
    load_canonical_set,
    resolve_prereq_entries,
    suggest_must_keep,
    validate_graph,
)


def _unit(uid, name, tb="TB-G1", grade=1, prereqs=()):
    return CanonicalUnit(
        id=uid, name=name, textbook_id=tb, grade_num=grade,
        prerequisites=list(prereqs),
    )


def _canon(*units):
    return CanonicalSet(units={u.id: u for u in units})


# ── 规范集构建 ────────────────────────────────────────────────────────────
def _write_pkg(tmp_path, fname, tb_id, grade, units):
    data = {
        "textbook": {"id": tb_id, "grade": grade},
        "units": [
            {
                "id": uid, "textbook_id": tb_id, "name": name,
                "prerequisites": list(prereqs),
            }
            for uid, name, prereqs in units
        ],
    }
    (tmp_path / fname).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_load_canonical_set_merges_same_book_duplicate(tmp_path):
    _write_pkg(
        tmp_path, "book.json", "TB-G10", "高一",
        [
            ("TB-G10-ku-充分条件", "充分条件", ["命题"]),
            ("TB-G10-ku003", "充分条件", ["TB-G10-ku001"]),
            ("TB-G10-ku001", "集合", []),
            ("TB-G10-ku-命题", "命题", []),
        ],
    )
    canon = load_canonical_set(tmp_path, ("book.json",))
    assert len(canon.units) == 3
    assert len(canon.merges) == 1
    kept = canon.units["TB-G10-ku-充分条件"]
    assert kept.grade_num == 10
    # 编号尾行的先修条目并入保留行
    assert "TB-G10-ku001" in kept.prerequisites
    assert "命题" in kept.prerequisites


# ── 边草案解析 ────────────────────────────────────────────────────────────
def test_resolve_categories():
    a = _unit("A", "甲")
    b = _unit("B", "乙")
    c = _unit("C", "丙", tb="TB-G2", grade=2)
    dup1 = _unit("D1", "同名", tb="TB-G1")
    dup2 = _unit("D2", "同名", tb="TB-G2", grade=2)
    src = _unit(
        "S", "源", prereqs=[
            "B",            # id 直达
            "丙",            # 唯一名
            "同名",          # 同名多义但本册（TB-G1）唯一 → D1
            "ku-007",       # 局部号：只出清单
            "查无此名",      # 不可解析
            "源",            # 自引用：拦截
            "B",            # 重复：去重
        ],
    )
    res = resolve_prereq_entries(_canon(a, b, c, dup1, dup2, src))
    pairs = {(e["ku_id"], e["prerequisite_ku_id"]) for e in res.edges}
    assert pairs == {("S", "B"), ("S", "C"), ("S", "D1")}
    assert res.counts["id_direct"] == 2  # 含重复那条的计数（原始条目口径）
    assert res.counts["unique_name"] == 2  # 「丙」＋自引用「源」（计数后被自环拦截）
    assert res.counts["book_disambiguated"] == 1
    assert res.counts["local_number"] == 1
    assert res.counts["unresolvable"] == 1
    assert res.duplicates_removed == 1
    assert len(res.self_blocked) == 1
    assert all(e["review_status"] == "draft" for e in res.edges)
    assert all(e["source"] == "existing" for e in res.edges)


def test_resolve_ambiguous_full_not_imported():
    d1 = _unit("D1", "同名", tb="TB-G2", grade=2)
    d2 = _unit("D2", "同名", tb="TB-G3", grade=3)
    src = _unit("S", "源", tb="TB-G1", prereqs=["同名"])
    res = resolve_prereq_entries(_canon(d1, d2, src))
    assert res.edges == []
    assert res.counts["ambiguous_full"] == 1
    assert res.ambiguous_entries[0]["candidates"] == ["D1", "D2"]


# ── 图校验 ────────────────────────────────────────────────────────────────
def _edge(a, b, strength="hard"):
    return {"ku_id": a, "prerequisite_ku_id": b, "strength": strength}


def test_validate_detects_cycle_and_prints_path():
    grades = {"A": 1, "B": 1, "C": 1}
    rep = validate_graph([_edge("A", "B"), _edge("B", "C"), _edge("C", "A")], grades)
    assert rep["ok"] is False
    assert rep["summary"]["cycles"] == 1
    cyc = rep["errors"]["cycles"][0]
    assert cyc[0] == cyc[-1] and set(cyc) == {"A", "B", "C"}


def test_validate_self_loop_duplicate_dangling_grade():
    grades = {"A": 2, "B": 1}
    rep = validate_graph(
        [_edge("A", "A"), _edge("A", "B"), _edge("A", "B"), _edge("A", "ZZ")],
        grades,
    )
    assert rep["summary"]["self_loops"] == 1
    assert rep["summary"]["duplicate_pairs"] == 1
    assert rep["summary"]["dangling"] == 1
    assert rep["ok"] is False

    rep2 = validate_graph([_edge("B", "A")], grades)  # 一年级的先修是二年级 → 逆序
    assert rep2["summary"]["grade_violations"] == 1
    assert rep2["ok"] is False


def test_validate_roots_and_transitive_redundancy():
    grades = {"A": 1, "B": 1, "C": 1, "D": 1}
    edges = [_edge("C", "B"), _edge("B", "A"), _edge("C", "A"), _edge("D", "A", "soft")]
    rep = validate_graph(edges, grades, root_reasons={"A": "起点"})
    assert rep["ok"] is True
    assert rep["warnings"]["roots"] == ["A"]
    assert rep["warnings"]["roots_missing_reason"] == []
    red = rep["warnings"]["transitive_redundant"]
    assert len(red) == 1
    assert red[0]["ku_id"] == "C" and red[0]["prerequisite_ku_id"] == "A"
    assert red[0]["via_all_hard_path"] == ["C", "B", "A"]


def test_validate_soft_edge_redundant_via_any_path_only():
    grades = {"A": 1, "B": 1, "C": 1}
    edges = [_edge("C", "B", "soft"), _edge("B", "A"), _edge("C", "A")]
    rep = validate_graph(edges, grades)
    red = {(r["ku_id"], r["prerequisite_ku_id"]): r for r in rep["warnings"]["transitive_redundant"]}
    # C→A 的替代路径含 soft 边：任意路径成立、全 hard 路径不成立
    assert red[("C", "A")]["via_any_path"] == ["C", "B", "A"]
    assert red[("C", "A")]["via_all_hard_path"] is None


# ── alias 匹配 ────────────────────────────────────────────────────────────
def test_build_aliases_layers():
    canon = _canon(
        _unit("K1", "唯一名"),
        _unit("K2", "重名", tb="TB-G3", grade=3),
        _unit("K3", "重名", tb="TB-G4", grade=4),
        _unit("K4", "平面图形的拼组"),
    )
    legacy = [
        {"legacy_id": "L1", "legacy_source": "ctsf", "name": "唯一名", "grade_num": 1},
        {"legacy_id": "L2", "legacy_source": "ctsf", "name": "重名", "grade_num": 4},
        {"legacy_id": "L3", "legacy_source": "cnmath", "name": "平面图形的拼组与拆分", "grade_num": 2},
        {"legacy_id": "L4", "legacy_source": "cnmath", "name": "毫无关系", "grade_num": 2},
    ]
    built = build_aliases(legacy, canon)
    by_id = {r["legacy_id"]: r for r in built.rows}
    assert by_id["L1"]["match_method"] == "exact_name"
    assert by_id["L1"]["confidence"] == "high"
    assert by_id["L2"]["match_method"] == "exact_name_disambiguated"
    assert by_id["L2"]["canonical_id"] == "K3"
    assert [p["legacy_id"] for p in built.containment_pool] == ["L3"]
    assert built.none_ids == ["L4"]
    assert all(r["status"] == "auto" for r in built.rows)


def test_suggest_must_keep():
    canon = _canon(_unit("K1", "1～5的认识"), _unit("K2", "加法（5以内）"))
    out = suggest_must_keep(
        [
            {"legacy_id": "M1", "name": "1到5各数的认识"},
            {"legacy_id": "M2", "name": None, "hint": "加法基础"},
        ],
        canon,
    )
    by_id = {r["legacy_id"]: r for r in out}
    assert by_id["M1"]["suggested_canonical_id"] == "K1"
    assert by_id["M2"]["suggested_canonical_id"] == "K2"
    assert "人工" in by_id["M2"]["basis"]


# ── 新表 metadata ─────────────────────────────────────────────────────────
def test_workbench_tables_metadata():
    from services.models import Base

    edge = Base.metadata.tables["prereq_edge"]
    cols = set(edge.columns.keys())
    assert {
        "ku_id", "prerequisite_ku_id", "strength", "reason", "source",
        "review_status", "created_at", "updated_at",
    } <= cols
    uqs = {
        tuple(sorted(c.columns.keys()))
        for c in edge.constraints
        if c.__class__.__name__ == "UniqueConstraint"
    }
    assert ("ku_id", "prerequisite_ku_id") in uqs

    alias = Base.metadata.tables["ku_alias"]
    assert {
        "legacy_id", "legacy_source", "canonical_id", "match_method",
        "confidence", "group_id", "status", "note",
    } <= set(alias.columns.keys())
    assert alias.columns["canonical_id"].nullable is True


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
