"""沪教版 v5 点并入边脚本（pansgo 上游 v5，HEAD 6e29635）。

Soffy 2026-12-09 批准：13 个沪教版小学点＋25 条边并入 Mneme 规范集。
本脚本只写其中可干净映射的 16 条边，source='pansgo_v5'、
review_status='approved'（批准依据即上述决定；未写 approved 的边
不在此列）。

映射口径：新点用本轮新建的 HUJIAO KU id；已有点按内容在规范集内
逐一核对到单一 RENJIAO KU id（ku_alias 仅有 5 个 cnm_p 映射且无一
覆盖本批先修点，故逐点语义核对，见下表）。下述 9 条边因先修点在
规范集内无单一对应 KU 而未写入——不编造 id，等 Soffy 裁决
（1:N 扇出／新建节级规范点／放弃）：

  BLOCKED（未写入）：
  - cnm_p040 <- cnm_p291：cnm_p040「认识厘米及用厘米量」对应
    认识厘米（cm）＋用厘米量物体长度两个规范点。
  - cnm_p287 <- cnm_p028：cnm_p028「数数、数的组成」对应
    数数：数到100＋数的组成：几十几的组成两个规范点。
  - cnm_p291 <- cnm_p009：cnm_p009「10以内数的比较」对应
    比大小（5以内）＋比大小（6～9）两个规范点。
  - cnm_p293 <- cnm_p033：cnm_p033「笔算加法」在 G1 无单一规范点，
    内容分在两位数加一位数／两位数（进位／不进位）等多个微点。
  - cnm_p293 <- cnm_p034：cnm_p034「笔算减法」同上。
  - cnm_p294 <- cnm_p111：cnm_p111「常见数量关系」对应
    单价、数量与总价的关系＋速度、时间与路程的关系两个规范点。
  - cnm_p295 <- cnm_p096：cnm_p096「亿以内数的认识」对应
    亿以内数的读法＋亿以内数的写法＋数位顺序表＋十进制计数法。
  - cnm_p297 <- cnm_p034：同 cnm_p034。
  - cnm_p298 <- cnm_p268：cnm_p268「解决连续两问的问题」在 G2
    无对应规范点（G2 下两步乘除应用题是倍数结构，G3 两步问题跨年级）。

幂等：ON CONFLICT (ku_id, prerequisite_ku_id) DO NOTHING，重复跑
新插入 0。默认 dry-run 只对账；--apply 才写库，且目标库名必须是
mneme_test（同缺口边脚本护栏）。写库前校验两端 id 都在规范集内。

  python scripts/insert_prereq_hujiao_v5_edges.py [--report-file out.json]
  python scripts/insert_prereq_hujiao_v5_edges.py --apply [--report-file out.json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# (dependent ku_id, prerequisite ku_id, strength, reason)
EDGES: list[tuple[str, str, str, str]] = [
    (
        "RENJIAO-G2-MATH-X-ku-认读钟表上的时间",
        "HUJIAO-G2-MATH-X-ku-读钟面上的时刻",
        "hard",
        "学习「认识时间」需要先掌握「读钟面上的时刻」。",
    ),
    (
        "RENJIAO-G5-MATH-X-ku-因数和倍数的定义",
        "HUJIAO-G5-MATH-S-ku-自然数",
        "hard",
        "学习「因数和倍数」需要先掌握「自然数」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-整时-半时",
        "RENJIAO-G1-MATH-S-ku-11-20各数的认识",
        "hard",
        "学习「整时、半时」需要先掌握「11～20各数的认识」。",
    ),
    (
        "HUJIAO-G2-MATH-X-ku-读钟面上的时刻",
        "HUJIAO-G1-MATH-X-ku-整时-半时",
        "hard",
        "学习「读钟面上的时刻」需要先掌握「整时、半时」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-数墙",
        "RENJIAO-G1-MATH-X-ku-十几减5-4-3-2的计算方法",
        "hard",
        "学习「数墙」需要先掌握「十几减5、4、3、2」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-数墙",
        "RENJIAO-G1-MATH-S-ku-5-4-3-2加几-利用交换律",
        "hard",
        "学习「数墙」需要先掌握「5、4、3、2加几」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-组算式",
        "RENJIAO-G1-MATH-X-ku-十几减5-4-3-2的计算方法",
        "hard",
        "学习「组算式」需要先掌握「十几减5、4、3、2」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-组算式",
        "RENJIAO-G1-MATH-S-ku-5-4-3-2加几-利用交换律",
        "hard",
        "学习「组算式」需要先掌握「5、4、3、2加几」。",
    ),
    (
        "HUJIAO-G1-MATH-S-ku-20以内加减法表的整理",
        "RENJIAO-G1-MATH-S-ku-5-4-3-2加几-利用交换律",
        "hard",
        "学习「20以内加减法表的整理」需要先掌握「5、4、3、2加几」。",
    ),
    (
        "HUJIAO-G1-MATH-S-ku-20以内加减法表的整理",
        "RENJIAO-G1-MATH-S-ku-用加法解决实际问题-求原来有多少",
        "hard",
        "学习「20以内加减法表的整理」需要先掌握「逆向用加法解决问题」。",
    ),
    (
        "HUJIAO-G1-MATH-S-ku-20以内数的顺序",
        "RENJIAO-G1-MATH-S-ku-11-20各数的认识",
        "hard",
        "学习「20以内数的顺序」需要先掌握「11～20各数的认识」。",
    ),
    (
        "HUJIAO-G5-MATH-S-ku-自然数",
        "RENJIAO-G1-MATH-S-ku-0的认识和加-减法",
        "hard",
        "学习「自然数」需要先掌握「0的认识」。",
    ),
    (
        "HUJIAO-G1-MATH-S-ku-20以内进位加法综合运用",
        "RENJIAO-G1-MATH-S-ku-5-4-3-2加几-利用交换律",
        "hard",
        "学习「20 以内进位加法综合运用」需要先掌握「5、4、3、2加几」。",
    ),
    (
        "HUJIAO-G1-MATH-S-ku-20以内进位加法综合运用",
        "RENJIAO-G1-MATH-S-ku-用加法解决实际问题-求原来有多少",
        "hard",
        "学习「20 以内进位加法综合运用」需要先掌握「逆向用加法解决问题」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-100以内加-减法综合运用",
        "RENJIAO-G1-MATH-X-ku-比多比少问题",
        "hard",
        "学习「100 以内加、减法综合运用」需要先掌握「求比一个数多（少）几的数」。",
    ),
    (
        "HUJIAO-G2-MATH-S-ku-表内乘-除法综合运用",
        "RENJIAO-G2-MATH-S-ku-用7-9的乘法口诀求商",
        "hard",
        "学习「表内乘、除法综合运用」需要先掌握「用7～9的乘法口诀求商」。",
    ),
]

# 上游 25 条中未写入的 9 条（dependent pansgo id, prerequisite pansgo id）
BLOCKED: list[tuple[str, str]] = [
    ("cnm_p040", "cnm_p291"),
    ("cnm_p287", "cnm_p028"),
    ("cnm_p291", "cnm_p009"),
    ("cnm_p293", "cnm_p033"),
    ("cnm_p293", "cnm_p034"),
    ("cnm_p294", "cnm_p111"),
    ("cnm_p295", "cnm_p096"),
    ("cnm_p297", "cnm_p034"),
    ("cnm_p298", "cnm_p268"),
]


def _assert_test_db(database_url: str) -> str:
    url = database_url.replace("+asyncpg", "+psycopg2")
    dbname = url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    if dbname != "mneme_test":
        raise SystemExit(f"拒绝写入：--apply 只允许目标库 mneme_test，得到 {dbname!r}")
    return url


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-file", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument(
        "--database-url",
        default=os.environ.get("TEST_DATABASE_URL")
        or os.environ.get("DATABASE_URL", ""),
    )
    args = ap.parse_args()

    pairs = [(ku, pre) for ku, pre, _, _ in EDGES]
    assert len(pairs) == len(set(pairs)), "边内部有重复对"
    assert not (set(pairs) & {(k, p) for k, p in BLOCKED}), "写入表含 blocked 边"
    assert len(EDGES) + len(BLOCKED) == 25, "上游 25 条对不上（16 写入＋9 blocked）"
    assert all(s == "hard" for _, _, s, _ in EDGES), "本批 16 条全为 hard"

    # 两端 id 必须都在规范集内（防编造 id 落库）
    from services.prereq_workbench import load_canonical_set

    canon = load_canonical_set("data/ku_packages")
    missing = [
        (ku, pre)
        for ku, pre, _, _ in EDGES
        if ku not in canon.units or pre not in canon.units
    ]
    if missing:
        raise SystemExit(f"端点不在规范集内，拒绝写入：{missing}")
    print(f"规范集 KU {len(canon.units)}，待写边 {len(EDGES)}，blocked {len(BLOCKED)}")

    url = _assert_test_db(args.database_url) if args.database_url else ""
    report: dict = {"edges_proposed": len(EDGES), "blocked": len(BLOCKED)}
    if not url:
        if args.apply:
            raise SystemExit("未提供 --database-url / TEST_DATABASE_URL")
        print("未给库 URL，仅做自检（无对账）")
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
        new_edges = [e for e in EDGES if (e[0], e[1]) not in existing]
        report["already_in_db"] = len(EDGES) - len(new_edges)
        report["to_insert"] = len(new_edges)
        print(f"库内已有 {report['already_in_db']} 条，待新增 {len(new_edges)} 条")
        if args.apply:
            inserted = 0
            with engine.begin() as conn:
                for ku, pre, strength, reason in new_edges:
                    r = conn.execute(
                        text(
                            "INSERT INTO prereq_edge "
                            "(ku_id, prerequisite_ku_id, strength, reason,"
                            " source, review_status) "
                            "VALUES (:ku, :pre, :strength, :reason,"
                            " 'pansgo_v5', 'approved') "
                            "ON CONFLICT (ku_id, prerequisite_ku_id)"
                            " DO NOTHING"
                        ),
                        {
                            "ku": ku,
                            "pre": pre,
                            "strength": strength,
                            "reason": reason,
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
