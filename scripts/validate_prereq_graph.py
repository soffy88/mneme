"""先修图校验器 CLI（P1 边工作台，干净室自写）。

输入边集来源三选一：
- packages（默认）：规范集包文件经草案解析得到的 draft 边集
- json：--edges-json 指定 [{ku_id, prerequisite_ku_id, strength}] 文件
- db：--database-url 读 prereq_edge 表（只读，不写任何库）

KU 集与年级一律取规范集包文件（定版口径）。检查项：无环（打印环路）、
无自环、无重边、边两端都在规范集内、先修年级不高于后继、根点清单
（无先修的 KU；--root-reasons-json 给 {ku_id: reason} 时另列缺说明者）、
传递冗余（列出可被其他路径推出的直接边，区分任意路径／全 hard 路径）。

  python scripts/validate_prereq_graph.py [--report-file out.json]
退出码：有硬错误（环/自环/重边/悬空/年级逆序）为 1，否则 0。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.prereq_workbench import (
    load_canonical_set,
    resolve_prereq_entries,
    validate_graph,
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packages-dir", default="data/ku_packages")
    ap.add_argument("--edges-source", choices=["packages", "json", "db"], default="packages")
    ap.add_argument("--edges-json", default=None)
    ap.add_argument("--database-url", default="")
    ap.add_argument("--root-reasons-json", default=None)
    ap.add_argument("--report-file", default=None)
    args = ap.parse_args()

    canon = load_canonical_set(args.packages_dir)
    grades = canon.grade_map()

    if args.edges_source == "packages":
        edges = resolve_prereq_entries(canon).edges
    elif args.edges_source == "json":
        edges = json.loads(Path(args.edges_json).read_text(encoding="utf-8"))
    else:
        from sqlalchemy import create_engine, text

        url = args.database_url.replace("+asyncpg", "+psycopg2")
        engine = create_engine(url)
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT ku_id, prerequisite_ku_id, strength FROM prereq_edge")
            ).mappings()
            edges = [dict(r) for r in rows]

    root_reasons = None
    if args.root_reasons_json:
        root_reasons = json.loads(
            Path(args.root_reasons_json).read_text(encoding="utf-8")
        )

    report = validate_graph(edges, grades, root_reasons)
    s = report["summary"]
    print(f"KU {report['ku_count']}，边 {report['edge_count']}（有效 {report['clean_edge_count']}）")
    print(
        "硬错误："
        f"重边 {s['duplicate_pairs']}，自环 {s['self_loops']}，悬空 {s['dangling']}，"
        f"环 {s['cycles']}，年级逆序 {s['grade_violations']}"
    )
    print(
        f"警告：根点 {s['roots']}（缺 root 说明 {s['roots_missing_reason']}），"
        f"传递冗余边 {s['transitive_redundant']}"
    )
    for cyc in report["errors"]["cycles"]:
        print("环路：" + " -> ".join(cyc))

    if args.report_file:
        Path(args.report_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report_file).write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"报表已写 {args.report_file}")
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
