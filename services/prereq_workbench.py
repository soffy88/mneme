"""先修图谱边工作台核心逻辑（P1，干净室自写）。

职责四块，全部纯函数、无 DB 依赖，便于单测与脚本复用：

1. 规范集构建：从 ``data/ku_packages/`` 的 23 册数学包文件读 units，
   按 P1 定版口径（以包为源）构建规范 KU 集；同册同名重复对合并
   （保留 slug 式 id，编号尾 id 的先修条目并入保留行）。
2. 边草案解析：把规范集 KU 的 ``prerequisites`` 原始条目逐条分类解析
   （合法 id／包内局部号／唯一名／同名多义本册消歧／完全歧义／不可解析），
   解析域严格限定规范集；只有可确定解析的条目才生成 ``prereq_edge`` 草案。
   包内局部号（ ``ku-NNN`` ）的编号映射表未随包保留（分章提取时的临时
   编号），语义不可验证——只出清单，永不自动入边。
3. 图校验：对任意边集＋KU 集做不变量检查（无环／无自环／无重边／
   边两端存在／年级序／根点清单／传递冗余）。
4. alias 匹配：legacy KU（ctsf／cnmath）按名对规范集做精确层匹配与
   包含候选池生成；必保集给出建议映射（只出报表，不落 approved）。

本模块不读 ``data/cn_math_taxonomy/`` 任何文件，不依赖既有先修图/判题
移植模块；数据源只有 Mneme 自有包文件与生产库只读提取的 legacy 清单。
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

# ── 规范集册清单（P1 定版：22 个 RENJIAO 文件＋g10-a 作必修一册） ──────────
CANONICAL_PACKAGE_FILES: tuple[str, ...] = (
    "RENJIAO-G1-MATH-S.json",
    "HUJIAO-G1-MATH-S.json",
    "RENJIAO-G1-MATH-X.json",
    "HUJIAO-G1-MATH-X.json",
    "RENJIAO-G2-MATH-S.json",
    "HUJIAO-G2-MATH-S.json",
    "RENJIAO-G2-MATH-X.json",
    "HUJIAO-G2-MATH-X.json",
    "RENJIAO-G3-MATH-S.json",
    "RENJIAO-G3-MATH-X.json",
    "RENJIAO-G4-MATH-S.json",
    "HUJIAO-G4-MATH-S.json",
    "RENJIAO-G4-MATH-X.json",
    "RENJIAO-G5-MATH-S.json",
    "HUJIAO-G5-MATH-S.json",
    "RENJIAO-G5-MATH-X.json",
    "RENJIAO-G6-MATH-S.json",
    "RENJIAO-G6-MATH-X.json",
    "RENJIAO-G7-MATH-S.json",
    "RENJIAO-G7-MATH-X.json",
    "RENJIAO-G8-MATH-S.json",
    "RENJIAO-G8-MATH-X.json",
    "RENJIAO-G9-MATH-S.json",
    "RENJIAO-G9-MATH-X.json",
    "RENJIAO-G10-MATH-BX2.json",
    "RENJIAO-G11-MATH-A-SBX1.json",
    "RENJIAO-G11-MATH-A-SBX2.json",
    "RENJIAO-G12-MATH-A-SBX3.json",
    "renjiao-math-g10-a.json",
)

_NUMBERED_TAIL_RE = re.compile(r"-ku\d{3}$")
_LOCAL_NUMBER_RE = re.compile(r"^ku-\d+$")
_ID_LIKE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*[-:]")
_GRADE_G_RE = re.compile(r"G(\d{1,2})")
_CN_GRADE = {"高一": 10, "高二": 11, "高三": 12}


def grade_num_from_package(textbook: dict, textbook_id: str) -> int | None:
    """由包元数据推导年级数字（1–12）；推不出返回 None。"""
    grade = str(textbook.get("grade") or "")
    m = _GRADE_G_RE.fullmatch(grade)
    if m:
        return int(m.group(1))
    if grade in _CN_GRADE:
        return _CN_GRADE[grade]
    m = re.search(r"-G(\d{1,2})-", textbook_id)
    if m:
        return int(m.group(1))
    if textbook_id == "renjiao-math-g10-a":
        return 10
    return None


# ── 规范集 ────────────────────────────────────────────────────────────────
@dataclass
class CanonicalUnit:
    id: str
    name: str
    textbook_id: str
    grade_num: int | None
    prerequisites: list[str] = field(default_factory=list)


@dataclass
class CanonicalSet:
    units: dict[str, CanonicalUnit]
    merges: list[dict] = field(default_factory=list)

    def name_index(self) -> dict[str, list[str]]:
        idx: dict[str, list[str]] = defaultdict(list)
        for u in self.units.values():
            idx[u.name].append(u.id)
        return dict(idx)

    def grade_map(self) -> dict[str, int | None]:
        return {uid: u.grade_num for uid, u in self.units.items()}


def load_canonical_set(
    packages_dir: str | Path,
    package_files: tuple[str, ...] = CANONICAL_PACKAGE_FILES,
) -> CanonicalSet:
    """从包文件构建规范集；同册同名重复对按定版口径合并。"""
    raw_units: list[CanonicalUnit] = []
    for fname in package_files:
        data = json.loads((Path(packages_dir) / fname).read_text(encoding="utf-8"))
        textbook = data.get("textbook") or {}
        tb_id = textbook.get("id") or Path(fname).stem
        grade_num = grade_num_from_package(textbook, tb_id)
        for u in data.get("units") or []:
            raw_units.append(
                CanonicalUnit(
                    id=u["id"],
                    name=u["name"],
                    textbook_id=u.get("textbook_id") or tb_id,
                    grade_num=grade_num,
                    prerequisites=[str(p) for p in (u.get("prerequisites") or [])],
                )
            )

    units: dict[str, CanonicalUnit] = {}
    merges: list[dict] = []
    by_book_name: dict[tuple[str, str], CanonicalUnit] = {}
    for u in raw_units:
        key = (u.textbook_id, u.name)
        kept = by_book_name.get(key)
        if kept is None:
            by_book_name[key] = u
            units[u.id] = u
            continue
        # 同册同名重复对：保留非编号尾 id 的一行，另一行的先修条目并入。
        if _NUMBERED_TAIL_RE.search(kept.id) and not _NUMBERED_TAIL_RE.search(u.id):
            kept, dropped = u, kept
            by_book_name[key] = kept
            units.pop(dropped.id, None)
            units[kept.id] = kept
        else:
            dropped = u
        for p in dropped.prerequisites:
            if p not in kept.prerequisites:
                kept.prerequisites.append(p)
        merges.append(
            {
                "kept_id": kept.id,
                "dropped_id": dropped.id,
                "name": u.name,
                "textbook_id": u.textbook_id,
            }
        )
    return CanonicalSet(units=units, merges=merges)


# ── 边草案解析 ────────────────────────────────────────────────────────────
@dataclass
class Resolution:
    total_entries: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    edges: list[dict] = field(default_factory=list)
    duplicates_removed: int = 0
    self_blocked: list[dict] = field(default_factory=list)
    local_entries: list[dict] = field(default_factory=list)
    ambiguous_entries: list[dict] = field(default_factory=list)
    unresolvable_entries: list[dict] = field(default_factory=list)
    outside_entries: list[dict] = field(default_factory=list)


def _bump(counts: dict[str, int], key: str) -> None:
    counts[key] = counts.get(key, 0) + 1


def resolve_prereq_entries(canon: CanonicalSet) -> Resolution:
    """逐条解析规范集 KU 的 prerequisites 原始条目（口径见模块 docstring）。"""
    res = Resolution()
    name_index = canon.name_index()
    seen_edges: set[tuple[str, str]] = set()

    def emit(unit: CanonicalUnit, target: str, category: str) -> None:
        _bump(res.counts, category)
        if target == unit.id:
            res.self_blocked.append(
                {"ku_id": unit.id, "entry": target, "category": category}
            )
            return
        key = (unit.id, target)
        if key in seen_edges:
            res.duplicates_removed += 1
            return
        seen_edges.add(key)
        res.edges.append(
            {
                "ku_id": unit.id,
                "prerequisite_ku_id": target,
                "strength": "hard",
                "source": "existing",
                "review_status": "draft",
                "resolved_via": category,
            }
        )

    for unit in canon.units.values():
        for raw in unit.prerequisites:
            entry = str(raw).strip()
            if not entry:
                continue
            res.total_entries += 1
            if entry in canon.units:
                emit(unit, entry, "id_direct")
            elif _LOCAL_NUMBER_RE.match(entry):
                _bump(res.counts, "local_number")
                res.local_entries.append({"ku_id": unit.id, "entry": entry})
            elif _ID_LIKE_RE.match(entry):
                _bump(res.counts, "id_outside_domain")
                res.outside_entries.append({"ku_id": unit.id, "entry": entry})
            else:
                cands = name_index.get(entry, [])
                if len(cands) == 1:
                    emit(unit, cands[0], "unique_name")
                elif len(cands) > 1:
                    in_book = [
                        c
                        for c in cands
                        if canon.units[c].textbook_id == unit.textbook_id
                    ]
                    if len(in_book) == 1:
                        emit(unit, in_book[0], "book_disambiguated")
                    else:
                        _bump(res.counts, "ambiguous_full")
                        res.ambiguous_entries.append(
                            {"ku_id": unit.id, "entry": entry, "candidates": cands}
                        )
                else:
                    _bump(res.counts, "unresolvable")
                    res.unresolvable_entries.append(
                        {"ku_id": unit.id, "entry": entry}
                    )
    return res


# ── 图校验 ────────────────────────────────────────────────────────────────
def _find_cycles(adj: dict[str, list[str]], limit: int = 50) -> list[list[str]]:
    """DFS 找环，返回环路节点序列（首尾同点），最多 limit 条。"""
    cycles: list[list[str]] = []
    seen_keys: set[tuple[str, ...]] = set()
    color: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str) -> None:
        color[node] = 1
        stack.append(node)
        for nxt in adj.get(node, []):
            if len(cycles) >= limit:
                return
            state = color.get(nxt, 0)
            if state == 0:
                dfs(nxt)
            elif state == 1:
                i = stack.index(nxt)
                cyc = stack[i:] + [nxt]
                key = tuple(sorted(set(cyc)))
                if key not in seen_keys:
                    seen_keys.add(key)
                    cycles.append(cyc)
        stack.pop()
        color[node] = 2

    for n in list(adj):
        if color.get(n, 0) == 0:
            dfs(n)
    return cycles


def _alt_path(
    adj: dict[str, list[dict]], src: str, dst: str, *, all_hard: bool
) -> list[str] | None:
    """找 src→dst 长度≥2 的替代路径（all_hard 时要求整条路径都是 hard 边）。"""
    queue: deque[tuple[str, list[str]]] = deque()
    visited: set[str] = set()
    for e in adj.get(src, []):
        nxt = e["to"]
        if nxt == src:
            continue
        if all_hard and e["strength"] != "hard":
            continue
        queue.append((nxt, [src, nxt]))
    while queue:
        node, path = queue.popleft()
        if node == dst and len(path) >= 3:
            return path
        if node in visited:
            continue
        visited.add(node)
        for e in adj.get(node, []):
            nxt = e["to"]
            if all_hard and e["strength"] != "hard":
                continue
            if nxt not in path:
                queue.append((nxt, path + [nxt]))
    return None


def validate_graph(
    edges: list[dict],
    grades: dict[str, int | None],
    root_reasons: dict[str, str] | None = None,
) -> dict:
    """校验边集对 KU 集（grades 的键集）的不变量，返回结构化报告。

    edges 元素须含 ku_id / prerequisite_ku_id / strength。
    硬错误（ok=False）：重边、自环、悬空（端点不在 KU 集）、环、年级逆序。
    警告：根点缺 root 说明、传递冗余边。
    """
    root_reasons = root_reasons or {}
    ku_ids = set(grades)
    pair_counts: dict[tuple[str, str], int] = defaultdict(int)
    self_loops: list[dict] = []
    dangling: list[dict] = []
    grade_violations: list[dict] = []
    clean_edges: list[dict] = []

    for e in edges:
        pair = (e["ku_id"], e["prerequisite_ku_id"])
        pair_counts[pair] += 1
        if e["ku_id"] == e["prerequisite_ku_id"]:
            self_loops.append(e)
            continue
        if e["ku_id"] not in ku_ids or e["prerequisite_ku_id"] not in ku_ids:
            dangling.append(e)
            continue
        clean_edges.append(e)
        g_from = grades.get(e["ku_id"])
        g_to = grades.get(e["prerequisite_ku_id"])
        if g_from is not None and g_to is not None and g_to > g_from:
            grade_violations.append({**e, "ku_grade": g_from, "prereq_grade": g_to})

    duplicates = [
        {"ku_id": a, "prerequisite_ku_id": b, "count": n}
        for (a, b), n in sorted(pair_counts.items())
        if n > 1
    ]

    adj_simple: dict[str, list[str]] = defaultdict(list)
    adj_full: dict[str, list[dict]] = defaultdict(list)
    has_prereq: set[str] = set()
    for e in clean_edges:
        adj_simple[e["ku_id"]].append(e["prerequisite_ku_id"])
        adj_full[e["ku_id"]].append(
            {"to": e["prerequisite_ku_id"], "strength": e.get("strength", "hard")}
        )
        has_prereq.add(e["ku_id"])
    cycles = _find_cycles(adj_simple)

    redundant: list[dict] = []
    for e in clean_edges:
        rest = [x for x in adj_full[e["ku_id"]] if x["to"] != e["prerequisite_ku_id"]]
        adj_minus = dict(adj_full)
        adj_minus[e["ku_id"]] = rest
        via_any = _alt_path(
            adj_minus, e["ku_id"], e["prerequisite_ku_id"], all_hard=False
        )
        via_hard = _alt_path(
            adj_minus, e["ku_id"], e["prerequisite_ku_id"], all_hard=True
        )
        if via_any or via_hard:
            redundant.append(
                {
                    "ku_id": e["ku_id"],
                    "prerequisite_ku_id": e["prerequisite_ku_id"],
                    "strength": e.get("strength", "hard"),
                    "via_any_path": via_any,
                    "via_all_hard_path": via_hard,
                }
            )

    roots = sorted(ku_ids - has_prereq)
    roots_missing_reason = [r for r in roots if not root_reasons.get(r)]
    errors = {
        "duplicates": duplicates,
        "self_loops": self_loops,
        "dangling": dangling,
        "cycles": cycles,
        "grade_violations": grade_violations,
    }
    return {
        "ok": not any(errors.values()),
        "ku_count": len(ku_ids),
        "edge_count": len(edges),
        "clean_edge_count": len(clean_edges),
        "errors": errors,
        "warnings": {
            "roots": roots,
            "roots_missing_reason": roots_missing_reason,
            "transitive_redundant": redundant,
        },
        "summary": {
            "duplicate_pairs": len(duplicates),
            "self_loops": len(self_loops),
            "dangling": len(dangling),
            "cycles": len(cycles),
            "grade_violations": len(grade_violations),
            "roots": len(roots),
            "roots_missing_reason": len(roots_missing_reason),
            "transitive_redundant": len(redundant),
        },
    }


# ── alias 匹配 ────────────────────────────────────────────────────────────
_PUNCT_RE = re.compile(r"[\s、，。．·:：;；,.\-—－~～()（）《》<>\"'“”‘’_/\[\]【】]+")


def normalize_name(name: str) -> str:
    """名称归一（NFKC＋去标点空白），仅作包含候选与建议评分用，不作精确口径。"""
    return _PUNCT_RE.sub("", unicodedata.normalize("NFKC", name or "")).lower()


@dataclass
class AliasBuild:
    rows: list[dict] = field(default_factory=list)
    containment_pool: list[dict] = field(default_factory=list)
    multi_unresolved: list[dict] = field(default_factory=list)
    none_ids: list[str] = field(default_factory=list)


def build_aliases(legacy_rows: list[dict], canon: CanonicalSet) -> AliasBuild:
    """legacy 行 → alias 自动层＋待审池（口径见 P1 报告 §5.2 五步中的 2/3 步）。"""
    out = AliasBuild()
    name_index = canon.name_index()
    canon_norm = {uid: normalize_name(u.name) for uid, u in canon.units.items()}

    for row in legacy_rows:
        legacy_id = row["legacy_id"]
        name = row["name"]
        base = {"legacy_id": legacy_id, "legacy_source": row["legacy_source"]}
        cands = name_index.get(name, [])
        if len(cands) == 1:
            out.rows.append(
                {
                    **base,
                    "canonical_id": cands[0],
                    "match_method": "exact_name",
                    "confidence": "high",
                    "group_id": None,
                    "status": "auto",
                    "note": "名称精确唯一命中规范集",
                }
            )
            continue
        if len(cands) > 1:
            by_grade = [
                c
                for c in cands
                if row.get("grade_num") is not None
                and canon.units[c].grade_num == row.get("grade_num")
            ]
            if len(by_grade) == 1:
                out.rows.append(
                    {
                        **base,
                        "canonical_id": by_grade[0],
                        "match_method": "exact_name_disambiguated",
                        "confidence": "medium",
                        "group_id": None,
                        "status": "auto",
                        "note": f"同名多义，按年级 {row.get('grade_num')} 定夺",
                    }
                )
            else:
                out.multi_unresolved.append({**base, "name": name, "candidates": cands})
            continue
        nname = normalize_name(name)
        pool = []
        if nname:
            for uid, cn in canon_norm.items():
                if cn and (nname in cn or cn in nname):
                    pool.append({"id": uid, "name": canon.units[uid].name})
        if pool:
            out.containment_pool.append({**base, "name": name, "candidates": pool})
        else:
            out.none_ids.append(legacy_id)
    return out


def _digits_of(s: str) -> tuple[str, ...]:
    """提取数字序列；先把区间符（～/-）转空格，避免「1～5」被并成「15」。"""
    s2 = re.sub(r"[～~\-—－/]", " ", unicodedata.normalize("NFKC", s or ""))
    return tuple(re.findall(r"\d+", s2))


def _lcs_len(a: str, b: str) -> int:
    """最长公共子串长度（名称都很短，DP 足够）。"""
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def _bigram_dice(a: str, b: str) -> float:
    def bg(s: str) -> set[str]:
        return {s[i : i + 2] for i in range(len(s) - 1)} or {s}

    x, y = bg(a), bg(b)
    if not x or not y:
        return 0.0
    return 2 * len(x & y) / (len(x) + len(y))


_NEGATION_PAIRS = (("不进位", "进位"), ("不退位", "退位"))


def _suggest_score(probe_raw: str, nprobe: str, canon_raw: str, cn: str) -> float:
    """建议评分：精确相等＞数字序列一致＞包含关系＞最长公共子串＞bigram。

    否定形惩罚：旧名含「不进位」而候选只有「进位」（反之亦然）时重罚，
    避免把「20以内不进位加法」误荐到进位知识点。
    """
    if not nprobe or not cn:
        return 0.0
    if cn == nprobe:
        return 1000.0
    score = 0.0
    d_probe, d_canon = _digits_of(probe_raw), _digits_of(canon_raw)
    if d_probe and d_probe == d_canon:
        score += 400.0
    if nprobe in cn or cn in nprobe:
        score += 300.0
    score += min(_lcs_len(nprobe, cn), 8) * 40.0
    score += _bigram_dice(nprobe, cn) * 50.0
    for neg, pos in _NEGATION_PAIRS:
        if (neg in nprobe and pos in cn and neg not in cn) or (
            neg in cn and pos in nprobe and neg not in nprobe
        ):
            score -= 600.0
    return score


def suggest_must_keep(must_keep: list[dict], canon: CanonicalSet) -> list[dict]:
    """必保集建议映射：按 _suggest_score 取最佳候选，附一句依据。

    must_keep 元素：{legacy_id, name（可空）, hint（name 缺失时按 id 语义给的
    线索名，可空）}。评分低于 60 视为无建议。结果只进报表待人工确认，
    不落 approved。
    """
    results: list[dict] = []
    for item in must_keep:
        probe = item.get("name") or item.get("hint") or ""
        nprobe = normalize_name(probe)
        scored: list[tuple[float, str]] = []
        for uid, u in canon.units.items():
            score = _suggest_score(probe, nprobe, u.name, normalize_name(u.name))
            if score >= 60.0:
                scored.append((score, uid))
        scored.sort(key=lambda t: (-t[0], t[1]))
        if not scored:
            results.append(
                {
                    "legacy_id": item["legacy_id"],
                    "legacy_name": item.get("name"),
                    "suggested_canonical_id": None,
                    "suggested_canonical_name": None,
                    "suggested_score": None,
                    "runner_up": None,
                    "basis": "归一名与规范集无足够相似候选，无法自动建议，须人工语义裁决",
                }
            )
            continue
        best_score, best_id = scored[0]
        unit = canon.units[best_id]
        runner = None
        for r_score, r_id in scored[1:]:
            ru = canon.units[r_id]
            if ru.name == unit.name:
                continue  # 同名异册不算次选（属同名多义，另行标注）
            runner = {
                "canonical_id": r_id,
                "canonical_name": ru.name,
                "score": round(r_score, 1),
            }
            break
        weak = best_score < 150.0 or (
            runner is not None and best_score - runner["score"] < 0.15 * best_score
        )
        if item.get("name"):
            core = (
                f"旧名「{item['name']}」与规范名「{unit.name}」归一相似度最高"
                f"（评分 {best_score:.0f}；{unit.textbook_id}，年级 {unit.grade_num}）"
            )
        else:
            core = (
                f"该 id 不在 KU 表中，按 id 语义线索「{probe}」匹配到规范名"
                f"「{unit.name}」（评分 {best_score:.0f}；{unit.textbook_id}）；置信低"
            )
        if runner is not None:
            core += (
                f"；次选「{runner['canonical_name']}」（评分 {runner['score']:.0f}）"
            )
        basis = ("【弱建议，须人工裁决】" if weak else "") + core + "，建议 1:1 映射待确认"
        results.append(
            {
                "legacy_id": item["legacy_id"],
                "legacy_name": item.get("name"),
                "suggested_canonical_id": unit.id,
                "suggested_canonical_name": unit.name,
                "suggested_score": round(best_score, 1),
                "runner_up": runner,
                "basis": basis,
            }
        )
    return results
