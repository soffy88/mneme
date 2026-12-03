"""数据导入批次门禁（AI 物理助手 G4，干净重写契约的路由接线）。

- POST /v1/import/verify  导入前逐批验证（admin；无状态，不写库）

No import route existed in this codebase (the UploadFile endpoints in
other routers take images / files, not data batches), so the G4 gate is
exposed as its own verify endpoint: any future importer must pass a batch
through here first. The caller supplies ``existing_dedup_keys`` (the
dedup-key set already in the store): the field is required, never defaulted
to empty, so a forgotten store cannot silently pass dedup — the gate fails
closed without it. Student / answer-record import stays off unless the
caller explicitly authorises it and names a privacy reviewer.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from obase.admin_identity import is_admin
from obase.db import get_db
from services.auth_deps import get_current_user
from services.models import KnowledgeUnit, User
from services.physics_contracts import verify_import_batch

router = APIRouter(prefix="/v1/import", tags=["import"])


@router.post("/verify")
async def verify_import(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not is_admin(current_user):
        raise HTTPException(status_code=403, detail="仅 admin 可验证导入批次")
    batch = payload.get("batch")
    if not isinstance(batch, dict):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "导入批次未通过验证门",
                "issues": [
                    {
                        "field": "batch",
                        "code": "not_an_object",
                        "message": "batch must be an object",
                    }
                ],
            },
        )
    existing = payload.get("existing_dedup_keys")
    if not isinstance(existing, list) or not all(isinstance(k, str) for k in existing):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "导入批次未通过验证门",
                "issues": [
                    {
                        "field": "existing_dedup_keys",
                        "code": "dedup_set_missing",
                        "message": "existing_dedup_keys must be a list of strings "
                        "(pass [] only when the store is really empty)",
                    }
                ],
            },
        )
    authorized_pii = payload.get("authorized_pii", False)
    if not isinstance(authorized_pii, bool):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "导入批次未通过验证门",
                "issues": [
                    {
                        "field": "authorized_pii",
                        "code": "bad_type",
                        "message": "authorized_pii must be a boolean",
                    }
                ],
            },
        )
    pii_reviewed_by = payload.get("pii_reviewed_by")
    if pii_reviewed_by is not None and not isinstance(pii_reviewed_by, str):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "导入批次未通过验证门",
                "issues": [
                    {
                        "field": "pii_reviewed_by",
                        "code": "bad_type",
                        "message": "pii_reviewed_by must be a string or null",
                    }
                ],
            },
        )
    kp_ids: set[str] = set()
    rows = batch.get("rows")
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw = row.get("kp_ids")
            # The G4 contract takes kp_ids as a comma-separated string
            # (a list is tolerated here so callers are not punished for
            # the shape, but the gate itself only accepts the string).
            if isinstance(raw, str):
                kp_ids.update(k.strip() for k in raw.split(",") if k.strip())
            elif isinstance(raw, list):
                kp_ids.update(k for k in raw if isinstance(k, str) and k)
    known_ku: set[str] = set()
    if kp_ids:
        known_ku = set(
            await db.scalars(
                select(KnowledgeUnit.id).where(KnowledgeUnit.id.in_(kp_ids))
            )
        )
    result = verify_import_batch(
        batch,
        known_ku_ids=known_ku,
        existing_dedup_keys=set(existing),
        authorized_pii=authorized_pii,
        pii_reviewed_by=pii_reviewed_by,
    )
    if not result["passed"]:
        raise HTTPException(
            status_code=422,
            detail={"message": "导入批次未通过验证门", **result},
        )
    return result
