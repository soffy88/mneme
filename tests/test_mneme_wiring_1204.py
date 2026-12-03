"""Router wiring for the Mneme graft gates (2026-12-04).

Each test proves its gate fires THROUGH its route (not just the pure
function): a pass case, a fail-closed case, and — where an existing route
was deliberately left un-gated — a no-regression case proving the old
behaviour is unchanged. Only connects to mneme_test.

Wired here:
- /v1/video-lessons/interactive-pages/verify (aetherviz G1 g1-g10, real
  ledger gate injected), /fact-tables/verify (Tongjiang f1-f8),
  /lesson-catalogs/verify (Tongjiang c1-c6)
- /v1/physics-practice/admission/verify (physics G1)
- /v1/mastery/snapshot/verify (physics G2),
  /v1/mastery/common-errors/verify (physics G3)
- /v1/import/verify (physics G4)
- /v1/teaching-figures/dynamic/verify (GeoGebra d1-d8)
- /v1/learner-evidence/*/verify (byoungd G1-G4)

NOT wired (by task scope): G5-G8 verify functions in
services/learner_cycle.py — covered by a 404 test below.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from services.models import (
    KnowledgeCluster,
    KnowledgeUnit,
    Textbook,
    User,
    UserRole,
)

TB_ID = "wiring-test-textbook"
TB_DEMO = "demo-textbook"
TB_G1 = "tb-renjiao-physics-bx1"
CLUSTER_ID = "wiring-test-cluster"
CLUSTER_DEMO = "wiring-test-cluster-demo"
CLUSTER_G1 = "wiring-test-cluster-g1"
KU_PAGE = "wiring-test-ku"
KU_DYN = "demo-ku-quadratic"
KU_G1 = "ku-projectile"


def _ledger():
    """A real, valid single-shot source ledger (same shape as the physics
    G1 contract test fixture)."""
    return {
        "rows": [
            {
                "id": "L01",
                "claim": "The net force equals mass times acceleration.",
                "shot": 0,
                "label": "material",
                "evidence": [
                    {
                        "source": "Renjiao physics textbook, chapter 4",
                        "tier": "T1",
                        "quote": "Net force equals mass times acceleration.",
                    }
                ],
                "status": "verified",
            }
        ],
        "review": {
            "reviewer": "reviewer",
            "checks": {
                "no_unsourced_assertions": True,
                "every_row_tiered": True,
                "disputes_listed_both_sides": True,
                "quotes_present": True,
            },
        },
    }


def _page_spec():
    from services.interactive_page import example_spec

    spec = example_spec(ku_id=KU_PAGE)
    spec["source_ledger"] = _ledger()
    return spec


def _fact_table():
    from services.fact_table import example_fact_table

    table = example_fact_table()
    table["source_ledger"] = _ledger()
    return table


def _g1_spec(**overrides):
    spec = {
        "ku_id": KU_G1,
        "stem": "A ball is thrown horizontally. Which statement is true?",
        "question_type": "single_choice",
        "options": {"A": "It speeds up horizontally.", "B": "It moves uniformly."},
        "refs": [
            {"kind": "ku", "id": KU_G1},
            {"kind": "textbook", "id": TB_G1},
        ],
        "formulas": [{"text": "x = v0 * t"}],
        "images": [{"role": "stem_figure", "status": "ok"}],
        "answer": {"value": "B"},
        "source_ledger": _ledger(),
        "curriculum_mapping": {
            "textbook_id": TB_G1,
            "chapter": "5",
            "standard_id": "std-phy-5",
            "reviewed_by": "reviewer",
        },
        "knowledge_label": {"ku_id": KU_G1, "reviewed_by": "reviewer"},
    }
    spec.update(overrides)
    return spec


def _snapshot(**overrides):
    payload = {
        "correct": 3,
        "total": 10,
        "p_mastery": 0.8,
        "evidence_n": 10,
        "mastery_confirmed": False,
        "mastery_source": "bkt",
        "mastery_method": "BKT p(L) update, slip 0.1, guess 0.2",
    }
    payload.update(overrides)
    return payload


def _record(qid, attempted, wrong):
    return {
        "question_id": qid,
        "n_attempted": attempted,
        "n_wrong": wrong,
        "error_rate": wrong / attempted,
        "typical_errors": [
            {
                "category": "concept_confusion",
                "description": "mixed up the two concepts",
            }
        ],
    }


def _question_row(**overrides):
    row = {
        "stem": "A ball is thrown horizontally.",
        "question_type": "single_choice",
        "options_a": "A",
        "options_b": "B",
        "options_c": "C",
        "options_d": "D",
        "answer": "B",
        "difficulty": 2,
        "paper": "Mock 1",
        "chapter": "5",
        "knowledge_points": "projectile motion",
        "kp_ids": KU_G1,
    }
    row.update(overrides)
    return row


@pytest.fixture
async def _seed():
    from obase.db import SessionLocal

    user_id = uuid.uuid4()
    async with SessionLocal() as db:
        for tb_id, subject in (
            (TB_ID, "physics"),
            (TB_DEMO, "physics"),
            (TB_G1, "physics"),
        ):
            if (await db.get(Textbook, tb_id)) is None:
                db.add(
                    Textbook(
                        id=tb_id,
                        subject=subject,
                        grade="高一",
                        edition="2017修订",
                        book_name="接线测试教材",
                    )
                )
        await db.flush()
        for cluster_id, tb_id in (
            (CLUSTER_ID, TB_ID),
            (CLUSTER_DEMO, TB_DEMO),
            (CLUSTER_G1, TB_G1),
        ):
            if (await db.get(KnowledgeCluster, cluster_id)) is None:
                db.add(
                    KnowledgeCluster(
                        id=cluster_id,
                        textbook_id=tb_id,
                        name="接线测试簇",
                        display_order=1,
                    )
                )
        await db.flush()
        for ku_id, tb_id, cluster_id in (
            (KU_PAGE, TB_ID, CLUSTER_ID),
            (KU_DYN, TB_ID, CLUSTER_ID),
            (KU_G1, TB_G1, CLUSTER_G1),
        ):
            if (await db.get(KnowledgeUnit, ku_id)) is None:
                db.add(
                    KnowledgeUnit(
                        id=ku_id,
                        textbook_id=tb_id,
                        cluster_id=cluster_id,
                        name="接线测试知识点",
                        description="接线测试",
                        difficulty=0.5,
                        exam_frequency="mid",
                        ku_type="concept",
                        verified=False,
                    )
                )
        db.add(
            User(
                id=user_id,
                phone=f"150{str(uuid.uuid4())[:8]}",
                role=UserRole.student,
            )
        )
        await db.commit()
    yield {"user_id": user_id}
    async with SessionLocal() as db:
        await db.execute(
            delete(KnowledgeUnit).where(KnowledgeUnit.id.in_([KU_PAGE, KU_DYN, KU_G1]))
        )
        await db.execute(
            delete(KnowledgeCluster).where(
                KnowledgeCluster.id.in_([CLUSTER_ID, CLUSTER_DEMO, CLUSTER_G1])
            )
        )
        await db.execute(
            delete(Textbook).where(Textbook.id.in_([TB_ID, TB_DEMO, TB_G1]))
        )
        await db.execute(delete(User).where(User.id == user_id))
        await db.commit()


@pytest.fixture
async def _client():
    from services.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


def _as_admin(monkeypatch, module, admin=True):
    monkeypatch.setattr(f"services.routers.{module}.is_admin", lambda u: admin)


def _codes(body):
    detail = body.get("detail", body)
    issues = detail.get("issues", []) if isinstance(detail, dict) else []
    return {i.get("code") for i in issues if isinstance(i, dict)}


# ── aetherviz G1 interactive page (/v1/video-lessons) ─────────────────────


@pytest.mark.asyncio
async def test_interactive_page_verify_passes(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "video_lessons", True)
    resp = await _client.post(
        "/v1/video-lessons/interactive-pages/verify",
        json={"spec": _page_spec(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert all(body["gates"].values()), body["gates"]
    assert body["issues"] == []


@pytest.mark.asyncio
async def test_interactive_page_verify_missing_ledger_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", True)
    spec = _page_spec()
    del spec["source_ledger"]
    resp = await _client.post(
        "/v1/video-lessons/interactive-pages/verify",
        json={"spec": spec, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "missing_ledger" in _codes(resp.json())


@pytest.mark.asyncio
async def test_interactive_page_verify_bad_ledger_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", True)
    spec = _page_spec()
    spec["source_ledger"] = {"rows": []}
    resp = await _client.post(
        "/v1/video-lessons/interactive-pages/verify",
        json={"spec": spec, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "empty_ledger" in _codes(resp.json())


@pytest.mark.asyncio
async def test_interactive_page_verify_requires_admin(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", False)
    resp = await _client.post(
        "/v1/video-lessons/interactive-pages/verify",
        json={"spec": _page_spec(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 403, resp.text


# ── Tongjiang fact table + lesson catalog (/v1/video-lessons) ─────────────


@pytest.mark.asyncio
async def test_fact_table_verify_passes(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "video_lessons", True)
    resp = await _client.post(
        "/v1/video-lessons/fact-tables/verify",
        json={"table": _fact_table(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert all(body["gates"].values()), body["gates"]


@pytest.mark.asyncio
async def test_fact_table_verify_no_ledger_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", True)
    from services.fact_table import example_fact_table

    resp = await _client.post(
        "/v1/video-lessons/fact-tables/verify",
        json={"table": example_fact_table(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "ledger_failed" in _codes(resp.json())


@pytest.mark.asyncio
async def test_fact_table_verify_requires_admin(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", False)
    resp = await _client.post(
        "/v1/video-lessons/fact-tables/verify",
        json={"table": _fact_table(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_lesson_catalog_verify_passes(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "video_lessons", True)
    from services.fact_table import example_catalog, example_fact_table

    table = example_fact_table()
    resp = await _client.post(
        "/v1/video-lessons/lesson-catalogs/verify",
        json={
            "catalog": example_catalog(),
            "fact_tables": {table["id"]: table},
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert all(body["gates"].values()), body["gates"]


@pytest.mark.asyncio
async def test_lesson_catalog_verify_no_fact_tables_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", True)
    from services.fact_table import example_catalog

    resp = await _client.post(
        "/v1/video-lessons/lesson-catalogs/verify",
        json={"catalog": example_catalog(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "fact_tables_unchecked" in _codes(resp.json())


@pytest.mark.asyncio
async def test_lesson_catalog_verify_unknown_fact_table_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", True)
    from services.fact_table import example_catalog

    resp = await _client.post(
        "/v1/video-lessons/lesson-catalogs/verify",
        json={
            "catalog": example_catalog(),
            "fact_tables": {},
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert "unknown_fact_table" in _codes(resp.json())


# ── GeoGebra dynamic figure (/v1/teaching-figures) ────────────────────────


@pytest.mark.asyncio
async def test_dynamic_figure_verify_passes(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "teaching_figures", True)
    from services.dynamic_figure import example_dynamic_figure

    resp = await _client.post(
        "/v1/teaching-figures/dynamic/verify",
        json={
            "spec": example_dynamic_figure(),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert all(body["gates"].values()), body["gates"]


@pytest.mark.asyncio
async def test_dynamic_figure_verify_bad_readout_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "teaching_figures", True)
    from services.dynamic_figure import example_dynamic_figure

    spec = example_dynamic_figure()
    spec["readouts"][0]["expected"]["value"] = 5.0
    resp = await _client.post(
        "/v1/teaching-figures/dynamic/verify",
        json={"spec": spec, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "expectation_mismatch" in _codes(resp.json())


@pytest.mark.asyncio
async def test_dynamic_figure_verify_requires_admin(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "teaching_figures", False)
    from services.dynamic_figure import example_dynamic_figure

    resp = await _client.post(
        "/v1/teaching-figures/dynamic/verify",
        json={
            "spec": example_dynamic_figure(),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 403, resp.text


# ── physics G1 admission (/v1/physics-practice) ───────────────────────────


@pytest.mark.asyncio
async def test_physics_admission_verify_passes(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "physics_practice", True)
    resp = await _client.post(
        "/v1/physics-practice/admission/verify",
        json={"spec": _g1_spec(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert body["gates"]["ledger"] == "pass"
    assert body["gates"]["citations"] == "pass"


@pytest.mark.asyncio
async def test_physics_admission_verify_missing_ledger_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "physics_practice", True)
    spec = _g1_spec()
    del spec["source_ledger"]
    resp = await _client.post(
        "/v1/physics-practice/admission/verify",
        json={"spec": spec, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["gates"]["ledger"] == "fail"
    assert "missing_ledger" in _codes(resp.json())


@pytest.mark.asyncio
async def test_physics_admission_verify_requires_admin(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "physics_practice", False)
    resp = await _client.post(
        "/v1/physics-practice/admission/verify",
        json={"spec": _g1_spec(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 403, resp.text


# ── physics G2 mastery snapshot (/v1/mastery) ─────────────────────────────


@pytest.mark.asyncio
async def test_mastery_snapshot_verify_passes(_client, _seed, bypass_auth):
    resp = await _client.post(
        "/v1/mastery/snapshot/verify",
        json={**_snapshot(), "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert body["status"] == "estimated_mastered"
    assert body["accuracy"] == 0.3
    assert body["mastery_p"] == 0.8


@pytest.mark.asyncio
async def test_mastery_snapshot_direct_accuracy_fails(_client, _seed, bypass_auth):
    resp = await _client.post(
        "/v1/mastery/snapshot/verify",
        json={
            **_snapshot(mastery_source="direct_accuracy"),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert "mastery_must_not_be_accuracy" in _codes(resp.json())


@pytest.mark.asyncio
async def test_mastery_snapshot_thin_evidence_fails(_client, _seed, bypass_auth):
    resp = await _client.post(
        "/v1/mastery/snapshot/verify",
        json={
            **_snapshot(evidence_n=3),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["status"] == "insufficient_evidence"
    assert "insufficient_evidence" in _codes(resp.json())


@pytest.mark.asyncio
async def test_mastery_snapshot_missing_field_fails(_client, _seed, bypass_auth):
    payload = _snapshot()
    del payload["mastery_method"]
    resp = await _client.post(
        "/v1/mastery/snapshot/verify",
        json={**payload, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "missing_field" in _codes(resp.json())


# ── physics G3 common errors (/v1/mastery) ────────────────────────────────


@pytest.mark.asyncio
async def test_common_errors_verify_passes(_client, _seed, bypass_auth):
    resp = await _client.post(
        "/v1/mastery/common-errors/verify",
        json={
            "records": [_record("q-low", 20, 10), _record("q-high", 10, 8)],
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert [r["question_id"] for r in body["publishable"]] == ["q-high", "q-low"]


@pytest.mark.asyncio
async def test_common_errors_small_sample_suppressed_not_failed(
    _client, _seed, bypass_auth
):
    resp = await _client.post(
        "/v1/mastery/common-errors/verify",
        json={
            "records": [_record("q-tiny", 4, 4)],
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert body["publishable"] == []
    assert body["withheld_count"] == 1
    assert body["suppressed"][0]["reason"] == "sample_too_small"


@pytest.mark.asyncio
async def test_common_errors_rate_mismatch_fails(_client, _seed, bypass_auth):
    record = _record("q-x", 10, 5)
    record["error_rate"] = 0.9
    resp = await _client.post(
        "/v1/mastery/common-errors/verify",
        json={"records": [record], "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "rate_mismatch" in _codes(resp.json())


# ── physics G4 import batch (/v1/import) ──────────────────────────────────


@pytest.mark.asyncio
async def test_import_verify_passes(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "data_import", True)
    resp = await _client.post(
        "/v1/import/verify",
        json={
            "batch": {"import_type": "question", "rows": [_question_row()]},
            "existing_dedup_keys": [],
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert body["rows_checked"] == 1
    assert body["row_errors"] == []


@pytest.mark.asyncio
async def test_import_verify_duplicate_fails(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "data_import", True)
    resp = await _client.post(
        "/v1/import/verify",
        json={
            "batch": {
                "import_type": "question",
                "rows": [_question_row(), _question_row()],
            },
            "existing_dedup_keys": [],
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    codes = {
        e["code"] for row in resp.json()["detail"]["row_errors"] for e in row["errors"]
    }
    assert "duplicate_in_batch" in codes


@pytest.mark.asyncio
async def test_import_verify_missing_dedup_set_fails(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "data_import", True)
    resp = await _client.post(
        "/v1/import/verify",
        json={
            "batch": {"import_type": "question", "rows": [_question_row()]},
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert "dedup_set_missing" in _codes(resp.json())


@pytest.mark.asyncio
async def test_import_student_pii_off_fails(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "data_import", True)
    resp = await _client.post(
        "/v1/import/verify",
        json={
            "batch": {
                "import_type": "student",
                "rows": [
                    {
                        "student_name": "Test",
                        "student_no": "S01",
                        "grade": "高一",
                        "class_name": "1班",
                    }
                ],
            },
            "existing_dedup_keys": [],
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert "pii_import_disabled" in _codes(resp.json())


@pytest.mark.asyncio
async def test_import_verify_requires_admin(_client, _seed, bypass_auth, monkeypatch):
    _as_admin(monkeypatch, "data_import", False)
    resp = await _client.post(
        "/v1/import/verify",
        json={
            "batch": {"import_type": "question", "rows": [_question_row()]},
            "existing_dedup_keys": [],
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 403, resp.text


# ── byoungd G1–G4 learner evidence (/v1/learner-evidence) ─────────────────


@pytest.mark.asyncio
async def test_evidence_chain_verify_passes(_client, _seed, bypass_auth):
    from services.learner_evidence import example_evidence_chain

    resp = await _client.post(
        "/v1/learner-evidence/evidence-chains/verify",
        json={
            "chain": example_evidence_chain(),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["passed"] is True


@pytest.mark.asyncio
async def test_evidence_chain_valid_ledger_passes(_client, _seed, bypass_auth):
    from services.learner_evidence import example_evidence_chain

    chain = example_evidence_chain()
    chain["ledger"] = _ledger()
    resp = await _client.post(
        "/v1/learner-evidence/evidence-chains/verify",
        json={"chain": chain, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["passed"] is True


@pytest.mark.asyncio
async def test_evidence_chain_bad_ledger_fails_readable(_client, _seed, bypass_auth):
    from services.learner_evidence import example_evidence_chain

    chain = example_evidence_chain()
    chain["ledger"] = {"rows": []}
    resp = await _client.post(
        "/v1/learner-evidence/evidence-chains/verify",
        json={"chain": chain, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "object at 0x" not in resp.text
    assert "empty_ledger" in _codes(resp.json())


@pytest.mark.asyncio
async def test_ai_learning_log_verify_passes(_client, _seed, bypass_auth):
    from services.learner_evidence import example_ai_learning_log

    resp = await _client.post(
        "/v1/learner-evidence/ai-learning-logs/verify",
        json={
            "log": example_ai_learning_log(),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["passed"] is True


@pytest.mark.asyncio
async def test_ai_learning_log_baseline_ai_fails(_client, _seed, bypass_auth):
    from services.learner_evidence import example_ai_learning_log

    log = example_ai_learning_log()
    log["baseline"]["ai_used"] = True
    resp = await _client.post(
        "/v1/learner-evidence/ai-learning-logs/verify",
        json={"log": log, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_ai_task_brief_verify_passes(_client, _seed, bypass_auth):
    from services.learner_evidence import example_ai_task_brief

    resp = await _client.post(
        "/v1/learner-evidence/ai-task-briefs/verify",
        json={
            "brief": example_ai_task_brief(),
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["passed"] is True


@pytest.mark.asyncio
async def test_ai_task_brief_missing_case_kind_fails(_client, _seed, bypass_auth):
    from services.learner_evidence import example_ai_task_brief

    brief = example_ai_task_brief()
    brief["eval_set"]["cases"] = [
        c for c in brief["eval_set"]["cases"] if c["kind"] != "boundary"
    ]
    resp = await _client.post(
        "/v1/learner-evidence/ai-task-briefs/verify",
        json={"brief": brief, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "missing_case_kind" in _codes(resp.json())


@pytest.mark.asyncio
async def test_ai_evaluation_verify_passes(_client, _seed, bypass_auth):
    from services.learner_evidence import (
        example_ai_evaluation,
        example_ai_task_brief,
    )

    brief = example_ai_task_brief()
    resp = await _client.post(
        "/v1/learner-evidence/ai-evaluations/verify",
        json={
            "record": example_ai_evaluation(brief),
            "brief": brief,
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["passed"] is True


@pytest.mark.asyncio
async def test_ai_evaluation_before_freeze_fails(_client, _seed, bypass_auth):
    from services.learner_evidence import (
        example_ai_evaluation,
        example_ai_task_brief,
    )

    brief = example_ai_task_brief()
    record = example_ai_evaluation(brief)
    record["run_date"] = "2026-11-19"
    resp = await _client.post(
        "/v1/learner-evidence/ai-evaluations/verify",
        json={
            "record": record,
            "brief": brief,
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert "ran_before_freeze" in _codes(resp.json())


@pytest.mark.asyncio
async def test_source_freshness_verify_passes(_client, _seed, bypass_auth):
    from services.learner_evidence import example_source_freshness

    resp = await _client.post(
        "/v1/learner-evidence/source-freshness/verify",
        json={
            "source": example_source_freshness(),
            "as_of": "2026-11-28",
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["passed"] is True


@pytest.mark.asyncio
async def test_source_freshness_overdue_fails(_client, _seed, bypass_auth):
    from services.learner_evidence import example_source_freshness

    resp = await _client.post(
        "/v1/learner-evidence/source-freshness/verify",
        json={
            "source": example_source_freshness(),
            "as_of": "2027-01-01",
            "student_id": str(_seed["user_id"]),
        },
    )
    assert resp.status_code == 422, resp.text
    assert "overdue_recheck" in _codes(resp.json())


# ── G5–G8 are NOT wired (out of scope) ────────────────────────────────────


@pytest.mark.asyncio
async def test_learner_cycle_g5_g8_not_wired(_client, _seed, bypass_auth):
    resp = await _client.post(
        "/v1/learner-evidence/cefr-diagnostics/verify",
        json={"diagnostic": {}, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 404, resp.text


# ── no-regression: existing routes unchanged ──────────────────────────────


@pytest.mark.asyncio
async def test_video_lesson_create_still_uses_old_gate(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "video_lessons", True)
    resp = await _client.post(
        "/v1/video-lessons",
        json={"spec": {}, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "missing_id" in _codes(resp.json())


@pytest.mark.asyncio
async def test_physics_practice_create_still_uses_old_gate(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "physics_practice", True)
    resp = await _client.post(
        "/v1/physics-practice",
        json={"spec": {}, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    # The old Atlas practice gate answers, not the G1 admission gate.
    assert "题项未通过验证门" in resp.text
    assert "内容未通过准入门" not in resp.text


@pytest.mark.asyncio
async def test_teaching_figure_create_still_uses_old_gate(
    _client, _seed, bypass_auth, monkeypatch
):
    _as_admin(monkeypatch, "teaching_figures", True)
    resp = await _client.post(
        "/v1/teaching-figures",
        json={"spec": {}, "student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 422, resp.text
    assert "规格未通过验证门" in resp.text


@pytest.mark.asyncio
async def test_mastery_read_path_unchanged(_client, _seed, bypass_auth):
    resp = await _client.get(
        f"/v1/mastery/{_seed['user_id']}",
        params={"student_id": str(_seed["user_id"])},
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_video_lesson_list_unchanged(_client, _seed, bypass_auth):
    resp = await _client.get(
        "/v1/video-lessons", params={"student_id": str(_seed["user_id"])}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["items"] == []
