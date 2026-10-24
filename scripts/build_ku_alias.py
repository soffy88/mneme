"""ku_alias 生成器（P1，dry-run 报表；--apply 只写 mneme_test 的 auto 层）。

按 P1 定版报告 §5.2 五步中的可自动部分：

1. 必保集先行：--mastery-file 给 kc_mastery 实际引用的 legacy id 清单，
   逐个产出建议映射＋一句依据，写入报表（status 建议 reviewed，本步不落
   approved、也不随 --apply 落库——必保集必须人工确认后另行落库）。
2. 精确层：名称精确唯一命中规范集 → exact_name / high / auto。
3. 同名多义：按 legacy 年级过滤候选后恰一 → exact_name_disambiguated /
   medium / auto；仍多义 → 进待审报表。
4. 包含候选层：只进待审池报表，不落库。
5. 其余：标 none 的退役清单只在报表计数，不落库。

legacy 数据来自生产库只读提取的 CSV（--legacy-file，列：
id,textbook_id,name,grade_raw），本脚本只消费其中的数学 ctsf
（textbook_id 形如 ctsf-g<年级>up/down）与 cnmath（id 以 cnmath: 开头）。

  python scripts/build_ku_alias.py --legacy-file legacy_kus.csv \
      --mastery-file mastery_refs.csv --report-file alias_report.json
  python scripts/build_ku_alias.py --legacy-file ... --apply \
      --database-url postgresql+asyncpg://.../mneme_test
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.prereq_workbench import (
    build_aliases,
    load_canonical_set,
    suggest_must_keep,
)

_CTSF_MATH_TB = re.compile(r"^ctsf-g(\d+)(?:up|down)$")
_CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _parse_grade(raw: str | None) -> int | None:
    """年级解析：数字／高一..高三／中文数字年级（「五年级」）都认。"""
    if not raw:
        return None
    s = str(raw)
    for cn, n in (("高一", 10), ("高二", 11), ("高三", 12)):
        if cn in s:
            return n
    m = re.search(r"\d+", s)
    if m:
        return int(m.group())
    m = re.search(r"([一二三四五六七八九])年级", s)
    return _CN_NUM[m.group(1)] if m else None
# kc_mastery 中不在 KU 表的必保 id，按 id 语义给的线索名（仅用于建议评分）
_MUST_KEEP_HINTS = {"cnmath:cnm_add_basic": "加法基础"}


def _load_legacy(csv_path: str) -> tuple[list[dict], dict[str, dict]]:
    rows: list[dict] = []
    by_id: dict[str, dict] = {}
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            m = _CTSF_MATH_TB.match(r["textbook_id"] or "")
            if m:
                row = {
                    "legacy_id": r["id"],
                    "legacy_source": "ctsf",
                    "name": r["name"],
                    "grade_num": int(m.group(1)),
                }
            elif r["id"].startswith("cnmath:"):
                grade = _parse_grade(r["grade_raw"])
                row = {
                    "legacy_id": r["id"],
                    "legacy_source": "cnmath",
                    "name": r["name"],
                    "grade_num": grade,
                }
            else:
                continue
            rows.append(row)
            by_id[row["legacy_id"]] = row
    return rows, by_id


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packages-dir", default="data/ku_packages")
    ap.add_argument("--legacy-file", required=True)
    ap.add_argument("--mastery-file", default=None)
    ap.add_argument("--report-file", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument(
        "--database-url",
        default=os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
    )
    args = ap.parse_args()

    canon = load_canonical_set(args.packages_dir)
    legacy_rows, legacy_by_id = _load_legacy(args.legacy_file)
    built = build_aliases(legacy_rows, canon)

    must_keep: list[dict] = []
    suggestions: list[dict] = []
    if args.mastery_file:
        with open(args.mastery_file, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                kid = r["knowledge_point"]
                src = legacy_by_id.get(kid)
                must_keep.append(
                    {
                        "legacy_id": kid,
                        "name": src["name"] if src else None,
                        "hint": _MUST_KEEP_HINTS.get(kid),
                        "mastery_rows": int(r["rows"]),
                    }
                )
        suggestions = suggest_must_keep(must_keep, canon)

    exact = [r for r in built.rows if r["match_method"] == "exact_name"]
    disamb = [r for r in built.rows if r["match_method"] == "exact_name_disambiguated"]
    report = {
        "legacy_rows": len(legacy_rows),
        "legacy_by_source": {
            s: sum(1 for r in legacy_rows if r["legacy_source"] == s)
            for s in ("ctsf", "cnmath")
        },
        "auto_rows": len(built.rows),
        "exact_name_rows": len(exact),
        "disambiguated_rows": len(disamb),
        "containment_pool_rows": len(built.containment_pool),
        "multi_unresolved_rows": len(built.multi_unresolved),
        "none_rows": len(built.none_ids),
        "rows": built.rows,
        "containment_pool": built.containment_pool,
        "multi_unresolved": built.multi_unresolved,
        "none_ids": built.none_ids,
        "must_keep_suggestions": suggestions,
    }
    print(f"legacy 行: {len(legacy_rows)}（{report['legacy_by_source']}）")
    print(
        f"auto 层: exact_name {len(exact)}＋定夺 {len(disamb)}＝{len(built.rows)}；"
        f"包含候选池 {len(built.containment_pool)}（不落库）；"
        f"同名多义未决 {len(built.multi_unresolved)}；none {len(built.none_ids)}"
    )
    for s in suggestions:
        print(
            f"必保 {s['legacy_id']} → {s['suggested_canonical_id']} "
            f"({s['suggested_canonical_name']})：{s['basis']}"
        )

    if args.apply:
        url = args.database_url.replace("+asyncpg", "+psycopg2")
        dbname = url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
        if dbname != "mneme_test":
            raise SystemExit(f"拒绝写入：--apply 只允许 mneme_test，得到 {dbname!r}")
        from sqlalchemy import create_engine, text

        engine = create_engine(url)
        inserted = 0
        with engine.begin() as conn:
            for r in built.rows:
                res = conn.execute(
                    text(
                        "INSERT INTO ku_alias "
                        "(legacy_id, legacy_source, canonical_id, match_method, "
                        "confidence, group_id, status, note) VALUES "
                        "(:lid, :src, :cid, :mm, :conf, :gid, 'auto', :note) "
                        "ON CONFLICT (legacy_id, canonical_id) DO NOTHING"
                    ),
                    {
                        "lid": r["legacy_id"],
                        "src": r["legacy_source"],
                        "cid": r["canonical_id"],
                        "mm": r["match_method"],
                        "conf": r["confidence"],
                        "gid": r["group_id"],
                        "note": r["note"],
                    },
                )
                inserted += res.rowcount or 0
        print(f"--apply 完成：ku_alias 新插入 {inserted} 行（mneme_test）")
        report["applied_inserted"] = inserted

    if args.report_file:
        Path(args.report_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report_file).write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"报表已写 {args.report_file}")


if __name__ == "__main__":
    main()
