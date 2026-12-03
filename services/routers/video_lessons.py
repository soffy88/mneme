"""视频课规格路由（DeepTutor 视频课循环的方法，干净重写）。

鉴权与可见性纪律照搬 services/routers/teaching_figures.py：admin 创建/
验证；学生仅见 verified；未验证规格对非 admin 一律 404；verified 恒由
服务端门禁设置，客户端传入的 verified 一律忽略。用户可见字符串走
services/i18n.py 的 t()。本路由只做规格的创建/验证/组装：不生成
媒体、不调 LLM、不做请求时 TTS。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from obase.admin_identity import is_admin
from obase.db import get_db
from services.auth_deps import get_current_user
from services.i18n import negotiate_language, t
from services.fact_table import verify_fact_table, verify_lesson_catalog
from services.interactive_page import verify_interactive_page
from services.models import KnowledgeUnit, User, VideoLessonSpec
from services.narration_source_ledger import verify_lesson_source_ledger
from services.physics_models import PHYSICS_MODEL_REGISTRY
from services.route_helpers import collect_ref_ids, resolve_known_sets
from services.video_lesson import (
    VideoLessonCheck,
    assemble_video_lesson,
    verify_video_lesson,
)

router = APIRouter(prefix="/v1/video-lessons", tags=["video-lessons"])


def _lang(accept_language: Optional[str], lang: Optional[str]) -> str:
    return negotiate_language(accept_language, lang)


def _view(row: VideoLessonSpec) -> dict[str, Any]:
    return {
        "id": row.id,
        "ku_id": row.ku_id,
        "spec": row.spec,
        "verified": bool(row.verified),
        "author_id": str(row.author_id),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def _known_ku_ids(db: AsyncSession) -> set[str]:
    return set(await db.scalars(select(KnowledgeUnit.id)))


def _gate_or_422(
    spec: dict, known: set[str], lg: str, require_ledger: bool = False
) -> None:
    """Shared gate: the ten video-lesson gates, plus the source-ledger
    gate when require_ledger is set. Only verify/assemble require the
    ledger: drafts may be created ledger-less, but nothing ledger-less
    may be verified or assembled into a production script."""
    check: VideoLessonCheck = verify_video_lesson(spec, known)
    issues = [issue.to_dict() for issue in check.issues]
    passed = check.passed
    if require_ledger:
        ledger_check = verify_lesson_source_ledger(spec)
        issues.extend(issue.to_dict() for issue in ledger_check.issues)
        passed = passed and ledger_check.passed
    if not passed:
        raise HTTPException(
            status_code=422,
            detail={
                "message": t("video_lesson.gate_failed", lg),
                "issues": issues,
            },
        )


def _single_scene_ledger_check(spec: Mapping[str, Any]) -> object:
    """Interactive-page / fact-table specs carry one shot of narration, not
    a lesson's ``scenes`` list, so verify_lesson_source_ledger cannot be
    handed the spec as-is (it would fail every page with missing_scenes,
    probe-verified). A page (or a fact table) is presented here as a
    one-scene lesson: the same ledger function enforces the same row and
    review rules, with shot 0 as the single factual shot. A valid ledger
    passes; a missing or weak ledger fails.
    """
    return verify_lesson_source_ledger(
        {"scenes": [{}], "source_ledger": spec.get("source_ledger")}
    )


def _fact_table_ledger_check(table: Mapping[str, Any]) -> dict[str, bool]:
    """f8 adapter: verify_fact_table only accepts True or a Mapping with
    ``passed`` True, so the LedgerCheck object is reduced to that shape."""
    check = _single_scene_ledger_check(table)
    return {"passed": bool(getattr(check, "passed", False))}


def _fact_source_refs(table: dict) -> set[str]:
    """Textbook ids cited by a fact table's A-facts (``source.ref``)."""
    refs: set[str] = set()
    facts = table.get("facts")
    if isinstance(facts, list):
        for fact in facts:
            if not isinstance(fact, dict):
                continue
            source = fact.get("source")
            if isinstance(source, dict) and source.get("kind") == "textbook":
                ref = source.get("ref")
                if isinstance(ref, str) and ref:
                    refs.add(ref)
    return refs


