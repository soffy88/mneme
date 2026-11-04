"""mneme-core prereq_graph_redo — 先修知识图（DAG）纯计算的干净室重做。

算法描述（本实现唯一的依据；与移植实现逐行无关）：

  输入：知识点列表 topics（每点含 id、是否 external、年级/学期、章节串、
  diagnostic_question），先修边 deps（每条含 topicId、prerequisiteId、strength
  hard|soft、reason），题库 questions（每题含 id、topicId、difficulty、type）。
  边的方向：topicId 依赖 prerequisiteId（先修在前）。

  规则：
  - 建图：未知端点的边丢弃；重复边去重；strength 只认 "soft"，其余一律 hard；
    每点的先修按 hard 优先、同级按 topics 顺序排；被依赖表按 topics 顺序排。
  - 题库：只收 topicId 在图内且该点非 external 的题；再对尚无题的非 external 点，
    若其 diagnostic_question 有题面，合成一道 legacy 题（id 为 "<topic>_q1"，
    difficulty standard）；每点题库按题号后缀 _q<n> 升序。
  - 祖先：严格祖先（不含自身），传递闭包；遇环抛 ValueError。
  - 拓扑序：Kahn 算法；每轮取 topics 顺序最靠前的零入度点，保证确定性；
    子图有环抛 ValueError。
  - 子图：目标点＋全部祖先，拓扑序。
  - 可测：点存在、非 external、题库非空。
  - 题号："<topicId>_q<数字>" 反查题库；格式不符返回 None。
  - 年级秩：grade*2＋（下学期加 1）；无 grade 时 0。
  - 章节串：三段式解析（小学单元式／综合与实践式／通用章式），无法解析时
    chapterName 取原串、其余为空。
  - 别名展开：旧 id 按别名表展开成 targets 列表（dict 形取 targets 键、list 形
    直接取），未知 id 原样保留，去重保序。

Pure functions, no IO。本模块与移植版 ``prereq_graph`` 行为等价（差异测试见
``tests/test_prereq_redo_graph.py``），切换前两者并存、互不 import。
"""

from __future__ import annotations

import heapq
import re
from typing import Any

__all__ = [
    "DIFF_RANK",
    "PrereqGraph",
    "build_graph",
    "ancestor_set",
    "ancestors",
    "topo_sort",
    "subgraph",
    "is_testable",
    "question_by_id",
    "grade_rank",
    "parse_chapter",
    "resolve_targets",
]

DIFF_RANK = {"basic": 0, "standard": 1, "advanced": 2}

_CHAPTER_PRIMARY = re.compile(r"([一二三四五六])年级([上下])册 (第\d+单元) (.+)")
_CHAPTER_PRACTICE = re.compile(r"([一二三四五六])年级([上下])册 (综合与实践) (.+)")
_CHAPTER_GENERIC = re.compile(r"(\S+) (第\S+章) (\S+?)(?: (\S+))?")
_QUESTION_SUFFIX = re.compile(r"_q(\d+)$")


def _question_number(q: dict[str, Any]) -> int:
    m = _QUESTION_SUFFIX.search(str(q.get("id", "")))
    return int(m.group(1)) if m else 0


class PrereqGraph:
    """图对象：邻接表＋题库。祖先闭包按需算、按点缓存。"""

    def __init__(
        self,
        topics: list[dict[str, Any]],
        by_id: dict[str, dict[str, Any]],
        index: dict[str, int],
        prereqs: dict[str, list[dict[str, Any]]],
        dependents: dict[str, list[dict[str, Any]]],
        bank: dict[str, list[dict[str, Any]]],
        has_bank: bool,
    ) -> None:
        self.topics = topics
        self.by_id = by_id
        self.index = index
        self.prereqs = prereqs
        self.dependents = dependents
        self.bank = bank
        self.has_bank = has_bank
        self._ancestor_cache: dict[str, set[str]] = {}


def build_graph(
    topics: list[dict[str, Any]],
    deps: list[dict[str, Any]],
    questions: list[dict[str, Any]] | None = None,
) -> PrereqGraph:
    """按算法描述建图（见模块 docstring）。"""
    by_id = {t["id"]: t for t in topics}
    index = {t["id"]: i for i, t in enumerate(topics)}
    prereqs: dict[str, list[dict[str, Any]]] = {t["id"]: [] for t in topics}
    dependents: dict[str, list[dict[str, Any]]] = {t["id"]: [] for t in topics}

    seen: set[tuple[str, str]] = set()
    for d in deps:
        tid, pid = d.get("topicId"), d.get("prerequisiteId")
        if tid not in by_id or pid not in by_id or (tid, pid) in seen:
            continue
        seen.add((tid, pid))
        strength = "soft" if d.get("strength") == "soft" else "hard"
        prereqs[tid].append({"id": pid, "strength": strength, "reason": d.get("reason")})
        dependents[pid].append({"id": tid, "strength": strength})
    for tid in prereqs:
        prereqs[tid].sort(
            key=lambda e: (0 if e["strength"] == "hard" else 1, index[e["id"]])
        )
        dependents[tid].sort(key=lambda e: index[e["id"]])

    bank: dict[str, list[dict[str, Any]]] = {t["id"]: [] for t in topics}
    filed = 0
    for q in questions if isinstance(questions, list) else []:
        tid = q.get("topicId") if q else None
        if tid in bank and not by_id[tid].get("external"):
            bank[tid].append(q)
            filed += 1
    for t in topics:
        if t.get("external") or bank[t["id"]]:
            continue
        dq = t.get("diagnostic_question")
        if dq and dq.get("question"):
            bank[t["id"]].append(
                {
                    "id": t["id"] + "_q1",
                    "topicId": t["id"],
                    "difficulty": "standard",
                    "type": "legacy",
                    "prompt": dq["question"],
                    "answer": dq.get("answer"),
                    "explanation": "",
                }
            )
    for tid in bank:
        bank[tid].sort(key=_question_number)
    return PrereqGraph(topics, by_id, index, prereqs, dependents, bank, filed > 0)


