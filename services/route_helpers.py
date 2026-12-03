"""路由层共享小工具（无业务状态）。"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.models import KnowledgeUnit, Textbook


def grade_sort_key(grade: str) -> int:
    """年级字符串排序键：G7…G12 / 初一…高三。"""
    m = re.match(r"G(\d+)$", grade or "")
    if m:
        return int(m.group(1))
    for hs, n in [("高一", 10), ("高二", 11), ("高三", 12)]:
        if (grade or "").startswith(hs):
            return n
    for ms, n in [("初一", 7), ("初二", 8), ("初三", 9)]:
        if (grade or "").startswith(ms):
            return n
    return 99


def collect_ref_ids(payload: object, *keys: str) -> tuple[set[str], set[str]]:
    """从 ``assertions`` 式分段（``refs`` 条目）与顶层 ``ku_id`` 收集引用 id。

    返回 (ku_ids, textbook_ids)：只收集，不核验存在性；存在性由
    resolve_known_sets 对库解析，未入库的 id 自然缺席，门禁随之
    fail-closed。
    """
    ku_ids: set[str] = set()
    textbook_ids: set[str] = set()
    segments: list[object] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("ku_id"), str):
            ku_ids.add(payload["ku_id"])
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                segments.extend(value)

    def _collect_ref(ref: object) -> None:
        if not isinstance(ref, dict):
            return
        ref_id = ref.get("id")
        if not isinstance(ref_id, str) or not ref_id:
            return
        if ref.get("kind") == "ku":
            ku_ids.add(ref_id)
        elif ref.get("kind") == "textbook":
            textbook_ids.add(ref_id)

    for segment in segments:
        if not isinstance(segment, dict):
            continue
        if "kind" in segment and "id" in segment:
            _collect_ref(segment)
            continue
        refs = segment.get("refs")
        if not isinstance(refs, list):
            continue
        for ref in refs:
            _collect_ref(ref)
    return ku_ids, textbook_ids


async def resolve_known_sets(
    db: AsyncSession, ku_ids: set[str], textbook_ids: set[str]
) -> tuple[set[str], set[str]]:
    """把引用 id 对库解析为已知集；未入库的 id 不在返回集内。"""
    known_ku: set[str] = set()
    if ku_ids:
        known_ku = set(
            await db.scalars(
                select(KnowledgeUnit.id).where(KnowledgeUnit.id.in_(ku_ids))
            )
        )
    known_textbook: set[str] = set()
    if textbook_ids:
        known_textbook = set(
            await db.scalars(select(Textbook.id).where(Textbook.id.in_(textbook_ids)))
        )
    return known_ku, known_textbook


def is_int(value: Any) -> bool:
    """严格 int 判定（bool 不算 int）：门禁入参校验用。"""
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value: Any) -> bool:
    """严格数值判定（bool 不算数）。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)