async def _visible_row(
    db: AsyncSession, spec_id: str, current_user: User, lg: str
) -> VideoLessonSpec:
    row = await db.get(VideoLessonSpec, spec_id)
    if row is None or (not row.verified and not is_admin(current_user)):
        raise HTTPException(status_code=404, detail=t("common.not_found", lg))
    return row


@router.post("")
async def create_video_lesson(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    lg = _lang(accept_language, lang)
    if not is_admin(current_user):
        raise HTTPException(
            status_code=403, detail=t("video_lesson.create_forbidden", lg)
        )
    spec = payload.get("spec")
    if (
        not isinstance(spec, dict)
        or not isinstance(spec.get("id"), str)
        or not spec["id"]
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "message": t("video_lesson.gate_failed", lg),
                "issues": [
                    {
                        "field": "spec.id",
                        "code": "missing_id",
                        "message": "spec.id must be a non-empty string",
                    }
                ],
            },
        )
    if await db.get(VideoLessonSpec, spec["id"]) is not None:
        raise HTTPException(status_code=409, detail=t("video_lesson.duplicate_id", lg))
    _gate_or_422(spec, await _known_ku_ids(db), lg)
    ku_id = spec.get("ku_id")
    row = VideoLessonSpec(
        id=spec["id"],
        ku_id=ku_id if isinstance(ku_id, str) else None,
        spec=spec,
        verified=False,
        author_id=current_user.id,
    )
    db.add(row)
    await db.flush()
    view = _view(row)
    await db.commit()
    return view


