"""沪教版 v5 点并入边脚本（pansgo 上游 v5，HEAD 6e29635）。

Soffy 2026-12-09 批准：13 个沪教版小学点＋25 条边并入 Mneme 规范集；
其中 16 条可干净映射（单点对单点）先行写入。2026-12-11 Soffy 再批
剩余 9 条走 1:N 扇出：上游节级点展开到它覆盖的既有微点，不新建
知识点、不建节级点、不丢边。本脚本现写全部 37 条边（16＋21 扇出），
source='pansgo_v5'、review_status='approved'、strength 全 hard。

9 条上游边扇出映射（dependent <- prerequisite，微点均取自规范集）：
  - cnm_p040 <- cnm_p291：扇出在 dependent 侧。cnm_p040「认识厘米
    及用厘米量」对应认识厘米（cm）＋用厘米量物体长度两个微点，
    两者先修均为 cnm_p291「长短、高矮的比较」新 HUJIAO 点。
  - cnm_p287 <- cnm_p028：cnm_p028「数数、数的组成」展开为
    数数：数到100＋数的组成：几十几的组成。
  - cnm_p291 <- cnm_p009：cnm_p009「10以内数的比较」展开为
    比大小（5以内）＋比大小（6～9）。
  - cnm_p293 <- cnm_p033：cnm_p033「笔算加法」在 G1 无单一规范点，
    展开为非口算层两位数加法微点：两位数加一位数（不进位／进位）、
    两位数加两位数（不进位）、两位数加整十数、两位数加减一位数
    （进位退位）、两位数加减两位数（进位退位）。
  - cnm_p293 <- cnm_p034：cnm_p034「笔算减法」同层展开。规范集内
    纯减法微点只有口算命名层，非口算层覆盖减法的只有两位数加减
    一位数（进位退位）＋两位数加减两位数（进位退位）两点（与
    cnm_p033 展开集重叠两点，落边去重后幻方共 6 条先修）。
  - cnm_p294 <- cnm_p111：cnm_p111「常见数量关系」展开为
    单价、数量与总价的关系＋速度、时间与路程的关系。
  - cnm_p295 <- cnm_p096：cnm_p096「亿以内数的认识」展开为
    亿以内数的读法＋亿以内数的写法＋数位顺序表＋十进制计数法
    （数位顺序表取 G4 同名点；另有「数位顺序表（个级、万级、
    亿级）」近重复点未取，内容等价）。
  - cnm_p297 <- cnm_p034：同 cnm_p034 展开集两点。
  - cnm_p298 <- cnm_p268：cnm_p268「解决连续两问的问题」在规范集
    无同名点。G3「用乘除法解决两步问题」跨年级会新增年级逆序，
    G2 下「两步乘除应用题」是倍数结构且学期晚于 dependent；
    取 G2 上「乘除法解决实际问题」（先求总数再平均分，前一问
    答案喂后一问，即连续两问结构）单点承接。

包文件侧同步：上述 21 条边已写入对应 dependent 的 prerequisites
（包源边 1,593 -> 1,614）；本脚本负责 mneme_test 的 prereq_edge。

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
    # ── 2026-12-11 批准的 9 条上游边 1:N 扇出（21 条落边）──
    # cnm_p040 <- cnm_p291（dependent 侧扇出）
    (
        "RENJIAO-G2-MATH-S-ku-认识厘米-cm",
        "HUJIAO-G1-MATH-X-ku-长短-高矮的比较",
        "hard",
        "学习「认识厘米」需要先掌握「长短、高矮的比较」。",
    ),
    (
        "RENJIAO-G2-MATH-S-ku-用厘米量物体长度",
        "HUJIAO-G1-MATH-X-ku-长短-高矮的比较",
        "hard",
        "学习「用厘米量物体长度」需要先掌握「长短、高矮的比较」。",
    ),
    # cnm_p287 <- cnm_p028
    (
        "HUJIAO-G2-MATH-X-ku-读钟面上的时刻",
        "RENJIAO-G1-MATH-X-ku-数数-数到100",
        "hard",
        "学习「读钟面上的时刻」需要先掌握「数数：数到100」。",
    ),
    (
        "HUJIAO-G2-MATH-X-ku-读钟面上的时刻",
        "RENJIAO-G1-MATH-X-ku-数的组成-几十几的组成",
        "hard",
        "学习「读钟面上的时刻」需要先掌握「数的组成：几十几的组成」。",
    ),
    # cnm_p291 <- cnm_p009
    (
        "HUJIAO-G1-MATH-X-ku-长短-高矮的比较",
        "RENJIAO-G1-MATH-S-ku-比大小-5以内",
        "hard",
        "学习「长短、高矮的比较」需要先掌握「比大小（5以内）」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-长短-高矮的比较",
        "RENJIAO-G1-MATH-S-ku-比大小-6-9",
        "hard",
        "学习「长短、高矮的比较」需要先掌握「比大小（6～9）」。",
    ),
    # cnm_p293 <- cnm_p033 ＋ cnm_p034（展开集重叠两点，去重后 6 条）
    (
        "HUJIAO-G2-MATH-S-ku-幻方",
        "RENJIAO-G1-MATH-X-ku-两位数加一位数-不进位",
        "hard",
        "学习「幻方」需要先掌握「两位数加一位数（不进位）」。",
    ),
    (
        "HUJIAO-G2-MATH-S-ku-幻方",
        "RENJIAO-G1-MATH-X-ku-两位数加一位数-进位",
        "hard",
        "学习「幻方」需要先掌握「两位数加一位数（进位）」。",
    ),
    (
        "HUJIAO-G2-MATH-S-ku-幻方",
        "RENJIAO-G1-MATH-X-ku-两位数加两位数-不进位",
        "hard",
        "学习「幻方」需要先掌握「两位数加两位数（不进位）」。",
    ),
    (
        "HUJIAO-G2-MATH-S-ku-幻方",
        "RENJIAO-G1-MATH-X-ku-两位数加整十数",
        "hard",
        "学习「幻方」需要先掌握「两位数加整十数」。",
    ),
    (
        "HUJIAO-G2-MATH-S-ku-幻方",
        "RENJIAO-G1-MATH-X-ku-两位数加减一位数-进位退位",
        "hard",
        "学习「幻方」需要先掌握「两位数加减一位数（进位退位）」。",
    ),
    (
        "HUJIAO-G2-MATH-S-ku-幻方",
        "RENJIAO-G1-MATH-X-ku-两位数加减两位数-进位退位",
        "hard",
        "学习「幻方」需要先掌握「两位数加减两位数（进位退位）」。",
    ),
    # cnm_p294 <- cnm_p111
    (
        "HUJIAO-G4-MATH-S-ku-树状算图与正推逆推",
        "RENJIAO-G4-MATH-S-ku-单价-数量与总价的关系",
        "hard",
        "学习「树状算图与正推逆推」需要先掌握「单价、数量与总价的关系」。",
    ),
    (
        "HUJIAO-G4-MATH-S-ku-树状算图与正推逆推",
        "RENJIAO-G4-MATH-S-ku-速度-时间与路程的关系",
        "hard",
        "学习「树状算图与正推逆推」需要先掌握「速度、时间与路程的关系」。",
    ),
    # cnm_p295 <- cnm_p096
    (
        "HUJIAO-G5-MATH-S-ku-自然数",
        "RENJIAO-G4-MATH-S-ku-亿以内数的读法",
        "hard",
        "学习「自然数」需要先掌握「亿以内数的读法」。",
    ),
    (
        "HUJIAO-G5-MATH-S-ku-自然数",
        "RENJIAO-G4-MATH-S-ku-亿以内数的写法",
        "hard",
        "学习「自然数」需要先掌握「亿以内数的写法」。",
    ),
    (
        "HUJIAO-G5-MATH-S-ku-自然数",
        "RENJIAO-G4-MATH-S-ku-数位顺序表",
        "hard",
        "学习「自然数」需要先掌握「数位顺序表」。",
    ),
    (
        "HUJIAO-G5-MATH-S-ku-自然数",
        "RENJIAO-G4-MATH-S-ku-十进制计数法",
        "hard",
        "学习「自然数」需要先掌握「十进制计数法」。",
    ),
    # cnm_p297 <- cnm_p034
    (
        "HUJIAO-G1-MATH-X-ku-100以内加-减法综合运用",
        "RENJIAO-G1-MATH-X-ku-两位数加减一位数-进位退位",
        "hard",
        "学习「100 以内加、减法综合运用」需要先掌握「两位数加减一位数（进位退位）」。",
    ),
    (
        "HUJIAO-G1-MATH-X-ku-100以内加-减法综合运用",
        "RENJIAO-G1-MATH-X-ku-两位数加减两位数-进位退位",
        "hard",
        "学习「100 以内加、减法综合运用」需要先掌握「两位数加减两位数（进位退位）」。",
    ),
    # cnm_p298 <- cnm_p268
    (
        "HUJIAO-G2-MATH-S-ku-表内乘-除法综合运用",
        "RENJIAO-G2-MATH-S-ku-乘除法解决实际问题",
        "hard",
        "学习「表内乘、除法综合运用」需要先掌握「乘除法解决实际问题」。",
    ),
]

# 2026-12-11 批准扇出的 9 条上游边（dependent pansgo id,
# prerequisite pansgo id）；已全部展开进 EDGES，无 blocked 残留。
FANOUT: list[tuple[str, str]] = [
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
    assert len(EDGES) == 37, "16 条直映射＋21 条扇出落边应为 37"
    assert len(FANOUT) == 9, "扇出上游边应为 9 条"
    assert all(s == "hard" for _, _, s, _ in EDGES), "本批 37 条全为 hard"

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
    print(f"规范集 KU {len(canon.units)}，待写边 {len(EDGES)}，扇出上游边 {len(FANOUT)}")

    url = _assert_test_db(args.database_url) if args.database_url else ""
    report: dict = {"edges_proposed": len(EDGES), "fanout_upstream": len(FANOUT)}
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
