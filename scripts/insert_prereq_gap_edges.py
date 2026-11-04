"""P2 缺口补边提案入边脚本（Step 1 补点后重建 32 条缺口边中的可建边）。

与 P2 各批入边脚本同一逻辑：只把 classification='edge' 的提案写入
prereq_edge，source='ai_generated'、review_status='draft'（方案 §8：
AI 草案须经 Soffy 全审后才可置 approved，本脚本永不写 approved）。

幂等：ON CONFLICT (ku_id, prerequisite_ku_id) DO NOTHING，重复跑
新插入 0。默认 dry-run 只对账（与库内现有边比对、报告将新增/已存在
条数）；--apply 才写库，且目标库名必须是 mneme_test（同导入器护栏）。

本轮范围：30 条（32 条缺口条目减 2 条未建边：G9-S 正多边形边长计算
边本次不建、求根公式边已有 approved 的 E21 边覆盖不重建）。

  python scripts/insert_prereq_gap_edges.py --proposals-file <json>
  python scripts/insert_prereq_gap_edges.py --proposals-file <json> --apply
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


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
    ap.add_argument("--proposals-file", required=True)
    ap.add_argument("--report-file", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument(
        "--database-url",
        default=os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
    )
    args = ap.parse_args()

    records = json.loads(Path(args.proposals_file).read_text(encoding="utf-8"))
    edges: list[dict] = []
    n_root = n_gap = 0
    for rec in records:
        cls = rec.get("classification", "edge")
        if cls == "root":
            n_root += 1
            continue
        if cls == "gap":
            n_gap += 1
            continue
        for p in rec["proposals"]:
            if p["prerequisite_ku_id"] == rec["ku_id"]:
                raise SystemExit(f"自环提案：{rec['ku_id']}")
            edges.append(
                {
                    "ku_id": rec["ku_id"],
                    "prerequisite_ku_id": p["prerequisite_ku_id"],
                    "strength": p["strength"],
                    "reason": p["reason"],
                }
            )

    pairs = [(e["ku_id"], e["prerequisite_ku_id"]) for e in edges]
    assert len(pairs) == len(set(pairs)), "提案边内部有重复对"

    print(
        f"条目 {len(records)}（根点 {n_root}、缺口 {n_gap}），"
        f"提案边 {len(edges)}"
    )

    url = _assert_test_db(args.database_url) if args.database_url else ""
    report: dict = {"entries": len(records), "edges_proposed": len(edges)}
    if not url:
        if args.apply:
            raise SystemExit("未提供 --database-url / TEST_DATABASE_URL")
        print("未给库 URL，仅做提案自检（无对账）")
    else:
        from sqlalchemy import create_engine, text

        engine = create_engine(url)
        with engine.connect() as conn:
            existing = {
                (r.ku_id, r.prerequisite_ku_id)
                for r in conn.execute(
                    text("SELECT ku_id, prerequisite_ku_id FROM prereq_edge")
                )
            }
        new_edges = [
            e for e in edges
            if (e["ku_id"], e["prerequisite_ku_id"]) not in existing
        ]
        report["already_in_db"] = len(edges) - len(new_edges)
        report["to_insert"] = len(new_edges)
        print(
            f"库内已有 {report['already_in_db']} 条（与存量一致，不重复入），"
            f"待新增 {len(new_edges)} 条"
        )
        if args.apply:
            inserted = 0
            with engine.begin() as conn:
                for e in new_edges:
                    r = conn.execute(
                        text(
                            "INSERT INTO prereq_edge "
                            "(ku_id, prerequisite_ku_id, strength, reason,"
                            " source, review_status) "
                            "VALUES (:ku, :pre, :strength, :reason,"
                            " 'ai_generated', 'draft') "
                            "ON CONFLICT (ku_id, prerequisite_ku_id)"
                            " DO NOTHING"
                        ),
                        {
                            "ku": e["ku_id"],
                            "pre": e["prerequisite_ku_id"],
                            "strength": e["strength"],
                            "reason": e["reason"],
                        },
                    )
                    inserted += r.rowcount or 0
            report["applied_inserted"] = inserted
            print(f"--apply 完成：新插入 {inserted} 行（目标库 mneme_test）")

    if args.report_file:
        Path(args.report_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report_file).write_text(
            json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"报表已写 {args.report_file}")


if __name__ == "__main__":
    sys.exit(main())