@router.get("")
async def list_video_lessons(
    include_unverified: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    _lang(accept_language, lang)
    stmt = select(VideoLessonSpec).order_by(VideoLessonSpec.created_at)
    if not (include_unverified and is_admin(current_user)):
        stmt = stmt.where(VideoLessonSpec.verified.is_(True))
    rows = (await db.execute(stmt)).scalars().all()
    return {"items": [_view(row) for row in rows]}


@router.get("/{spec_id}")
async def get_video_lesson(
    spec_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    lg = _lang(accept_language, lang)
    row = await _visible_row(db, spec_id, current_user, lg)
    return _view(row)


@router.post("/interactive-pages/verify")
async def verify_interactive_page_endpoint(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    """POST /v1/video-lessons/interactive-pages/verify — stateless aetherviz
    G1 page gate (g1-g10) with the real source-ledger gate injected via
    _single_scene_ledger_check. Admin only; nothing is stored. Creating a
    video lesson does not run this gate, so existing video-lesson behaviour
    is unchanged."""
    lg = _lang(accept_language, lang)
    if not is_admin(current_user):
        raise HTTPException(
            status_code=403, detail=t("video_lesson.create_forbidden", lg)
        )
    spec = payload.get("spec")
    if not isinstance(spec, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": t("video_lesson.gate_failed", lg),
                "issues": [
                    {
                        "field": "spec",
                        "code": "not_an_object",
                        "message": "spec must be an object",
                    }
                ],
            },
        )
    ku_ids, textbook_ids = collect_ref_ids(spec, "assertions")
    known_ku, known_textbook = await resolve_known_sets(db, ku_ids, textbook_ids)
    check = verify_interactive_page(
        spec,
        known_ku_ids=known_ku,
        known_textbook_ids=known_textbook,
        ledger_check=_single_scene_ledger_check,
    )
    result = {
        "passed": check.passed,
        "gates": check.gates,
        "issues": [issue.to_dict() for issue in check.issues],
    }
    if not check.passed:
        raise HTTPException(
            status_code=422,
            detail={"message": t("video_lesson.gate_failed", lg), **result},
        )
    return result


@router.post("/fact-tables/verify")
async def verify_fact_table_endpoint(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    """POST /v1/video-lessons/fact-tables/verify — stateless Tongjiang
    fact-table gate (f1-f8) with the ledger gate injected via
    _fact_table_ledger_check. Admin only; nothing is stored."""
    lg = _lang(accept_language, lang)
    if not is_admin(current_user):
        raise HTTPException(
            status_code=403, detail=t("video_lesson.create_forbidden", lg)
        )
    table = payload.get("table")
    if not isinstance(table, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": t("video_lesson.gate_failed", lg),
                "issues": [
                    {
                        "field": "table",
                        "code": "not_an_object",
                        "message": "table must be an object",
                    }
                ],
            },
        )
    ku_ids, textbook_ids = collect_ref_ids(table, "assertions")
    textbook_ids |= _fact_source_refs(table)
    known_ku, known_textbook = await resolve_known_sets(db, ku_ids, textbook_ids)
    result = verify_fact_table(
        table,
        known_ku_ids=known_ku,
        known_textbook_ids=known_textbook,
        ledger_check=_fact_table_ledger_check,
    )
    view = {
        "passed": result.passed,
        "gates": result.gates,
        "issues": [vars(i) for i in result.issues],
        "notes": result.notes,
    }
    if not result.passed:
        raise HTTPException(
            status_code=422,
            detail={"message": t("video_lesson.gate_failed", lg), **view},
        )
    return view


@router.post("/lesson-catalogs/verify")
async def verify_lesson_catalog_endpoint(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    """POST /v1/video-lessons/lesson-catalogs/verify — stateless Tongjiang
    lesson-catalog gate (c1-c6). Admin only; nothing is stored. The caller
    supplies the fact tables the catalog cites (``fact_tables``: id ->
    table) because no fact-table store exists yet; without them the gate
    fails closed with fact_tables_unchecked. Atlas model names come from
    the registered Atlas registry."""
    lg = _lang(accept_language, lang)
    if not is_admin(current_user):
        raise HTTPException(
            status_code=403, detail=t("video_lesson.create_forbidden", lg)
        )
    catalog = payload.get("catalog")
    if not isinstance(catalog, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": t("video_lesson.gate_failed", lg),
                "issues": [
                    {
                        "field": "catalog",
                        "code": "not_an_object",
                        "message": "catalog must be an object",
                    }
                ],
            },
        )
    fact_tables = payload.get("fact_tables")
    if fact_tables is not None and (
        not isinstance(fact_tables, dict)
        or not all(isinstance(v, dict) for v in fact_tables.values())
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "message": t("video_lesson.gate_failed", lg),
                "issues": [
                    {
                        "field": "fact_tables",
                        "code": "bad_fact_tables",
                        "message": "fact_tables must be an object mapping id to fact table",
                    }
                ],
            },
        )
    result = verify_lesson_catalog(
        catalog,
        fact_tables=fact_tables,
        known_atlas_models=set(PHYSICS_MODEL_REGISTRY),
    )
    view = {
        "passed": result.passed,
        "gates": result.gates,
        "issues": [vars(i) for i in result.issues],
        "notes": result.notes,
    }
    if not result.passed:
        raise HTTPException(
            status_code=422,
            detail={"message": t("video_lesson.gate_failed", lg), **view},
        )
    return view


@router.post("/{spec_id}/verify")
async def verify_video_lesson_endpoint(
    spec_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    lg = _lang(accept_language, lang)
    if not is_admin(current_user):
        raise HTTPException(
            status_code=403, detail=t("video_lesson.verify_forbidden", lg)
        )
    row = await db.get(VideoLessonSpec, spec_id)
    if row is None:
        raise HTTPException(status_code=404, detail=t("common.not_found", lg))
    _gate_or_422(row.spec, await _known_ku_ids(db), lg, require_ledger=True)
    row.verified = True
    row.updated_at = datetime.now(timezone.utc)
    await db.flush()
    view = _view(row)
    await db.commit()
    return view


@router.get("/{spec_id}/assemble")
async def assemble_video_lesson_endpoint(
    spec_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    lang: Optional[str] = Query(default=None),
) -> dict:
    lg = _lang(accept_language, lang)
    row = await _visible_row(db, spec_id, current_user, lg)
    _gate_or_422(row.spec, await _known_ku_ids(db), lg, require_ledger=True)
    return assemble_video_lesson(row.spec)