def ancestor_set(graph: PrereqGraph, tid: str) -> set[str]:
    """严格祖先集合（不含自身）；迭代后序＋路径检测，遇环抛 ValueError。"""
    cache = graph._ancestor_cache
    if tid in cache:
        return cache[tid]
    done: dict[str, set[str]] = {}
    on_path: set[str] = set()
    stack: list[tuple[str, bool]] = [(tid, False)]
    while stack:
        node, expanded = stack.pop()
        if node in cache or (node in done and not expanded):
            continue
        if expanded:
            acc: set[str] = set()
            for edge in graph.prereqs[node]:
                pid = edge["id"]
                acc.add(pid)
                acc |= done.get(pid, cache.get(pid, set()))
            done[node] = acc
            on_path.discard(node)
            continue
        if node in on_path:
            raise ValueError("先修图存在环：" + node)
        on_path.add(node)
        stack.append((node, True))
        for edge in graph.prereqs[node]:
            nxt = edge["id"]
            if nxt not in cache and nxt not in done:
                stack.append((nxt, False))
    cache.update(done)
    return cache[tid]


def ancestors(graph: PrereqGraph, ids: str | list[str]) -> set[str]:
    out: set[str] = set()
    for tid in [ids] if isinstance(ids, str) else ids:
        out |= ancestor_set(graph, tid)
    return out


def topo_sort(graph: PrereqGraph, ids: Any) -> list[str]:
    """对节点子集做拓扑排序（先修在前）；同层按 topics 顺序，确定性。"""
    members = list(dict.fromkeys(ids))
    member_set = set(members)
    indegree = {m: 0 for m in members}
    for m in members:
        for edge in graph.prereqs[m]:
            if edge["id"] in member_set:
                indegree[m] += 1
    ready = [(graph.index[m], m) for m in members if indegree[m] == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        _, cur = heapq.heappop(ready)
        order.append(cur)
        for edge in graph.dependents[cur]:
            nxt = edge["id"]
            if nxt not in member_set:
                continue
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(ready, (graph.index[nxt], nxt))
    if len(order) != len(member_set):
        raise ValueError("拓扑排序失败：子图存在环")
    return order


def subgraph(graph: PrereqGraph, targets: list[str]) -> dict[str, Any]:
    """目标集合的先修子图：目标 + 所有祖先，拓扑序。"""
    members = set(dict.fromkeys(targets)) | ancestors(graph, targets)
    return {"nodes": topo_sort(graph, members), "set": set(members)}


def is_testable(graph: PrereqGraph, tid: str) -> bool:
    t = graph.by_id.get(tid)
    return bool(t and not t.get("external") and graph.bank.get(tid))


def question_by_id(graph: PrereqGraph, qid: str | None) -> dict[str, Any] | None:
    head, sep, tail = (qid or "").rpartition("_q")
    if not sep or not tail.isdigit():
        return None
    return next((q for q in graph.bank.get(head, []) if q.get("id") == qid), None)


def grade_rank(graph: PrereqGraph, tid: str) -> int:
    """年级 ×2 + 学期（下=1），用于学习路径排序；没有 grade 时 0。"""
    t = graph.by_id.get(tid)
    g = t.get("grade") if t else None
    if not isinstance(g, (int, float)) or isinstance(g, bool):
        return 0
    return int(g * 2 + (1 if t and t.get("semester") == "下" else 0))


def parse_chapter(chapter: str | None) -> dict[str, str]:
    """章节串解析（见模块 docstring）；无法解析时 chapterName 取原串。"""
    s = chapter or ""
    m = _CHAPTER_PRIMARY.fullmatch(s) or _CHAPTER_PRACTICE.fullmatch(s)
    if m:
        return {"volume": m[1] + m[2], "chapterNo": m[3], "chapterName": m[4], "section": ""}
    m = _CHAPTER_GENERIC.fullmatch(s)
    if not m:
        return {"volume": "", "chapterNo": "", "chapterName": s, "section": ""}
    return {
        "volume": m[1],
        "chapterNo": m[2],
        "chapterName": m[3],
        "section": m[4] or "",
    }


def resolve_targets(raw_ids: str | list[str], aliases: dict[str, Any] | None) -> list[str]:
    """把旧 id 按别名表展开成图中的知识点；未知 id 原样保留，去重保序。"""
    amap = aliases or {}
    out: list[str] = []
    for tid in [raw_ids] if isinstance(raw_ids, str) else raw_ids:
        if not tid:
            continue
        spec = amap.get(tid)
        targets: list[str] | None = None
        if isinstance(spec, dict) and isinstance(spec.get("targets"), list):
            targets = spec["targets"]
        elif isinstance(spec, list):
            targets = spec
        for x in targets if targets else [tid]:
            if x not in out:
                out.append(x)
    return out
