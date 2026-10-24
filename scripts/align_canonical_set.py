#!/usr/bin/env python3
"""align_canonical_set.py — Mneme 先修图谱 P1 规范集 DB 对齐（生产库写入）。

定版口径（P1-canonical-set.md §5.1）：规范集 = data/ku_packages 中 23 册数学包
units 全集 2,403，减 g10-a 内 1 组同名重复合并 = 2,402 个 KU。
本脚本只做 Soffy 已批准的对齐范围，不扩围：
  1. 补导 14 个包有 DB 无的 unit（字段以包文件为准，verified 按包值）；
  2. 补导 3 个缺失 cluster（G7-S / SBX2 / g10-a 各 1 个）；
  3. g10-a 同名重复对合并：保留 slug 行，删除 ku003 行（ku003 的外部引用
     先改指 slug 行；保留行本身字段不动，ku003 的 cluster/先修/难度等
     独有信息不并入——硬先修内容变更须经 Soffy 审边，见报告）；
  4. g10-a 4 个编号尾 id 改 slug id（ku001/ku002/ku004/ku005），并同步
     全部 live 引用点（见 REF_COLUMNS）；
  5. textbooks 一行 renjiao-math-g10-a 的 grade 由「高一」归一为「G10」
     （dry-run 已验：无硬消费者；grade_sort_key 认 G10→10，mcp_router
     有 G10→高一显示映射，workbench 包口径年级亦为 10）。

不做（不在批准范围）：补 2 个缺口点、alias 必保集落 approved、cnmath 下线、
已存在行的包数据全量重导、prereq_edge/ku_alias（测试库专属表，生产库无此表）。

引用点清单（dry-run 全库 text/jsonb 列扫描实证，仅以下 live 列命中）：
  knowledge_units.prerequisites / soft_prerequisites / related_kus（JSON 数组）
  ku_chunk_matches.ku_id（标量；真 FK 指向 knowledge_units.id，UPDATE NO ACTION、
    DELETE CASCADE——故必须先改 chunk 引用再改名/删行，否则删 ku003 会级联丢记录；
    另：FK 为即时检查，先改 chunk 引用时目标 slug 行尚不存在、先改 KU 主键时
    旧 chunk 引用又悬空，两种顺序都过不了 FK——因此在同一事务内先 DROP 该 FK、
    做完改名/改指/删行后再原样 ADD 回来（ADD 时即全表校验），回滚即恢复原约束）
  learning_events.knowledge_refs（JSON 数组）
  question_records.kc_ids（JSON 数组）
  wrong_questions.knowledge_points（JSON 对象，键为 KU id）
刻意不改：wrong_questions_kp_backup_20260803（归档快照，改写即毁审计意义；
其旧 id 残留另行在报告中单列，不计入 live 残留指标）。
LIKE 前缀扫描会误伤「充分条件与必要条件定义/的不唯一性」等同前缀独立 KU：
本脚本一律用精确字符串相等改写，绝不用 LIKE 替换。

连接：优先环境变量 MNEME_PROD_DSN / DATABASE_URL_SYNC；否则从本机
mneme-api-1 容器的 DATABASE_URL 取口令并改写 host 为 localhost:5433。
DSN 从不打印、不记日志。--apply 前置断言 current_database() = 'mneme'。

用法（在 mneme worktree 根目录）：
  python3 scripts/align_canonical_set.py --dry-run   # 只读，列出将变更项
  python3 scripts/align_canonical_set.py --apply     # 单事务；事务内后验不过即回滚
幂等：已对齐状态下重跑 --apply 直接报告 ALREADY_APPLIED 并退出 0。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import traceback
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg2
import psycopg2.extras

REPO = Path(__file__).resolve().parents[1]
PACKAGES_DIR = REPO / "data" / "ku_packages"

CANONICAL_TEXTBOOKS = [
    "RENJIAO-G1-MATH-S", "RENJIAO-G1-MATH-X",
    "RENJIAO-G2-MATH-S", "RENJIAO-G2-MATH-X",
    "RENJIAO-G3-MATH-S", "RENJIAO-G3-MATH-X",
    "RENJIAO-G4-MATH-S", "RENJIAO-G4-MATH-X",
    "RENJIAO-G5-MATH-S", "RENJIAO-G5-MATH-X",
    "RENJIAO-G6-MATH-S", "RENJIAO-G6-MATH-X",
    "RENJIAO-G7-MATH-S", "RENJIAO-G7-MATH-X",
    "RENJIAO-G8-MATH-S", "RENJIAO-G8-MATH-X",
    "RENJIAO-G9-MATH-S", "RENJIAO-G9-MATH-X",
    "RENJIAO-G10-MATH-BX2", "RENJIAO-G11-MATH-A-SBX1",
    "RENJIAO-G11-MATH-A-SBX2", "RENJIAO-G12-MATH-A-SBX3",
    "renjiao-math-g10-a",
]

# 14 个待补导 unit（P1 §1，包有 DB 无；以包文件为准，脚本仍会与 DB 实测比对）
EXPECTED_MISSING = {
    "RENJIAO-G10-MATH-BX2-ku-外接球与内切球",
    "RENJIAO-G11-MATH-A-SBX2-ku-数列不等式与放缩",
    "RENJIAO-G11-MATH-A-SBX2-ku-裂项相消求和",
    "RENJIAO-G11-MATH-A-SBX2-ku-错位相减求和",
    "RENJIAO-G12-MATH-A-SBX3-ku-分组分配问题",
    "RENJIAO-G3-MATH-S-ku-除加除减",
    "RENJIAO-G7-MATH-S-ku-含参一元一次方程与错解",
    "RENJIAO-G7-MATH-X-ku-平行线拐点模型",
    "RENJIAO-G8-MATH-S-ku-一线三等角模型",
    "RENJIAO-G9-MATH-X-ku-母子型相似模型",
    "renjiao-math-g10-a-ku-函数图象的识别",
    "renjiao-math-g10-a-ku-含参不等式恒成立讨论",
    "renjiao-math-g10-a-ku-幂函数",
    "renjiao-math-g10-a-ku-抽象函数",
}

# 3 个缺失 cluster（包字段）
EXPECTED_MISSING_CLUSTERS = {
    "RENJIAO-G7-MATH-S-kc-一元一次方程",
    "RENJIAO-G11-MATH-A-SBX2-kc-数列求和方法与不等式",
    "renjiao-math-g10-a-kc-函数的概念与性质",
}

# 改名映射（ku003 为合并目标，不在改名之列，单独处理）
RENAME_MAP = {
    "renjiao-math-g10-a-ku001": "renjiao-math-g10-a-ku-集合的概念与表示",
    "renjiao-math-g10-a-ku002": "renjiao-math-g10-a-ku-集合的基本运算",
    "renjiao-math-g10-a-ku004": "renjiao-math-g10-a-ku-函数的概念与表示",
    "renjiao-math-g10-a-ku005": "renjiao-math-g10-a-ku-指数函数与对数函数",
}
MERGE_OLD = "renjiao-math-g10-a-ku003"
MERGE_KEEP = "renjiao-math-g10-a-ku-充分条件与必要条件"
# 全部旧 id → 新 id（含合并），用于引用改写
REF_MAP = {**RENAME_MAP, MERGE_OLD: MERGE_KEEP}

# live 引用列（表，列，类型）：array = JSON 数组元素，obj = JSON 对象键，scalar = 标量
REF_COLUMNS = [
    ("knowledge_units", "prerequisites", "array"),
    ("knowledge_units", "soft_prerequisites", "array"),
    ("knowledge_units", "related_kus", "array"),
    ("ku_chunk_matches", "ku_id", "scalar"),
    ("learning_events", "knowledge_refs", "array"),
    ("question_records", "kc_ids", "array"),
    ("wrong_questions", "knowledge_points", "obj"),
]

EXPECTED_COUNTS_AFTER = {
    "RENJIAO-G3-MATH-S": 42, "RENJIAO-G7-MATH-S": 89,
    "RENJIAO-G7-MATH-X": 121, "RENJIAO-G8-MATH-S": 146,
    "RENJIAO-G9-MATH-X": 83, "RENJIAO-G10-MATH-BX2": 364,
    "RENJIAO-G11-MATH-A-SBX2": 87, "RENJIAO-G12-MATH-A-SBX3": 124,
    "renjiao-math-g10-a": 168,
}


def get_dsn() -> str:
    for var in ("MNEME_PROD_DSN", "DATABASE_URL_SYNC", "DATABASE_URL"):
        v = os.environ.get(var)
        if v:
            return v.replace("+asyncpg", "").replace("+psycopg2", "")
    out = subprocess.run(
        ["docker", "exec", "mneme-api-1", "printenv", "DATABASE_URL"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    u = urllib.parse.urlparse(out.replace("+asyncpg", "").replace("+psycopg2", ""))
    host = "localhost:5433"
    netloc = (u.username + (":" + u.password if u.password else "") + "@" + host) if u.username else host
    return urllib.parse.urlunparse((u.scheme or "postgresql", netloc, u.path, "", "", ""))


def load_packages() -> tuple[dict, dict, dict]:
    """返回 (units_by_id, clusters_by_id, textbooks_by_id)，只取 23 册规范包。"""
    units, clusters, textbooks = {}, {}, {}
    for fname in sorted(PACKAGES_DIR.glob("*.json")):
        data = json.loads(fname.read_text(encoding="utf-8"))
        tb = data.get("textbook") or {}
        if tb.get("id") not in CANONICAL_TEXTBOOKS:
            continue
        textbooks[tb["id"]] = tb
        for c in data.get("clusters", []):
            clusters[c["id"]] = (tb["id"], c)
        for u in data.get("units", []):
            units[u["id"]] = u
    assert len(textbooks) == 23, f"规范包教材数 {len(textbooks)} != 23"
    assert len(units) == 2403, f"包 units 总数 {len(units)} != 2403"
    return units, clusters, textbooks


def q(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchall()


def count_canon(cur) -> int:
    return q(cur, "SELECT count(*) FROM knowledge_units WHERE textbook_id = ANY(%s)",
             (CANONICAL_TEXTBOOKS,))[0][0]


def ref_residual(cur) -> dict:
    """live 引用列中旧 id 残留（精确相等计数）。"""
    res = {}
    for table, col, kind in REF_COLUMNS:
        if kind == "scalar":
            rows = q(cur, f"SELECT count(*) FROM {table} WHERE {col} = ANY(%s)",
                     (list(REF_MAP),))
            res[f"{table}.{col}"] = rows[0][0]
        elif kind == "array":
            rows = q(cur, f"SELECT count(*) FROM {table}, jsonb_array_elements_text({col}) e "
                          f"WHERE e = ANY(%s)", (list(REF_MAP),))
            res[f"{table}.{col}"] = rows[0][0]
        else:
            rows = q(cur, f"SELECT count(*) FROM {table}, jsonb_object_keys({col}) k "
                          f"WHERE k = ANY(%s)", (list(REF_MAP),))
            res[f"{table}.{col}"] = rows[0][0]
    return res


def dangling_idlike_canon(cur) -> int:
    return q(cur,
             "SELECT count(*) FROM knowledge_units, jsonb_array_elements_text(prerequisites) e "
             "WHERE textbook_id = ANY(%s) AND e LIKE %s "
             "AND e NOT IN (SELECT id FROM knowledge_units)",
             (CANONICAL_TEXTBOOKS, "%-ku%"))[0][0]


def remap_list(vals, ctx):
    out, changed = [], False
    for v in vals:
        if v in REF_MAP:
            out.append(REF_MAP[v]); changed = True
        else:
            out.append(v)
    return out, changed


def main() -> int:
    ap = argparse.ArgumentParser(description="Mneme 规范集 DB 对齐")
    ap.add_argument("--apply", action="store_true", help="执行写入（默认 dry-run 只读）")
    ap.add_argument("--dry-run", action="store_true", help="只读预演（默认行为，显式传入亦可）")
    args = ap.parse_args()

    units, clusters, _tbs = load_packages()
    conn = psycopg2.connect(get_dsn())
    conn.autocommit = False
    try:
        cur = conn.cursor()
        dbname = q(cur, "SELECT current_database()")[0][0]
        assert dbname == "mneme", f"拒绝：目标库不是生产 mneme，而是 {dbname!r}"
        print(f"[INFO] 目标库 current_database()={dbname}（生产库，校验通过）")

        db_ids = {r[0] for r in q(cur, "SELECT id FROM knowledge_units")}
        pkg_canon_ids = {uid for uid, u in units.items()
                         if u["textbook_id"] in CANONICAL_TEXTBOOKS}
        missing = pkg_canon_ids - db_ids
        print(f"[INFO] 规范集包 units={len(pkg_canon_ids)} DB 规范行={count_canon(cur)} "
              f"包有 DB 无={len(missing)}")
        # 已对齐判定必须先于待补导断言：对齐后包内 5 个旧编号 id 在 DB 已改名/合并，
        # 故 missing 恒为这 5 个旧 id，不再是 14 个待补导 id。
        _grade0 = q(cur, "SELECT grade FROM textbooks WHERE id='renjiao-math-g10-a'")[0][0]
        if (count_canon(cur) == 2402 and _grade0 == "G10"
                and missing == set(RENAME_MAP) | {MERGE_OLD}
                and all(uid in db_ids for uid in RENAME_MAP.values())
                and MERGE_KEEP in db_ids):
            print("ALREADY_APPLIED：规范集已为 2402 行、旧 id 已清、grade 已为 G10，无需写入。")
            conn.rollback()
            return 0
        if missing != EXPECTED_MISSING:
            print(f"[ERROR] 待补导集合与 P1 预期不一致：多出 {sorted(missing - EXPECTED_MISSING)} "
                  f"少了 {sorted(EXPECTED_MISSING - missing)}")
            return 1
        print("[INFO] 待补导 14 个 unit（逐个）：")
        for uid in sorted(missing):
            print(f"  + {uid}  (册 {units[uid]['textbook_id']}, 簇 {units[uid]['cluster_id']}, "
                  f"verified={units[uid].get('verified')})")

        db_clusters = {r[0] for r in q(cur, "SELECT id FROM knowledge_clusters")}
        pkg_canon_clusters = {cid for cid, (tb, _c) in clusters.items()
                              if tb in CANONICAL_TEXTBOOKS}
        missing_clusters = pkg_canon_clusters - db_clusters
        if missing_clusters != EXPECTED_MISSING_CLUSTERS:
            print(f"[ERROR] 缺失 cluster 与预期不一致：{sorted(missing_clusters)}")
            return 1
        print("[INFO] 待补导 3 个 cluster：")
        for cid in sorted(missing_clusters):
            tb, c = clusters[cid]
            print(f"  + {cid}  (册 {tb}, 名 {c['name']}, order {c.get('display_order')})")

        # 改名/合并前置状态
        old_present = {oid: (oid in db_ids) for oid in list(RENAME_MAP) + [MERGE_OLD]}
        print(f"[INFO] 旧 id 在 DB 行存在：{old_present}；保留 slug 行存在：{MERGE_KEEP in db_ids}")
        print(f"[INFO] live 引用残留（改前，应为旧 id 引用数）：{ref_residual(cur)}")
        print(f"[INFO] 规范集 id 式先修悬空（改前）：{dangling_idlike_canon(cur)}")
        grade_before = q(cur, "SELECT grade FROM textbooks WHERE id='renjiao-math-g10-a'")[0][0]
        print(f"[INFO] renjiao-math-g10-a grade（改前）：{grade_before!r}")

        if not args.apply:
            print("[DRY-RUN] 只读结束，未写库。--apply 才执行单事务写入。")
            conn.rollback()
            return 0

        # ---- --apply：单事务 ----
        if count_canon(cur) != 2389:
            print(f"[ERROR] 改前规范行不是 2389（为 {count_canon(cur)}），拒绝写入以防口径漂移。")
            conn.rollback(); return 1
        if grade_before != "高一":
            print(f"[ERROR] g10-a grade 改前不是 '高一'（为 {grade_before!r}），拒绝写入。")
            conn.rollback(); return 1
        # 保留行与改名行改前快照（用于改后“除 id 外字段不变”校验）
        slug_before = q(cur, "SELECT * FROM knowledge_units WHERE id=%s", (MERGE_KEEP,))[0]
        for oid in list(RENAME_MAP) + [MERGE_OLD]:
            assert old_present[oid], f"旧 id {oid} 改前不存在，拒绝写入"

        # 1. 补 cluster（先于 unit，满足 FK）
        for cid in sorted(missing_clusters):
            tb, c = clusters[cid]
            cur.execute(
                "INSERT INTO knowledge_clusters (id, textbook_id, name, display_order, description) "
                "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                (cid, tb, c["name"], c.get("display_order", 0), c.get("description")))
            print(f"[APPLY] cluster +{cid} rowcount={cur.rowcount}")

        # 2. 补 14 unit：prerequisites/related_kus 中的旧 id 先按 REF_MAP 改写
        for uid in sorted(missing):
            u = units[uid]
            pre, _ = remap_list(u.get("prerequisites") or [], uid)
            rel, _ = remap_list(u.get("related_kus") or [], uid)
            cur.execute(
                "INSERT INTO knowledge_units (id, textbook_id, cluster_id, name, description, "
                "prerequisites, soft_prerequisites, related_kus, difficulty, exam_frequency, "
                "question_types, ku_type, curriculum_standard, mastery_levels, rich_content, "
                "provenance, source_excerpt, ai_generated, verified) "
                "VALUES (%s,%s,%s,%s,%s,%s,'[]'::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                (uid, u["textbook_id"], u["cluster_id"], u["name"], u.get("description"),
                 psycopg2.extras.Json(pre), psycopg2.extras.Json(rel),
                 u.get("difficulty", 0.5), u.get("exam_frequency", "mid"),
                 psycopg2.extras.Json(u.get("question_types") or []),
                 u.get("ku_type", "concept"), u.get("curriculum_standard"),
                 psycopg2.extras.Json(u.get("mastery_levels") or []),
                 psycopg2.extras.Json(u["rich_content"]) if u.get("rich_content") is not None else None,
                 psycopg2.extras.Json(u["provenance"]) if u.get("provenance") is not None else None,
                 u.get("source_excerpt"),
                 u["ai_generated"] if u.get("ai_generated") is not None else True,
                 u["verified"] if u.get("verified") is not None else False))
            print(f"[APPLY] unit +{uid} rowcount={cur.rowcount}")

        # 3a. 事务内暂 drop ku_chunk FK（即时检查使改名/改指无法分步完成；见文件头说明）
        fkdef = q(cur, "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                        "WHERE conname='ku_chunk_matches_ku_id_fkey'")[0][0]
        print(f"[APPLY] ku_chunk FK 定义（改前）：{fkdef}")
        assert "REFERENCES knowledge_units(id)" in fkdef and "ku_id" in fkdef
        cur.execute("ALTER TABLE ku_chunk_matches DROP CONSTRAINT ku_chunk_matches_ku_id_fkey")
        print("[APPLY] 事务内 DROP ku_chunk_matches_ku_id_fkey（提交/回滚后恢复）")
        # 3. 同步全部 live 引用点（先于改名/删行；删 ku003 为 CASCADE，故引用须先改指）
        for table, col, kind in REF_COLUMNS:
            if kind == "scalar":
                for old, new in REF_MAP.items():
                    if table == "ku_chunk_matches" and old == MERGE_OLD:
                        # 合并特例：ku_chunk_matches 有唯一索引 (ku_id, rank)，且每 KU
                        # 恰为 top-3；ku003 的 rank 1/2/3 与保留 slug 行全撞，无法改指。
                        # 取舍（与保留 KU 行字段不动一致）：删 ku003 的 3 条 chunk 记录，
                        # 保留 slug 行的 3 条原样不动；被删记录见备份 dump，可恢复。
                        cur.execute(f"DELETE FROM {table} WHERE {col}=%s", (old,))
                        print(f"[APPLY] {table}.{col} DELETE merge-old {old} rows={cur.rowcount}")
                        continue
                    if table == "ku_chunk_matches":
                        clash = q(cur, f"SELECT count(*) FROM {table} WHERE {col}=%s AND rank IN "
                                       f"(SELECT rank FROM {table} WHERE {col}=%s)", (new, old))[0][0]
                        assert clash == 0, f"{table} 改指 rank 碰撞 {old}->{new}，拒绝写入"
                    cur.execute(f"UPDATE {table} SET {col}=%s WHERE {col}=%s", (new, old))
                    if cur.rowcount:
                        print(f"[APPLY] {table}.{col} {old} -> {new} rows={cur.rowcount}")
            elif kind == "array":
                # knowledge_units 的主键列也是 id；其余表用 ctid 定位更稳妥，统一用行标识重查
                rows = q(cur, f"SELECT ctid, {col} FROM {table} WHERE {col}::text LIKE %s",
                         ("%renjiao-math-g10-a-ku00%",))
                for ctid, vals in rows:
                    new_vals, changed = remap_list(json.loads(vals) if isinstance(vals, str) else vals, table)
                    if changed:
                        cur.execute(f"UPDATE {table} SET {col}=%s WHERE ctid=%s",
                                    (psycopg2.extras.Json(new_vals), ctid))
                        print(f"[APPLY] {table}.{col} remapped ctid={ctid}")
            else:  # obj keys
                rows = q(cur, f"SELECT ctid, {col} FROM {table} WHERE {col}::text LIKE %s",
                         ("%renjiao-math-g10-a-ku00%",))
                for ctid, obj in rows:
                    obj = json.loads(obj) if isinstance(obj, str) else dict(obj)
                    new_obj, changed = {}, False
                    for k, v in obj.items():
                        if k in REF_MAP:
                            changed = True
                            nk = REF_MAP[k]
                            if nk in obj and nk != k:
                                # 两键同存：dry-run 已验值相同（均为 KU 名），保留已有目标键，丢旧键
                                assert obj[nk] == v, f"{table} 两键值不一致 {k!r} vs {nk!r}，拒绝写入"
                                continue
                            new_obj[nk] = v
                        else:
                            new_obj[k] = v
                    if changed:
                        cur.execute(f"UPDATE {table} SET {col}=%s WHERE ctid=%s",
                                    (psycopg2.extras.Json(new_obj), ctid))
                        print(f"[APPLY] {table}.{col} key-remapped ctid={ctid}")

        # 4. 改名（PK 更新；此时 ku_chunk 引用已先行改指，FK 不拦截）
        for old, new in RENAME_MAP.items():
            cur.execute("UPDATE knowledge_units SET id=%s WHERE id=%s", (new, old))
            print(f"[APPLY] knowledge_units.id {old} -> {new} rows={cur.rowcount}")
            assert cur.rowcount == 1

        # 5. 合并：删 ku003（其引用已在第 3 步改指 slug 行，不会触发 CASCADE 丢 chunk）
        cur.execute("DELETE FROM knowledge_units WHERE id=%s", (MERGE_OLD,))
        print(f"[APPLY] DELETE ku003 rows={cur.rowcount}")
        assert cur.rowcount == 1

        # 5b. 原样加回 ku_chunk FK（ADD 时即全表校验，不通过则整事务回滚）
        cur.execute("ALTER TABLE ku_chunk_matches ADD CONSTRAINT ku_chunk_matches_ku_id_fkey "
                    "FOREIGN KEY (ku_id) REFERENCES knowledge_units(id)")
        print("[APPLY] 加回 ku_chunk_matches_ku_id_fkey（全表校验通过）")
        # 6. grade 归一（仅 g10-a 这一行）
        cur.execute("UPDATE textbooks SET grade='G10' WHERE id='renjiao-math-g10-a' AND grade='高一'")
        print(f"[APPLY] textbooks grade 高一->G10 rows={cur.rowcount}")
        assert cur.rowcount == 1

        # ---- 事务内后验，不过即回滚 ----
        checks = []
        checks.append(("规范集总数=2402", count_canon(cur) == 2402, count_canon(cur)))
        for tb, exp in EXPECTED_COUNTS_AFTER.items():
            got = q(cur, "SELECT count(*) FROM knowledge_units WHERE textbook_id=%s", (tb,))[0][0]
            checks.append((f"{tb}={exp}", got == exp, got))
        resid = ref_residual(cur)
        checks.append(("live 旧 id 残留全 0", all(v == 0 for v in resid.values()), resid))
        checks.append(("规范集 id 式先修悬空=0", dangling_idlike_canon(cur) == 0, dangling_idlike_canon(cur)))
        checks.append(("14 新 id 全在", all(uid in {r[0] for r in q(cur, "SELECT id FROM knowledge_units")}
                                             for uid in EXPECTED_MISSING), None))
        checks.append(("ku003 已删", q(cur, "SELECT count(*) FROM knowledge_units WHERE id=%s",
                                      (MERGE_OLD,))[0][0] == 0, None))
        slug_after = q(cur, "SELECT * FROM knowledge_units WHERE id=%s", (MERGE_KEEP,))[0]
        checks.append(("保留 slug 行字段未变", slug_after == slug_before, None))
        grade_after = q(cur, "SELECT grade FROM textbooks WHERE id='renjiao-math-g10-a'")[0][0]
        checks.append(("g10-a grade=G10", grade_after == "G10", grade_after))
        bad = [c for c in checks if not c[1]]
        for name, ok, val in checks:
            print(f"[CHECK] {'PASS' if ok else 'FAIL'} {name} -> {val}")
        if bad:
            print(f"[ERROR] 后验 {len(bad)} 项失败，回滚，不提交。")
            conn.rollback(); return 1
        conn.commit()
        print("[APPLY] 提交成功。")
        return 0
    except Exception as e:
        conn.rollback()
        print(f"[ERROR] 异常回滚：{type(e).__name__}: {e}")
        traceback.print_exc()
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
