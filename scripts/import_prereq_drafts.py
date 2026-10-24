"""先修边草案导入器（P1 边工作台）。

从规范集包文件（data/ku_packages 23 册数学包）读 KU 的 prerequisites
原始条目，按 services.prereq_workbench 的解析纪律分类：

- 合法 id（条目本身就是规范集 KU id）→ 入边
- 唯一名（在规范集内恰一个同名 KU）→ 入边
- 同名多义但在来源册内唯一 → 入边（source 仍为 existing，resolved_via
  记 book_disambiguated，报表中单列）
- 包内局部号 ku-NNN → 只出清单不入边（编号映射表未随包保留，语义不可验证）
- 同名完全歧义／不可解析／指向规范集外的 id 式条目 → 只出清单不入边

入边一律 strength='hard'（存量 prerequisites 语义即硬先修）、
source='existing'、review_status='draft'。

默认 dry-run 只出报表；--apply 才写库，且目标库名必须是 mneme_test
（本步纪律：不写生产库）。

  python scripts/import_prereq_drafts.py [--report-file out.json]
  python scripts/import_prereq_drafts.py --apply --database-url postgresql+asyncpg://.../mneme_test
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.prereq_workbench import load_canonical_set, resolve_prereq_entries


def _assert_test_db(database_url: str) -> str:
    url = database_url.replace("+asyncpg", "+psycopg2")
    dbname = url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    if dbname != "mneme_test":
        raise SystemExit(
            f"拒绝写入：--apply 只允许目标库 mneme_test，得到 {dbname!r}"
        )
    return url


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packages-dir", default="data/ku_packages")
    ap.add_argument("--report-file", default=None, help="报表 JSON 落盘路径")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument(
        "--database-url",
        default=os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
    )
    args = ap.parse_args()

    canon = load_canonical_set(args.packages_dir)
    res = resolve_prereq_entries(canon)

    report = {
        "canonical_ku_count": len(canon.units),
        "canonical_merges": canon.merges,
        "total_entries": res.total_entries,
        "counts": res.counts,
        "edges_emitted": len(res.edges),
        "duplicates_removed": res.duplicates_removed,
        "self_blocked": res.self_blocked,
        "listings": {
            "local_number": res.local_entries,
            "ambiguous_full": res.ambiguous_entries,
            "unresolvable": res.unresolvable_entries,
            "id_outside_domain": res.outside_entries,
        },
        "edges": res.edges,
    }

    print(f"规范集 KU: {len(canon.units)}（合并重复对 {len(canon.merges)} 组）")
    print(f"原始条目: {res.total_entries}，分类: {json.dumps(res.counts, ensure_ascii=False)}")
    print(
        f"入边草案: {len(res.edges)}，重复去掉 {res.duplicates_removed}，"
        f"自环拦截 {len(res.self_blocked)}"
    )

    if args.apply:
        url = _assert_test_db(args.database_url)
        from sqlalchemy import create_engine, text

        engine = create_engine(url)
        inserted = 0
        with engine.begin() as conn:
            for e in res.edges:
                r = conn.execute(
                    text(
                        "INSERT INTO prereq_edge "
                        "(ku_id, prerequisite_ku_id, strength, source, review_status) "
                        "VALUES (:ku, :pre, 'hard', 'existing', 'draft') "
                        "ON CONFLICT (ku_id, prerequisite_ku_id) DO NOTHING"
                    ),
                    {"ku": e["ku_id"], "pre": e["prerequisite_ku_id"]},
                )
                inserted += r.rowcount or 0
        print(f"--apply 完成：新插入 {inserted} 行（目标库 mneme_test）")
        report["applied_inserted"] = inserted

    if args.report_file:
        Path(args.report_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report_file).write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"报表已写 {args.report_file}")


if __name__ == "__main__":
    main()
