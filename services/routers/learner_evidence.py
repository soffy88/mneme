"""学习者证据路由（byoungd/up G1–G4 契约的路由接线）。

- POST /v1/learner-evidence/evidence-chains/verify   G1 学习者证据链
- POST /v1/learner-evidence/ai-learning-logs/verify  G2 AI 学习记录
- POST /v1/learner-evidence/ai-task-briefs/verify    G3 AI 任务简报
- POST /v1/learner-evidence/ai-evaluations/verify    G3 AI 评测记录
- POST /v1/learner-evidence/source-freshness/verify  G4 来源新鲜度

All five are stateless verify endpoints (logged-in users; nothing is
stored): no learner-evidence route existed, so the gates are exposed here
rather than bolted onto an unrelated route. G5–G8 (services/learner_cycle.py:
CEFR diagnostics, English evidence cards, 90-day cycle, learning-state
file) are NOT wired here — out of scope for this wiring pass.
"""

from __future__ import annotations

from typing import Any, Mapping

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from obase.db import get_db
from services.auth_deps import get_current_user
from services.learner_evidence import (
    verify_ai_evaluation,
    verify_ai_learning_log,
    verify_ai_task_brief,
    verify_evidence_chain,
    verify_source_freshness,
)
from services.models import User
from services.narration_source_ledger import verify_source_ledger

router = APIRouter(prefix="/v1/learner-evidence", tags=["learner-evidence"])


def _chain_ledger_check(chain: Mapping[str, Any]) -> object:
    """G1 ledger adapter: a chain's ledger is a single shot of learner
    evidence, not a lesson's ``scenes`` list, so it is checked with
    scene_count=1 (same single-shot shape as the physics G1 default
    ledger check). The real row/review rules enforce; a bad ledger fails.
    """
    return verify_source_ledger(chain.get("ledger"), scene_count=1, factual_shots=[0])


def _require_passed(result: dict, message: str) -> dict:
    if not result.get("passed"):
        raise HTTPException(status_code=422, detail={"message": message, **result})
    return result


def _payload_object(payload: dict, field: str) -> dict:
    value = payload.get(field)
    if not isinstance(value, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "学习者证据未通过验证门",
                "issues": [
                    {
                        "field": field,
                        "code": "not_an_object",
                        "message": f"{field} must be an object",
                    }
                ],
            },
        )
    return value


@router.post("/evidence-chains/verify")
async def verify_evidence_chain_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _ = (current_user, db)
    chain = _payload_object(payload, "chain")
    # verify_evidence_chain accepts known_ku_ids but does not consult it
    # today; passing None keeps the call honest instead of inventing a set.
    result = verify_evidence_chain(
        chain, known_ku_ids=None, ledger_check=_chain_ledger_check
    )
    return _require_passed(result, "学习者证据链未通过验证门")


@router.post("/ai-learning-logs/verify")
async def verify_ai_learning_log_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _ = (current_user, db)
    log = _payload_object(payload, "log")
    result = verify_ai_learning_log(log)
    return _require_passed(result, "AI 学习记录未通过验证门")


@router.post("/ai-task-briefs/verify")
async def verify_ai_task_brief_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _ = (current_user, db)
    brief = _payload_object(payload, "brief")
    result = verify_ai_task_brief(brief)
    return _require_passed(result, "AI 任务简报未通过验证门")


@router.post("/ai-evaluations/verify")
async def verify_ai_evaluation_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _ = (current_user, db)
    record = _payload_object(payload, "record")
    brief = payload.get("brief")
    if brief is not None and not isinstance(brief, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "AI 评测记录未通过验证门",
                "issues": [
                    {
                        "field": "brief",
                        "code": "not_an_object",
                        "message": "brief must be an object or null",
                    }
                ],
            },
        )
    result = verify_ai_evaluation(record, brief=brief)
    return _require_passed(result, "AI 评测记录未通过验证门")


@router.post("/source-freshness/verify")
async def verify_source_freshness_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _ = (current_user, db)
    source = _payload_object(payload, "source")
    as_of = payload.get("as_of")
    if as_of is not None and not isinstance(as_of, str):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "来源新鲜度未通过验证门",
                "issues": [
                    {
                        "field": "as_of",
                        "code": "bad_type",
                        "message": "as_of must be a string or null",
                    }
                ],
            },
        )
    require_current = payload.get("require_current", False)
    if not isinstance(require_current, bool):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "来源新鲜度未通过验证门",
                "issues": [
                    {
                        "field": "require_current",
                        "code": "bad_type",
                        "message": "require_current must be a boolean",
                    }
                ],
            },
        )
    previous = payload.get("previous")
    if previous is not None and not isinstance(previous, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "来源新鲜度未通过验证门",
                "issues": [
                    {
                        "field": "previous",
                        "code": "not_an_object",
                        "message": "previous must be an object or null",
                    }
                ],
            },
        )
    result = verify_source_freshness(
        source,
        as_of=as_of,
        require_current=require_current,
        previous=previous,
    )
    return _require_passed(result, "来源新鲜度未通过验证门")
