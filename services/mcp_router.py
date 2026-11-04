"""mcp_router — Phase1 门控内核的 MCP 工具面（架构 A：挂进 mneme app）。

agent 经 HTTP 调这些工具触达掌握度，**自身零 DB 连接**。工具面（Layer4）可调
纯库 mneme-core（is_mastered/next_objective）+ gate_store + 既有 process_interaction。

红线：期望答案（expected）只存 gate.pending_question，**任何工具响应都不外传**。

鉴权（W2b 起）：/mcp 已随 studio 公网暴露到 sxueji.com/mcp，**W1 的"内部可信、靠网络
隔离免鉴权"前提已废**。所有 HTTP 端点必须携带 JWT（与 mneme-web 同一套 `mneme_token`，
studio 同源复用），student_id 服务端按越权规则校验（读=本人或绑定家长；写认知数据=仅本人）
——不再信任 body 里的 student_id。tool_* 纯逻辑函数签名不变（仍可脱 HTTP 直测）。

- NextObjective 暂由请求携带 kc_ids（学习路径）；路径持久化留后续。
"""

from __future__ import annotations

import re
import time
import uuid
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from mneme_core.domain.oprim.grade import answer_match
from mneme_core.domain.oprim.mastery_gate import (
    N_MIN,
    QUALITATIVE_TYPES,
    Z,
    is_mastered,
    next_objective,
)
from mneme_core.domain.oprim.quiz_selection import DifficultyCurve
from mneme_core.domain.oprim.spacing import due_reviews
from mneme_core.domain.oskill.quiz_generator import quiz_generator
from mneme_core.service.verdict_guard import GuardRejection, enforce

from obase.db import get_db
from services import gate_store, knowledge_hub_search, memory, persona_store, rag_client
from services.auth_deps import (
    _ensure_student_access,
    _ensure_student_self,
    get_current_user,
)
from services.partner_channels import CHANNEL_REGISTRY
from services.models import (
    KnowledgeCluster,
    KnowledgeUnit,
    Textbook,
    User,
    WrongQuestion,
)
from services.progress_assembler import build_learning_progress

from services.errors import LlmUnavailableError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mcp", tags=["mcp"])


# ── 工具逻辑（可脱离 HTTP 直测）─────────────────────────────────────────────

# 内容就绪的默认教材（MVP 只有广东高中数学 renjiao-math-g10-a 备好了题库/rubric）；
# 未来按学生 grade 映射教材，此处留扩展点。
DEFAULT_TEXTBOOK = "renjiao-math-g10-a"

# "有内容"KC：有非图形题库题（选择题选项可从 profiler 恢复）或有 rubric（定性）。
_CONTENT_KC_SQL = text(
    """
    SELECT DISTINCT jsonb_object_keys(knowledge_points) AS kc
    FROM wrong_questions
    WHERE needs_image = false AND question_text NOT LIKE '%<ImageHere>%'
      AND jsonb_typeof(knowledge_points) = 'object'
    UNION
    SELECT kc_id FROM gate.rubric
    """
)


async def tool_get_path(
    db: AsyncSession, student_id: uuid.UUID, textbook_id: str = DEFAULT_TEXTBOOK
) -> dict:
    """按学生档案拉学习路径：该教材"有内容"的 KU、按**章节序**(cluster.display_order)排列。

    排序取 cluster.display_order（教材编排序：集合→逻辑→不等式→三角…，比纯前置拓扑更贴课程，
    因很多 KU 的真实前置在早年级、被剥离后拓扑会误判其"无前置"），同章内按难度升序。
    派生式（不落新表）：确定性派生→跨会话稳定=持久；学生位置由掌握度追踪
    （NextObjective 取路径中下一个未过门 KC）。教材现固定 DEFAULT_TEXTBOOK，按 grade 映射留
    扩展点。过滤同 RequestQuestion：只留自足可作答/可判分的 KC。
    """
    content = {r[0] for r in (await db.execute(_CONTENT_KC_SQL)).all() if r[0]}
    rows = (
        await db.execute(
            select(KnowledgeUnit.id)
            .join(KnowledgeCluster, KnowledgeUnit.cluster_id == KnowledgeCluster.id)
            .where(KnowledgeUnit.textbook_id == textbook_id)
            .order_by(
                KnowledgeCluster.display_order,
                KnowledgeUnit.difficulty,
                KnowledgeUnit.id,
            )
        )
    ).all()
    kc_ids = [r[0] for r in rows if r[0] in content]
    return {"textbook_id": textbook_id, "kc_ids": kc_ids}


async def tool_generate_quiz(
    db: AsyncSession,
    student_id: uuid.UUID,
    *,
    kc_ids: Optional[list[str]] = None,
    size: int = 10,
    difficulty_curve: DifficultyCurve = "ascending",
    exclude_mastered: bool = True,
) -> dict:
    """组卷（C2）：选 KC + 难度序列，**不选具体题、不判分**。

    候选池不传则用 GetPath 的默认路径 KC。选中的每个 KC 仍经既有 RequestQuestion
    （AA.7/AA.9/AA.10 过滤）逐题出题，SubmitAnswer + guard 判分回流
    process_interaction——组卷不新开第二条出题/判分路径，S1 判分 CI 门约束不变。
    """
    if kc_ids is None:
        path = await tool_get_path(db, student_id)
        kc_ids = path["kc_ids"]

    progress = await build_learning_progress(db, student_id, kc_ids)
    candidates = progress.modules[0].knowledge_points
    selected = quiz_generator(
        progress,
        candidates,
        size=size,
        difficulty_curve=difficulty_curve,
        exclude_mastered=exclude_mastered,
    )
    return {
        "kc_sequence": [kp.id for kp in selected],
        "size": len(selected),
    }


async def tool_next_objective(
    db: AsyncSession,
    student_id: uuid.UUID,
    kc_ids: list[str],
    now: Optional[float] = None,
) -> dict:
    """组装 progress → next_objective → 序列化（**绝不含 expected**）。"""
    # 自愈：清掉遗留的坏 pending（题干含 <ImageHere> 占位、无法作答，AA.7 前出的）。
    # 否则 build_learning_progress 会把它当 has_pending 返回、studio 照显、学生卡死。
    active = await gate_store.get_active_pending(db, student_id=student_id)
    if active is not None and "<ImageHere>" in (active["prompt"] or ""):
        await gate_store.clear_pending(
            db, student_id=student_id, question_id=active["question_id"]
        )
        await db.commit()
    prog = await build_learning_progress(db, student_id, kc_ids)
    step = next_objective(prog, now=now or time.time())

    resp: dict = {
        "action": step.action.value,
        "kc_id": step.kc_id,
        "kc_name": step.kc_name,
        "kc_type": step.kc_type.value if step.kc_type else None,
        "module_id": step.module_id,
        "has_pending": step.pending_question is not None,
    }
    if step.pending_question is not None:
        pq = step.pending_question
        # 红线：只回 question_id/prompt/qtype，绝不回 expected。
        resp["pending_question"] = {
            "question_id": pq.question_id,
            "prompt": pq.prompt,
            "qtype": pq.qtype,
        }
    if step.review_task is not None:
        resp["review_task"] = {
            "kc_id": step.review_task.knowledge_point_id,
            "due_at": step.review_task.due_at,
            "priority": step.review_task.priority,
        }
    return resp


async def tool_get_kc_info(db: AsyncSession, kc_id: str) -> dict:
    """KC 元数据 + rubric（供 agent 跑 qualitative_verifier）。无此 KC → {error}。"""
    row = (
        await db.execute(
            select(KnowledgeUnit.name, KnowledgeUnit.prerequisites).where(
                KnowledgeUnit.id == kc_id
            )
        )
    ).first()
    if row is None:
        return {"error": "kc not found", "kc_id": kc_id}

    gate_type = await gate_store.resolve_gate_type(db, kc_id)
    rubric = await gate_store.get_rubric(db, kc_id)  # None 则不可 assess（fail-safe）
    return {
        "kc_id": kc_id,
        "name": row.name,
        "gate_type": gate_type,
        "prerequisites": row.prerequisites or [],
        "rubric": rubric,
    }


async def tool_list_books(db: AsyncSession) -> dict:
    """W3 B4：列出已编译完成的活书（供 /studio/book 阅读器选书用）。

    非学生数据（书是全体学生共享内容），不含引用细节——列表页只需要标题/
    教材元信息，避免把整本书的 citations 都传下来。
    """
    rows = (
        await db.execute(
            text("""
        SELECT b.id, b.textbook_id, b.title, b.description, b.status,
               t.subject, t.grade, t.book_name
        FROM books b
        LEFT JOIN textbooks t ON t.id = b.textbook_id
        WHERE b.status IN ('ready', 'partial')
        ORDER BY b.created_at DESC
    """)
        )
    ).fetchall()
    return {
        "books": [
            {
                "book_id": r.id,
                "textbook_id": r.textbook_id,
                "title": r.title,
                "description": r.description,
                "status": r.status,
                "subject": r.subject,
                "grade": r.grade,
                "book_name": r.book_name,
            }
            for r in rows
        ]
    }


async def tool_get_book(db: AsyncSession, book_id: str) -> dict:
    """W3 B4：一次性取整本书（章节 + 块 + 每处引用的三态标注），供阅读器渲染。

    非学生数据，只读——不存在 -> book=None，不报错（呈现层缺失不该打断前端）。
    """
    book_row = (
        await db.execute(
            text("""
        SELECT b.id, b.textbook_id, b.title, b.description, b.scope,
               b.target_level, b.status, t.subject, t.grade, t.book_name
        FROM books b
        LEFT JOIN textbooks t ON t.id = b.textbook_id
        WHERE b.id = :book_id
    """),
            {"book_id": book_id},
        )
    ).fetchone()
    if book_row is None:
        return {"book": None}

    chapter_rows = (
        await db.execute(
            text("""
        SELECT id, title, content_type, display_order, learning_objectives, summary
        FROM book_chapters WHERE book_id = :book_id ORDER BY display_order
    """),
            {"book_id": book_id},
        )
    ).fetchall()

    chapters = []
    for ch in chapter_rows:
        block_rows = (
            await db.execute(
                text("""
            SELECT id, block_type, display_order, payload, citations, status
            FROM book_blocks WHERE chapter_id = :chapter_id ORDER BY display_order
        """),
                {"chapter_id": ch.id},
            )
        ).fetchall()
        chapters.append(
            {
                "chapter_id": ch.id,
                "title": ch.title,
                "content_type": ch.content_type,
                "learning_objectives": ch.learning_objectives or [],
                "summary": ch.summary,
                "blocks": [
                    {
                        "block_id": b.id,
                        "block_type": b.block_type,
                        "payload": b.payload or {},
                        "citations": b.citations or [],
                        "status": b.status,
                    }
                    for b in block_rows
                ],
            }
        )

    return {
        "book": {
            "book_id": book_row.id,
            "textbook_id": book_row.textbook_id,
            "title": book_row.title,
            "description": book_row.description,
            "scope": book_row.scope,
            "target_level": book_row.target_level,
            "status": book_row.status,
            "subject": book_row.subject,
            "grade": book_row.grade,
            "book_name": book_row.book_name,
            "chapters": chapters,
        }
    }


async def tool_solve_problem(problem_text: str) -> dict:
    """W4 Solve：自然语言题目 -> 内核真实求解 + LLM 讲解（services/solve_service.py）。

    非学生数据/无 DB 依赖——纯计算 + LLM，失败（题意理解失败/内核不可解）
    转成 {"solvable": False, "error": ...}，不向前端抛 500（同 tool_get_book
    "呈现层缺失不该打断前端"的处置原则）。
    """
    from services.solve_service import handle_solve_problem

    try:
        return await handle_solve_problem(problem_text)
    except Exception as exc:
        return {
            "kernel": "",
            "task": "",
            "restated_problem": "",
            "solvable": False,
            "answer": "",
            "steps": [],
            "error": str(exc),
            "narration": "",
        }


async def tool_visualize_concept(concept_text: str) -> dict:
    """W4 Visualize：数学概念/数据描述 -> 真实渲染数据
    （services/visualize_service.py）。

    非学生数据/无 DB 依赖——纯计算 + LLM，失败（概念理解失败/渲染数据
    产出失败）转成 {"success": False, "error": ...}，不向前端抛 500（同
    tool_solve_problem 的处置原则）。
    """
    from services.visualize_service import handle_visualize_concept

    try:
        return await handle_visualize_concept(concept_text)
    except Exception as exc:
        return {
            "render_type": "",
            "restated_concept": "",
            "success": False,
            "error": str(exc),
        }


async def tool_list_personas(db: AsyncSession) -> dict:
    """列出可选人格模板（不含 body，供 chat 前端选择器用）。"""
    return {"personas": await persona_store.list_personas(db)}


async def tool_get_persona(db: AsyncSession, slug: str) -> dict:
    """取单个人格模板 + 渲染好的 system prompt 块（供 chat/tutor loop 拼进上下文）。

    不存在 → 回落默认人格（DEFAULT_PERSONA_SLUG），不报错——人格缺失不该打断对话。
    """
    persona = await persona_store.get_persona(db, slug)
    if persona is None:
        persona = await persona_store.get_persona(
            db, persona_store.DEFAULT_PERSONA_SLUG
        )
    if persona is None:
        return {"error": "no persona templates available"}
    return {
        "slug": persona["slug"],
        "name": persona["name"],
        "prompt_block": persona_store.render_for_prompt(persona),
    }


async def tool_recall_memory(
    db: AsyncSession, student_id: uuid.UUID, topic: Optional[str] = None
) -> dict:
    """C5：召回呈现层记忆上下文（agent.semantic_memory），供 loop 拼进对话背景。

    红线：memory 是呈现层上下文，不进门控判据——本工具只读 agent.* schema，
    与 kc_mastery/gate.* 完全无关，返回值不影响任何过门判定。
    """
    return await memory.recall(db, student_id, topic=topic)


async def tool_remember_episode(
    db: AsyncSession,
    student_id: uuid.UUID,
    *,
    kind: str,
    content: dict,
    session_id: Optional[str] = None,
) -> dict:
    """C5：写一条 episodic 记忆（只增不改），供 loop 记录"这轮聊了什么"。"""
    return await memory.append_episode(
        db, student_id, kind=kind, content=content, session_id=session_id
    )


# 2026-10 实测（qwen3-embedding，人教版数学语料）：真相关命中 ~0.62-0.72，
# 跨学科/无关最近邻 ~0.44-0.54。0.58 介于两者之间，只用于 SearchKnowledgeBase
# 回落素材过滤，不是正确性保证（同 knowledge_hub_search 模块顶部 A3 说明）。
KB_FALLBACK_MIN_COSINE = 0.58


def _hub_result_to_kb_item(r: dict) -> dict:
    """Knowledge Hub chunk → SearchKnowledgeBase 结果形状（id/title/highlight/score），
    额外保留出处字段，让 loop 能引用"哪本书第几页"，并标明来源不是 Stratum。"""
    meta = r.get("textbook_meta") or {}
    book = meta.get("book_name") or "教材"
    page = r.get("page_number")
    return {
        "id": r["chunk_id"],
        "title": f"{book} p.{page}" if page is not None else book,
        "highlight": r.get("content"),
        "score": r["score"],
        "source": "mneme_knowledge_hub",
        "provenance": r.get("provenance", "inferred"),
        "verified": bool(r.get("verified", False)),
        "page_number": page,
        "textbook_meta": meta,
    }


async def tool_search_knowledge_base(
    query: str, top_k: int = 5, db: Optional[AsyncSession] = None
) -> dict:
    """C4：检索知识库素材，供 loop 拼进对话背景（呈现层，不进门控判据）。

    先查 Stratum（rag_client）；Stratum 无结果/不可用且调用方给了 db 时，回落到
    Mneme 自建 Knowledge Hub（knowledge_hub_search，教材 chunk 带出处）。
    2026-10 诊断：Stratum service 账号语料库为空（corpus 按用户隔离，0 substrates），
    故生产中实际由 Knowledge Hub 供给素材。两者都不可用 → results 为空列表，不报错。
    """
    results = await rag_client.search(query, top_k=top_k)
    if results or db is None:
        return {"results": results}
    try:
        hub = await knowledge_hub_search.search_knowledge_base(
            db, query=query, top_k=top_k
        )
    except Exception:
        logger.exception("SearchKnowledgeBase: knowledge hub fallback failed")
        return {"results": []}
    hub_results = hub.get("results", [])
    if hub.get("retrieval") != "lexical":
        # 语义路径永远返回 top-k，即使毫不相关（"光合作用"在纯数学语料里也能拿到
        # 0.47 的"最近邻"）。聊天素材宁缺毋滥：低于下限的不给 loop。词面路径
        # 本身要求真实词命中，不受此限。
        # 下限按打分模型取（旧 qwen3 = KB_FALLBACK_MIN_COSINE 0.58；CPU 侧车模型
        # 另行标定，见 knowledge_hub_search.MIN_SCORE_PROFILES）。
        floor = (
            KB_FALLBACK_MIN_COSINE
            if hub.get("embedding_model") in (None, knowledge_hub_search.LEGACY_MODEL_KEY)
            else knowledge_hub_search.min_score_for("chat", hub.get("embedding_model"))
        )
        hub_results = [r for r in hub_results if r["score"] >= floor]
    items = [_hub_result_to_kb_item(r) for r in hub_results]
    if not items:
        return {"results": []}
    return {"results": items, "source": "mneme_knowledge_hub"}


async def tool_search_textbook_knowledge(
    db: AsyncSession,
    *,
    kc_id: Optional[str] = None,
    query: Optional[str] = None,
    top_k: int = 3,
) -> dict:
    """W3 A4：检索 Mneme 自建 Knowledge Hub（教材 chunk，带出处），供 loop/Book Engine
    拼进对话背景或引文（呈现层，不进门控判据）。与上面的 Stratum 版
    `tool_search_knowledge_base` 并存、互不依赖——见 knowledge_hub_search 模块顶部
    FC-6/命名冲突说明。
    """
    return await knowledge_hub_search.search_knowledge_base(
        db, kc_id=kc_id, query=query, top_k=top_k
    )


async def tool_check_mastery(
    db: AsyncSession, student_id: uuid.UUID, kc_id: str
) -> dict:
    """单 KC 掌握度快照：p_learned / 下界 / n_obs / is_mastered / fsrs_due。"""
    prog = await build_learning_progress(db, student_id, [kc_id])
    kp = prog.modules[0].knowledge_points[0]
    post = prog.bkt.get(kc_id)
    fsrs = prog.fsrs.get(kc_id)

    lower_bound = 0.0
    if post is not None:
        lower_bound = max(0.0, post.p_learned - Z * post.sigma)

    # gate_type 用 D2.2 词汇（qualitative/quantitative），与 GetKCInfo 一致；
    # 不外泄 mneme-core 内部枚举名（procedure/concept…）。
    gate_type = (
        gate_store.QUALITATIVE
        if kp.type in QUALITATIVE_TYPES
        else gate_store.QUANTITATIVE
    )

    return {
        "kc_id": kc_id,
        "gate_type": gate_type,
        "p_learned": post.p_learned if post else 0.0,
        "p_learned_lower_bound": lower_bound,
        "n_obs": post.n_obs if post else 0,
        "confident": (post.n_obs >= N_MIN) if post else False,
        "is_mastered": is_mastered(prog, kp),
        "fsrs_due": fsrs.due_at if fsrs else None,
    }


async def tool_get_review_queue(
    db: AsyncSession,
    student_id: uuid.UUID,
    kc_ids: list[str],
    now: Optional[float] = None,
) -> dict:
    """到期复习队列：assembler 组装 review_queue → `due_reviews` 过滤到期 + 排序。

    排序 = (priority, due_at) 升序：error-linked(priority=1) 先出（V11/§4）。
    复习本已可经 NextObjective 优先级 2 驱动；本工具是便捷只读快照（第 7 工具）。
    """
    prog = await build_learning_progress(db, student_id, kc_ids)
    due = due_reviews(prog.review_queue, now or time.time())
    return {
        "student_id": str(student_id),
        "review_queue": [
            {
                "kc_id": t.knowledge_point_id,
                "due_at": t.due_at,
                "priority": t.priority,
            }
            for t in due
        ],
    }


async def tool_get_wrongbook_priority_queue(
    db: AsyncSession,
    student_id: uuid.UUID,
    limit: int = 50,
) -> dict:
    """错题优先重测队列（mcp 工具层，嫁接 2）：到期 FSRS 项 → 错次多者 →
    最近错者。只读排序，不改掌握度。"""
    from services.wrongbook_review_service import build_priority_queue

    return await build_priority_queue(db, student_id, limit=limit)



async def tool_get_exam_sheet(
    db: AsyncSession,
    student_id: uuid.UUID,
    sheet_id: str,
) -> dict:
    """组卷只读快照（mcp 工具层，嫁接 wrong-notebook 1）：仅本人可见，
    他人/不存在一律报未找到，不泄露。只读，不改任何状态。"""
    from services.exam_sheet import sheet_attempt_stats
    from services.models import ExamSheet

    row = await db.get(ExamSheet, sheet_id)
    if row is None or row.student_id != student_id:
        return {"found": False}
    ids = [str(q["wrong_question_id"]) for q in row.spec.get("questions", [])]
    stats = await sheet_attempt_stats(db, student_id, ids)
    questions = []
    for q in row.spec.get("questions", []):
        item = dict(q)
        stat = stats.get(str(q["wrong_question_id"]), {})
        item["attempts"] = int(stat.get("attempts", 0))
        item["last_is_correct"] = stat.get("last_is_correct")
        item["last_answered_at"] = stat.get("last_answered_at")
        questions.append(item)
    spec = dict(row.spec)
    spec["questions"] = questions
    return {
        "found": True,
        "sheet": {"id": row.id, "student_id": str(row.student_id), "spec": spec},
    }


async def tool_get_animated_explanation(
    db: AsyncSession,
    student_id: uuid.UUID,
    spec_id: str,
) -> dict:
    """动画讲解只读快照（mcp 工具层，嫁接 wrong-notebook 2）：学生仅见
    verified 的规格；未验证/不存在一律报未找到。只读，返回确定性拼装。
    student_id 仅用于端点层的 _ensure_student_access，不参与可见性判定
    （verified 规格对所有学生可见，与 REST 列表口径一致）。"""
    from services.animated_explanation import (
        AnimationAssemblyError,
        assemble_animation,
    )
    from services.models import AnimatedExplanationSpec

    row = await db.get(AnimatedExplanationSpec, spec_id)
    if row is None or not row.verified:
        return {"found": False}
    try:
        animation = assemble_animation(row.spec)
    except AnimationAssemblyError:
        return {"found": False, "reason": "malformed_spec"}
    return {"found": True, "animation": animation}

async def tool_get_physics_model(db: AsyncSession, model_id: str) -> dict:
    """物理真值模型规格（只读，供 agent 取模型参数与 caveat）。仅 verified 可见；无此模型 → {error}。"""
    from services.models import PhysicsModel

    row = (
        await db.execute(
            select(PhysicsModel).where(
                PhysicsModel.id == model_id, PhysicsModel.verified.is_(True)
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return {"error": "physics model not found", "model_id": model_id}
    return {
        "model_id": row.id,
        "ku_id": row.ku_id,
        "spec": row.spec,
        "verified": row.verified,
    }


def _infer_qtype(expected: str) -> str:
    """题库无 qtype 列：单字母 A/B/C/D → choice；否则 solve（grade_math sympy+回落兜底）。"""
    e = (expected or "").strip().upper().replace(" ", "")
    if 1 <= len(e) <= 3 and all(c in "ABCD、," for c in e):
        return "choice"
    return "solve"


_OPT_MARK = re.compile(r"[ABCD][.、．：)）]")


def _choice_prompt(prompt: str, qtype: str, profiler: Optional[dict]) -> str:
    """选择题：题干无选项标记时，把 profiler_analysis.options 拼回题干。

    题库录入把选项抽进了 profiler_analysis.options、没进 question_text（100% 可恢复）。
    solve/fill、或题干已含选项 → 原样返回。
    """
    if qtype != "choice" or _OPT_MARK.search(prompt):
        return prompt
    opts = str(profiler.get("options") or "") if isinstance(profiler, dict) else ""
    opts = "\n".join(ln.strip() for ln in opts.splitlines() if ln.strip())
    return f"{prompt}\n\n{opts}" if opts else prompt


# G1.."G12" -> 中文学段/年级，供 LLM 出题 prompt 使用。之前 _llm_generate_question
# 只传 kc_name、硬编码"适合中学生"——一年级 KC「1-5的认识」实测生成过研究生
# 集合论/皮亚诺公理级别的题（W3 B-8 补测撞见，见 outputs/W3-PENDING-ITEMS.md）。
_GRADE_ZH = {
    "G1": "小学一年级",
    "G2": "小学二年级",
    "G3": "小学三年级",
    "G4": "小学四年级",
    "G5": "小学五年级",
    "G6": "小学六年级",
    "G7": "初一",
    "G8": "初二",
    "G9": "初三",
    "G10": "高一",
    "G11": "高二",
    "G12": "高三",
}


async def _llm_generate_question(
    kc_name: str, *, grade: Optional[str] = None
) -> Optional[dict]:
    """题库无题时用已配置文本 provider 兜底出题。失败→None。

    grade（如 "G1"）来自 Textbook.grade，供出题 prompt 用——没有这个信号时
    LLM 只看到知识点名字，难度完全靠猜，曾经出过严重偏离学段的题。
    """
    import json as _json

    caller: Any
    try:
        from services.providers.setup import get_text_caller

        caller = get_text_caller()
        level_desc = _GRADE_ZH.get(grade or "", "") or "中小学"
        out = await caller(
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"为{level_desc}学生的知识点『{kc_name}』出一道适合该学段"
                        f"难度的题——必须严格匹配这个学段的认知水平，不能用更高"
                        f"学段（如大学/竞赛）的概念或术语。返回严格 JSON："
                        '{"prompt":"题干","answer":"标准答案","qtype":"solve"}。'
                        "只输出 JSON。"
                    ),
                }
            ],
            max_tokens=512,
            response_format="json",
            enable_thinking=False,  # 出题无需思维链；避免 qwen3.x 思考模型拖慢出题(AA.8 同理)
        )
        data = _json.loads(out.get("content", "{}"))
        if data.get("prompt") and data.get("answer"):
            return {
                "prompt": str(data["prompt"]),
                "expected": str(data["answer"]),
                "qtype": str(data.get("qtype", "solve")),
            }
    except Exception:
        return None
    return None


async def tool_request_question(
    db: AsyncSession, student_id: uuid.UUID, kc_id: str
) -> dict:
    """人在环出题（S3-A poser）：为当前 KC 出下一题并登记待答；**只出不答**。

    题库(wrong_questions)优先、已配置文本 LLM 兜底。expected 只进 gate.pending_question，
    **绝不进返回体/prompt/LLM 上下文**。幂等：已有该 KC 的 pending 直接返回（不重复出题）。
    """
    active = await gate_store.get_active_pending(db, student_id=student_id)
    if active is not None and active["kc_id"] == kc_id:
        return {
            "question_id": active["question_id"],
            "prompt": active["prompt"],
            "qtype": active["qtype"],
            "source": "pending",
        }

    # 同一次查询顺带拿 Textbook.grade——LLM 兜底出题（_llm_generate_question）
    # 之前只传 kc_name，没有年级信号，实测出过"一年级 KC 生成研究生集合论题"
    # 的真事故（W3 B-8 补测撞见，见 outputs/W3-PENDING-ITEMS.md）。
    # outerjoin（非 join）：textbook_id 万一是脏数据/对不上真实 Textbook 行，
    # 也不能让 kc_name 本身跟着查不出来（那是原有行为，只是 grade 会是 None）。
    name_row = (
        await db.execute(
            select(KnowledgeUnit.name, Textbook.grade)
            .outerjoin(Textbook, Textbook.id == KnowledgeUnit.textbook_id)
            .where(KnowledgeUnit.id == kc_id)
        )
    ).first()
    kc_name = name_row[0] if name_row else kc_id
    kc_grade = name_row[1] if name_row else None
    qid = f"q-{uuid.uuid4().hex}"
    gate_type = await gate_store.resolve_gate_type(db, kc_id)

    if gate_type == gate_store.QUALITATIVE:
        prompt = f"请用自己的话解释【{kc_name}】的核心概念，并举例说明。"
        await gate_store.pose_question(
            db,
            question_id=qid,
            student_id=student_id,
            kc_id=kc_id,
            prompt=prompt,
            expected=None,
            qtype="open",
        )
        return {
            "question_id": qid,
            "prompt": prompt,
            "qtype": "open",
            "source": "generated",
        }

    # 题库题清洗（serve 端，第一步）：只出**对口年级(高一)**、非图形题；选择题把 profiler
    # 里的选项拼回题干（选项 100% 在 profiler_analysis.options）。无清洁题库题 → 回落 LLM
    # 自足生成。（跨年级/跨题的错链靠后续 LLM 相关性重匹配彻底修，见 AA.9 第二步。）
    # 图形题(needs_image / <ImageHere>)仍排除：studio 无法呈现图，学生只会看到占位"标识"。
    bank = (
        await db.execute(
            select(
                WrongQuestion.question_text,
                WrongQuestion.correct_answer,
                WrongQuestion.profiler_analysis,
            )
            .where(
                WrongQuestion.knowledge_points.has_key(kc_id),
                WrongQuestion.needs_image.is_(False),
                ~WrongQuestion.question_text.like("%<ImageHere>%"),
                WrongQuestion.profiler_analysis["grade"].astext == "高一",
                # 判分红线：只出**可确定性判分**的题，否则回落 LLM（生成的 expected 干净）。
                # 题库 expected 大量是整段解析/多问（【解】/见解析/证明/(1)(2)），内核判不了、
                # 学生答对会被标错污染 BKT/FSRS。留：选择题（字母，answer_match 判）或
                # 短且无解析标记的 solve/fill。
                or_(
                    WrongQuestion.correct_answer.op("~")("^[A-D、,]{1,3}$"),
                    and_(
                        func.length(WrongQuestion.correct_answer) <= 40,
                        ~WrongQuestion.correct_answer.op("~")("解析|见解析|【解|证明"),
                        ~WrongQuestion.correct_answer.op("~")(r"[(（][1１２3３]"),
                    ),
                ),
            )
            .order_by(func.random())
            .limit(1)
        )
    ).first()
    if bank is not None and bank[0]:
        prompt, expected = str(bank[0]), str(bank[1] or "")
        qtype = _infer_qtype(expected)
        prompt = _choice_prompt(prompt, qtype, bank[2])
        source = "bank"
    else:
        gen = await _llm_generate_question(kc_name, grade=kc_grade)
        if gen is None:
            return {"error": "该知识点暂无可用题目", "kc_id": kc_id}
        prompt, expected, qtype = gen["prompt"], gen["expected"], gen["qtype"]
        source = "generated"

    await gate_store.pose_question(
        db,
        question_id=qid,
        student_id=student_id,
        kc_id=kc_id,
        prompt=prompt,
        expected=expected,
        qtype=qtype,
    )
    return {"question_id": qid, "prompt": prompt, "qtype": qtype, "source": source}


async def tool_pose_question(
    db: AsyncSession,
    *,
    student_id: uuid.UUID,
    kc_id: str,
    question_id: str,
    prompt: str,
    expected: Optional[str],
    qtype: str,
) -> dict:
    """登记一道待答题；expected 落 gate.pending_question（永不外传，红线）。"""
    await gate_store.pose_question(
        db,
        question_id=question_id,
        student_id=student_id,
        kc_id=kc_id,
        prompt=prompt,
        expected=expected,
        qtype=qtype,
    )
    return {"ok": True, "question_id": question_id}


async def _record_mcp_attempt(
    *,
    student_id: uuid.UUID,
    pending: dict,
    answer: str,
    is_correct: Optional[bool],
    grader: str,
    time_spent_seconds: Optional[int],
) -> None:
    """统一做题记录（旁路，独立会话；失败只记日志）。答错自动入错题本。

    expected 只进记录与本人错题本（学生答完后才可见），不进本工具的返回体（红线不变）。
    """
    from services.question_record_service import record_question

    await record_question(
        student_id=student_id,
        source="mcp",
        question_text=pending.get("prompt"),
        kc_ids=[pending.get("kc_id")] if pending.get("kc_id") else None,
        question_ref=str(pending.get("question_id") or ""),
        student_answer=answer,
        correct_answer=pending.get("expected") or None,
        is_correct=is_correct,
        grader=grader,
        duration_ms=time_spent_seconds * 1000 if time_spent_seconds else None,
        auto_wrong_book=True,
        meta={"qtype": pending.get("qtype")},
    )


async def tool_submit_answer(
    db: AsyncSession,
    *,
    student_id: uuid.UUID,
    question_id: str,
    answer: str,
    time_spent_seconds: Optional[int] = None,
) -> dict:
    """取 pending → 判分 → guard(origin=core) → 既有 process_interaction → clear。

    判分路由（决策 D2.1）：solve/fill→grade_math(sympy)；choice/short→answer_match；
    open→needs_qualitative（零写入，交 assess→ReportResult）。
    """
    pending = await gate_store.get_pending(
        db, student_id=student_id, question_id=question_id
    )
    if pending is None:
        return {"error": "no pending question", "question_id": question_id}

    qtype = pending["qtype"]
    kc_id = pending["kc_id"]
    expected = pending["expected"] or ""

    if qtype == "open":
        # 定性题：服务端跑真 verifier（按 KC rubric 判维度 + evidence 锚定）出裁决，
        # 再走 tool_report_result 落库（gate.evidence + qualitative_mastery + clear pending），
        # 学生答完即前进。verifier 不可用（无 key/rubric/非法/LLM 失败）→ 退回 needs_qualitative
        # 交外部 assess（原行为），提交永不因 verifier 崩。
        from services.qualitative_verify import run_qualitative_verifier

        verdict = await run_qualitative_verifier(db, kc_id=kc_id, explanation=answer)
        if verdict is None:
            from services.grading_observability import record_grading

            record_grading("open", "needs_qualitative", fallback_reason="verifier_unavailable")
            return {
                "needs_qualitative": True,
                "kc_id": kc_id,
                "question_id": question_id,
            }
        await tool_report_result(
            db,
            student_id=student_id,
            kc_id=kc_id,
            question_id=question_id,
            is_correct=verdict.passed,
            verdict_source="llm_verified",
            evidence=verdict.to_evidence(),
        )
        from services.grading_observability import record_grading

        record_grading("open", "llm_verified")
        await _record_mcp_attempt(
            student_id=student_id,
            pending=pending,
            answer=answer,
            is_correct=verdict.passed,
            grader="llm",
            time_spent_seconds=time_spent_seconds,
        )
        return {
            "graded": True,
            "is_correct": verdict.passed,
            "qualitative": True,
            "verdict_source": "llm_verified",
            "kc_id": kc_id,
            "score": round(verdict.score, 4),
        }

    if qtype in ("solve", "fill"):
        from services.math_grade import grade_math_detailed

        grade = grade_math_detailed(answer, expected)
        is_correct = grade.is_correct
        from services.grading_observability import record_grading

        record_grading(
            qtype,
            grade.method,
            fallback_reason=grade.fallback_reason,
        )
    elif qtype in ("choice", "short"):
        is_correct = answer_match(answer, expected=expected, qtype=qtype).is_correct
        from services.grading_observability import record_grading

        record_grading(qtype, "objective_deterministic")
    else:
        return {"error": f"unsupported qtype: {qtype}"}

    if not is_correct and qtype in ("fill", "short"):
        # 英语缩写感知等价补判（MNEME_ENGLISH_ANSWER_FORMS，默认开）：只把英语上等价的作答
        # （He's finished = He has finished）从错改对；数学 / 非英语题恒不触发，门控不变。
        from services.english_check_service import english_equivalent_answer

        is_correct = english_equivalent_answer(answer, expected)

    # guard：确定性判分由 core 产出（origin=core），杜绝 agent 伪造 deterministic
    enforce("deterministic", None, origin="core")

    # 写既有真相源（BKT/FSRS/kc_mastery/interaction_events），满足 DoD 铁律
    from services.cognitive_service import process_interaction

    await process_interaction(
        db,
        student_id=student_id,
        kc_id=kc_id,
        is_correct=is_correct,
        question_type=qtype,
        source="quick",
        student_answer=answer,
        correct_answer=expected,
        time_spent_seconds=time_spent_seconds,
    )
    await gate_store.clear_pending(db, student_id=student_id, question_id=question_id)
    await _record_mcp_attempt(
        student_id=student_id,
        pending=pending,
        answer=answer,
        is_correct=is_correct,
        grader="kernel" if qtype in ("solve", "fill") else "rule",
        time_spent_seconds=time_spent_seconds,
    )
    return {
        "graded": True,
        "is_correct": is_correct,
        "verdict_source": "deterministic",
        "kc_id": kc_id,
    }


async def tool_report_result(
    db: AsyncSession,
    *,
    student_id: uuid.UUID,
    kc_id: str,
    question_id: Optional[str],
    is_correct: bool,
    verdict_source: str,
    evidence: Optional[dict] = None,
    response_time_ms: Optional[int] = None,
    model_id: Optional[str] = None,
) -> dict:
    """agent 上报裁决（定性主路径）。guard 先于任何写；按 gate_type 分流落库。

    - guard(origin=agent)：agent 不得 deterministic；llm_verified 必须带 evidence。
    - llm_verified → 落 gate.evidence 得 evidence_ref。
    - qualitative KC → upsert gate.qualitative_mastery；quantitative KC → 既有 process_interaction。
    """
    # llm_verified 必须带 evidence 内容（DoD：无 evidence 的 llm_verified 被拒）——
    # 在生成 evidence_ref / 任何写入之前判，保证零写入。
    if verdict_source == "llm_verified":
        if not evidence:
            raise GuardRejection("llm_verified 必须包含 evidence")
        evidence_ref: Optional[str] = uuid.uuid4().hex
    else:
        evidence_ref = None

    # 三拒（含 agent+deterministic 拒绝、source 合法性、llm_verified 需 evidence_ref）
    enforce(verdict_source, evidence_ref, origin="agent")

    if verdict_source == "llm_verified":
        await gate_store.save_evidence(
            db,
            evidence_ref=evidence_ref,  # type: ignore[arg-type]
            student_id=student_id,
            kc_id=kc_id,
            verdict=evidence,  # type: ignore[arg-type]
            model_id=model_id,
        )

    gate_type = await gate_store.resolve_gate_type(db, kc_id)
    if gate_type == gate_store.QUALITATIVE:
        await gate_store.upsert_qualitative_mastery(
            db,
            student_id=student_id,
            kc_id=kc_id,
            passed=is_correct,
            evidence_ref=evidence_ref,
        )
    else:
        # 量化 KC 经 LLM 裁决（如确定性 unsure 的短答）→ 既有 process_interaction
        from services.cognitive_service import process_interaction

        await process_interaction(
            db,
            student_id=student_id,
            kc_id=kc_id,
            is_correct=is_correct,
            question_type="open",
            source="quick",
            time_spent_seconds=(response_time_ms // 1000 if response_time_ms else None),
        )

    if question_id:
        await gate_store.clear_pending(
            db, student_id=student_id, question_id=question_id
        )

    return {
        "recorded": True,
        "kc_id": kc_id,
        "gate_type": gate_type,
        "passed": is_correct,
        "evidence_ref": evidence_ref,
    }


# ── HTTP 端点 ───────────────────────────────────────────────────────────────


class GetPathReq(BaseModel):
    student_id: uuid.UUID


class NextObjectiveReq(BaseModel):
    student_id: uuid.UUID
    kc_ids: list[str]
    now: Optional[float] = None


class GenerateQuizReq(BaseModel):
    student_id: uuid.UUID
    kc_ids: Optional[list[str]] = None
    size: int = 10
    difficulty_curve: DifficultyCurve = "ascending"
    exclude_mastered: bool = True


class GetKCInfoReq(BaseModel):
    kc_id: str


class ListBooksReq(BaseModel):
    pass


class GetBookReq(BaseModel):
    book_id: str


class SolveProblemReq(BaseModel):
    problem_text: str


class VisualizeConceptReq(BaseModel):
    concept_text: str


class ListPersonasReq(BaseModel):
    pass


class GetPersonaReq(BaseModel):
    slug: str


class RecallMemoryReq(BaseModel):
    student_id: uuid.UUID
    topic: Optional[str] = None


class RememberEpisodeReq(BaseModel):
    student_id: uuid.UUID
    kind: str
    content: dict
    session_id: Optional[str] = None


class SearchKnowledgeBaseReq(BaseModel):
    query: str
    top_k: int = 5


class SearchTextbookKnowledgeReq(BaseModel):
    kc_id: Optional[str] = None
    query: Optional[str] = None
    top_k: int = 3


class GetReviewQueueReq(BaseModel):
    student_id: uuid.UUID
    kc_ids: list[str]
    now: Optional[float] = None


class GetWrongbookPriorityQueueReq(BaseModel):
    student_id: uuid.UUID
    limit: int = 50



class GetExamSheetReq(BaseModel):
    student_id: uuid.UUID
    sheet_id: str


class GetAnimatedExplanationReq(BaseModel):
    student_id: uuid.UUID
    spec_id: str

class GetPhysicsModelReq(BaseModel):
    student_id: uuid.UUID
    model_id: str


class RequestQuestionReq(BaseModel):
    student_id: uuid.UUID
    kc_id: str
    # 家长/管理员指派小测（GenerateQuiz 返回）的 quiz_token：卷内 KC 不受路径锁约束。
    quiz_token: Optional[str] = None


class CheckMasteryReq(BaseModel):
    student_id: uuid.UUID
    kc_id: str


class PoseQuestionReq(BaseModel):
    student_id: uuid.UUID
    kc_id: str
    question_id: str
    prompt: str
    expected: Optional[str] = None
    qtype: str


class SubmitAnswerReq(BaseModel):
    student_id: uuid.UUID
    question_id: str
    answer: str
    time_spent_seconds: Optional[int] = None


class ReportResultReq(BaseModel):
    student_id: uuid.UUID
    kc_id: str
    question_id: Optional[str] = None
    is_correct: bool
    verdict_source: str
    evidence: Optional[dict] = None
    response_time_ms: Optional[int] = None
    model_id: Optional[str] = None


@router.post("/GetPath")
async def mcp_get_path(
    req: GetPathReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_path(db, req.student_id)


@router.post("/GenerateQuiz")
async def mcp_generate_quiz(
    req: GenerateQuizReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    r = await tool_generate_quiz(
        db,
        req.student_id,
        kc_ids=req.kc_ids,
        size=req.size,
        difficulty_curve=req.difficulty_curve,
        exclude_mastered=req.exclude_mastered,
    )
    if current_user.id != req.student_id and r.get("kc_sequence"):
        # 他人（绑定家长/管理员）指派的小测：附 quiz_token，学生逐题 RequestQuestion
        # 带上即不受掌握路径锁约束。学生给自己组卷不发（否则锁可被自签绕过）。
        from services.path_lock_service import issue_quiz_token

        r["quiz_token"] = issue_quiz_token(
            req.student_id, list(r["kc_sequence"]), current_user.id
        )
    return r


@router.post("/NextObjective")
async def mcp_next_objective(
    req: NextObjectiveReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_next_objective(db, req.student_id, req.kc_ids, req.now)


@router.post("/GetKCInfo")
async def mcp_get_kc_info(
    req: GetKCInfoReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    # 非学生数据（KC 名/rubric），但仍要求登录：/mcp 已公网，统一"须登录"闸门。
    return await tool_get_kc_info(db, req.kc_id)


@router.post("/ListBooks")
async def mcp_list_books(
    req: ListBooksReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    # 非学生数据（书是全体学生共享内容），仍要求登录：/mcp 已公网，统一"须登录"闸门。
    return await tool_list_books(db)


@router.post("/GetBook")
async def mcp_get_book(
    req: GetBookReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    return await tool_get_book(db, req.book_id)


@router.post("/SolveProblem")
async def mcp_solve_problem(
    req: SolveProblemReq,
    current_user: User = Depends(get_current_user),
) -> dict:
    # 无 DB 依赖（纯计算 + LLM），仍要求登录：/mcp 已公网，统一"须登录"闸门。
    result = await tool_solve_problem(req.problem_text)
    from services.question_record_service import record_question

    await record_question(
        student_id=getattr(current_user, "id", None),
        source="solver",
        question_text=req.problem_text,
        correct_answer=str(result.get("answer") or "") or None,
        grader="kernel" if result.get("solvable") else None,
        meta={"tool": "solve_problem", "kernel": result.get("kernel"), "solvable": result.get("solvable")},
    )
    return result


@router.post("/VisualizeConcept")
async def mcp_visualize_concept(
    req: VisualizeConceptReq,
    current_user: User = Depends(get_current_user),
) -> dict:
    # 无 DB 依赖（纯计算 + LLM），仍要求登录：/mcp 已公网，统一"须登录"闸门。
    return await tool_visualize_concept(req.concept_text)


@router.post("/ListPersonas")
async def mcp_list_personas(
    req: ListPersonasReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    # 非学生数据（人格模板是全局固定预设），但仍要求登录：/mcp 已公网，统一"须登录"闸门。
    return await tool_list_personas(db)


@router.post("/GetPersona")
async def mcp_get_persona(
    req: GetPersonaReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    return await tool_get_persona(db, req.slug)


@router.post("/RecallMemory")
async def mcp_recall_memory(
    req: RecallMemoryReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_recall_memory(db, req.student_id, req.topic)


@router.post("/RememberEpisode")
async def mcp_remember_episode(
    req: RememberEpisodeReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _ensure_student_self(current_user, req.student_id)
    return await tool_remember_episode(
        db,
        req.student_id,
        kind=req.kind,
        content=req.content,
        session_id=req.session_id,
    )


@router.post("/SearchKnowledgeBase")
async def mcp_search_knowledge_base(
    req: SearchKnowledgeBaseReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    # 非学生数据（共享知识库检索）——只要求登录（同 ListPersonas 惯例）；db 仅用于
    # Stratum 空时回落 Knowledge Hub 教材检索（只读）。
    return await tool_search_knowledge_base(req.query, req.top_k, db=db)


@router.post("/SearchTextbookKnowledge")
async def mcp_search_textbook_knowledge(
    req: SearchTextbookKnowledgeReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    # 非学生数据（教材内容检索，Mneme 自建 Knowledge Hub）——只要求登录。
    return await tool_search_textbook_knowledge(
        db, kc_id=req.kc_id, query=req.query, top_k=req.top_k
    )


@router.post("/CheckMastery")
async def mcp_check_mastery(
    req: CheckMasteryReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_check_mastery(db, req.student_id, req.kc_id)


@router.post("/GetReviewQueue")
async def mcp_get_review_queue(
    req: GetReviewQueueReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_review_queue(db, req.student_id, req.kc_ids, req.now)


@router.post("/GetWrongbookPriorityQueue")
async def mcp_get_wrongbook_priority_queue(
    req: GetWrongbookPriorityQueueReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_wrongbook_priority_queue(db, req.student_id, req.limit)


@router.post("/GetExamSheet")
async def mcp_get_exam_sheet(
    req: GetExamSheetReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_exam_sheet(db, req.student_id, req.sheet_id)


@router.post("/GetPhysicsModel")
async def mcp_get_physics_model(
    req: GetPhysicsModelReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_physics_model(db, req.model_id)


@router.post("/GetAnimatedExplanation")
async def mcp_get_animated_explanation(
    req: GetAnimatedExplanationReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_animated_explanation(db, req.student_id, req.spec_id)


@router.post("/RequestQuestion")
async def mcp_request_question(
    req: RequestQuestionReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _ensure_student_self(current_user, req.student_id)
    # 服务端掌握路径锁：学习者自发的新学习不能越过 current 去请求 locked KC 的题。
    # 复习/练习/错题/收藏/已作答/不在路径上始终放行；env MNEME_PATH_LOCK=0 关闭。
    from services.path_lock_service import check_path_lock

    decision = await check_path_lock(
        db, req.student_id, req.kc_id, quiz_token=req.quiz_token
    )
    if not decision.allowed:
        raise HTTPException(status_code=403, detail=decision.rejection_detail())
    r = await tool_request_question(db, req.student_id, req.kc_id)
    await db.commit()
    return r


@router.post("/PoseQuestion")
async def mcp_pose_question(
    req: PoseQuestionReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _ensure_student_self(current_user, req.student_id)
    r = await tool_pose_question(
        db,
        student_id=req.student_id,
        kc_id=req.kc_id,
        question_id=req.question_id,
        prompt=req.prompt,
        expected=req.expected,
        qtype=req.qtype,
    )
    await db.commit()
    return r


@router.post("/SubmitAnswer")
async def mcp_submit_answer(
    req: SubmitAnswerReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _ensure_student_self(current_user, req.student_id)
    try:
        r = await tool_submit_answer(
            db,
            student_id=req.student_id,
            question_id=req.question_id,
            answer=req.answer,
            time_spent_seconds=req.time_spent_seconds,
        )
        await db.commit()
        return r
    except GuardRejection as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ReportResult")
async def mcp_report_result(
    req: ReportResultReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _ensure_student_self(current_user, req.student_id)
    pending_snapshot = None
    if req.question_id:
        try:
            pending_snapshot = await gate_store.get_pending(
                db, student_id=req.student_id, question_id=req.question_id
            )
        except Exception:  # noqa: BLE001 — 只为记录取题面，取不到不影响上报
            pending_snapshot = None
    try:
        r = await tool_report_result(
            db,
            student_id=req.student_id,
            kc_id=req.kc_id,
            question_id=req.question_id,
            is_correct=req.is_correct,
            verdict_source=req.verdict_source,
            evidence=req.evidence,
            response_time_ms=req.response_time_ms,
            model_id=req.model_id,
        )
        await db.commit()
        from services.question_record_service import record_question

        await record_question(
            student_id=req.student_id,
            source="mcp",
            question_text=(pending_snapshot or {}).get("prompt"),
            kc_ids=[req.kc_id],
            question_ref=req.question_id,
            correct_answer=(pending_snapshot or {}).get("expected") or None,
            is_correct=req.is_correct,
            grader="llm" if "llm" in (req.verdict_source or "") else "rule",
            duration_ms=req.response_time_ms,
            auto_wrong_book=bool((pending_snapshot or {}).get("prompt")),
            meta={"verdict_source": req.verdict_source, "reported": True},
        )
        return r
    except GuardRejection as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


class BindPartnerChannelReq(BaseModel):
    student_id: uuid.UUID
    channel: str
    target: str  # 群 webhook URL


async def tool_bind_partner_channel(
    db: AsyncSession, student_id: uuid.UUID, channel: str, target: str
) -> dict:
    """绑定/更新学生的 Partner 推送渠道目标（群 webhook URL，W5 A1/A4）。

    渠道必须在注册表里且已激活（W5 v1 只有 wecom/feishu）——未激活渠道直接
    拒绝，不写入用不了的绑定。
    """
    meta = CHANNEL_REGISTRY.get(channel)
    if meta is None or not meta.active:
        raise HTTPException(status_code=400, detail=f"channel {channel!r} 不可用")

    await db.execute(
        text(
            "INSERT INTO agent.partner_channel_bindings "
            "(student_id, channel, target, enabled) "
            "VALUES (:sid, :ch, :target, true) "
            "ON CONFLICT (student_id, channel) "
            "DO UPDATE SET target = :target, enabled = true"
        ),
        {"sid": student_id, "ch": channel, "target": target},
    )
    return {"student_id": str(student_id), "channel": channel, "bound": True}


@router.post("/BindPartnerChannel")
async def mcp_bind_partner_channel(
    req: BindPartnerChannelReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _ensure_student_self(current_user, req.student_id)

    from obase.audit_log import log_usage
    from obase.user_grants import is_tool_authorized

    if not await is_tool_authorized(
        db, req.student_id, "BindPartnerChannel", actor=current_user
    ):
        raise HTTPException(status_code=403, detail="未获授权使用 Partners 渠道绑定")

    r = await tool_bind_partner_channel(db, req.student_id, req.channel, req.target)
    await log_usage(
        db,
        actor=current_user,
        action="bind_partner_channel",
        resource_type="partner_channel",
        resource_id=req.channel,
    )
    await db.commit()
    return r


class GetUserGrantReq(BaseModel):
    student_id: uuid.UUID


@router.post("/GetUserGrant")
async def mcp_get_user_grant(
    req: GetUserGrantReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """查看某学生的工具/模型授权——admin 可查任何人，非 admin 只能查自己/自己
    绑定的孩子（W5 Part B MB-1：per-user 隔离）。"""
    from obase.admin_identity import is_admin
    from obase.user_grants import get_grant

    if not is_admin(current_user):
        await _ensure_student_access(db, current_user, req.student_id)
    return await get_grant(db, req.student_id)


class SetUserGrantReq(BaseModel):
    student_id: uuid.UUID
    enabled_tools: Optional[list[str]] = None
    allowed_models: Optional[list[str]] = None


@router.post("/SetUserGrant")
async def mcp_set_user_grant(
    req: SetUserGrantReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """设置某学生的工具/模型授权——只有 admin 能调用（W5 Part B MB-2）。"""
    from obase.audit_log import log_admin_action
    from obase.user_grants import GrantNotAuthorizedError, set_grant

    try:
        r = await set_grant(
            db,
            admin_user=current_user,
            student_id=req.student_id,
            enabled_tools=req.enabled_tools,
            allowed_models=req.allowed_models,
        )
    except GrantNotAuthorizedError as e:
        raise HTTPException(status_code=403, detail=str(e))

    await log_admin_action(
        db,
        admin_user=current_user,
        action="set_user_grant",
        target_student_id=req.student_id,
        extra={
            "enabled_tools": req.enabled_tools,
            "allowed_models": req.allowed_models,
        },
    )
    await db.commit()
    return r


class GetAuditLogReq(BaseModel):
    student_id: uuid.UUID
    limit: int = 100


@router.post("/GetAuditLog")
async def mcp_get_audit_log(
    req: GetAuditLogReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """查看某学生的操作审计——admin 可查任何人，非 admin 只能查自己/自己绑定
    的孩子（W5 Part B MB-1：per-user 隔离）。"""
    from obase.admin_identity import is_admin
    from obase.audit_log import get_audit_log

    if not is_admin(current_user):
        await _ensure_student_access(db, current_user, req.student_id)
    return {"entries": await get_audit_log(db, req.student_id, limit=req.limit)}


# ---------------------------------------------------------------------------
# 词汇增强层（词根词缀 + 象形9000）
# ---------------------------------------------------------------------------


async def tool_get_word_enrichment(db: AsyncSession, word: str) -> dict:
    """取一个词的增强层：词根词缀分解（含可信档位）+ 象形9000 词条。

    两者都是**全体学生共享的参考内容**（与 books 同性质），不含学生数据，
    故只需登录，不做 per-student 授权。

    档位是关键：379 条词缀分解的权威来源只是散文里「词根/前缀/后缀」的标注，
    不是历史语言学（散文自身就常把词干/后缀写成「词根」：careless→less、
    chinese→ese）。故返回 `is_source_bearing` 供展示层区分「可当词源讲」与
    「只是记忆联想」，`should_display=False` 的（disputed，与参考表冲突）
    前端应默认不展示。
    """
    from services.vocab_affixes import STATUS_MNEMONIC_ASSOCIATION, affix_payload

    w = word.strip().lower()
    if not w or len(w) > 64:
        raise ValueError("word 非法")

    row = (
        await db.execute(
            text("""
        SELECT v.id, v.word, v.meaning_cn, v.pos,
               a.prefix, a.root, a.suffix, a.meaning_cn, a.origin,
               a.source, a.confidence, a.etymology_status
        FROM vocabulary_items v
        LEFT JOIN vocabulary_affixes a ON a.vocabulary_item_id = v.id
        WHERE lower(v.word) = :w
        LIMIT 1
    """),
            {"w": w},
        )
    ).first()
    if row is None:
        return {"word": w, "found": False, "affix": None, "xiangxing": None}

    affix = None
    if row.prefix or row.root or row.suffix:
        affix = affix_payload(
            prefix=row.prefix,
            root=row.root,
            suffix=row.suffix,
            meaning_cn=row.meaning_cn,
            origin=row.origin,
            source=row.source,
            confidence=row.confidence,
            etymology_status=row.etymology_status or STATUS_MNEMONIC_ASSOCIATION,
        )

    xr = (
        await db.execute(
            text("""
        SELECT x.ipa_ascii, x.pos, x.meaning_cn, x.example_en, x.example_cn,
               x.source_volume, x.ownership_verified
        FROM vocabulary_xiangxing x
        WHERE x.vocabulary_item_id = :vid
        LIMIT 1
    """),
            {"vid": row.id},
        )
    ).first()
    xiangxing = None
    if xr is not None:
        xiangxing = {
            # 粗 ASCII 转写（['erb]、[e'bav]），不是标准 IPA —— 前端不能与
            # vocabulary_items 的 ARPAbet 混渲染。字段名 ipa_ascii 已在区分。
            "ipa_ascii": xr.ipa_ascii,
            "pos": xr.pos,
            "meaning_cn": xr.meaning_cn,
            "example_en": xr.example_en,
            "example_cn": xr.example_cn,
            "source_volume": xr.source_volume,
            # false = 归属未能经例句交叉验证（多为 OCR 形近字），前端应标注或降级
            "ownership_verified": bool(xr.ownership_verified),
        }

    return {
        "word": row.word,
        "found": True,
        "meaning_cn": row.meaning_cn,
        "pos": row.pos,
        "affix": affix,
        "xiangxing": xiangxing,
    }


class GetWordEnrichmentReq(BaseModel):
    word: str


@router.post("/GetWordEnrichment")
async def mcp_get_word_enrichment(
    req: GetWordEnrichmentReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """共享参考内容（与 books 同性质），只需登录，不做 per-student 授权。"""
    return await tool_get_word_enrichment(db, req.word)


# ---------------------------------------------------------------------------
# 词汇记忆引擎（MemoryNode 生成 + FSRS 复习阶梯）
# ---------------------------------------------------------------------------


async def tool_generate_memory_node(
    db: AsyncSession,
    vocabulary_item_id: str,
    *,
    persist: bool = False,
    learner_confused_with: str | None = None,
) -> dict:
    """生成一个词的 MemoryNode：Context Retriever → LLM → Quality Verifier → 装配。

    顺序不可颠倒（MNEME_CORE3000_MEMORY_ENGINE_P0_SPEC.md §2）：先把**真实语境句**
    取出来再让 LLM 做联想，而不是让 LLM 凭空虚构一个词的记忆。

    `learner_confused_with` 是学习者自报的混淆词（spec §九）。给了就会**提升为
    最高优先级**：进 llm_entry，prompt 要求把它排在易混清单第一位，且不受
    「必须在确定性候选内」的限制（那是学生自己的经验）。

    `persist=False`（默认）只返回结果不落库 —— 生成是花钱的，落库是对全体学生
    生效的，两个都不该默认发生。落库只写 `vocabulary_memory_nodes` 一行，**不碰
    KCMastery**：掌握度只能经 SubmitAnswer 写路径产生。

    Returns
    -------
    dict
        ``{memory_input, node, report, row, persisted}``。``node`` 为 None 表示
        LLM 输出未过契约（该词本轮跳过，不是失败重试的依据）。
    """
    from obase.provider_registry import ProviderRegistry
    from oprim._vocab_memory_generate import generate_memory_nodes
    from services.providers.setup import configure_llm_providers
    from services.vocab_context import load_memory_input, resolve_family
    from services.vocab_memory import build_memory_node, verify_memory_node

    if not vocabulary_item_id or len(vocabulary_item_id) > 100:
        raise ValueError("vocabulary_item_id 非法")

    # spec §九：学习者自报「我总把 X 和 Y 搞混」时，该信息提升为最高优先级 ——
    # 传下去进 llm_entry，prompt 要求把它排在易混清单第一位。空白视同未提出。
    _conf = (learner_confused_with or "").strip() or None
    memory_input = await load_memory_input(
        db, vocabulary_item_id, learner_confused_with=_conf
    )
    configure_llm_providers()
    caller = ProviderRegistry.get().llm("default")
    model = getattr(caller, "model", None) or "unknown"

    try:
        results = await generate_memory_nodes([memory_input["llm_entry"]], caller=caller)
    except Exception as exc:  # noqa: BLE001 — 统一翻译成「LLM 不可用」
        raise LlmUnavailableError(
            "文本 LLM 不可用：已按顺序尝试 "
            f"{getattr(caller, 'models', None) or [getattr(caller, 'model', '?')]}，"
            f"全部失败（{type(exc).__name__}）。这不是重试能解决的——"
            "请查 GET /health/providers?deep=1 的 llm_model_candidates / "
            "llm_reachable_detail，以及上游网关的 provider 健康（额度 402 / key 403 / 配额 429）。",
            candidates=list(getattr(caller, "models", None) or []),
        ) from exc
    raw = results[0] if results else None
    # oprim 在失败时返回带 __failed__ 的诊断 dict（区分「被 max_tokens 截断」与
    # 「JSON 解析失败」）。必须先摘出来，否则会被当成节点去装配。
    fail_reason = None
    node = raw
    if isinstance(raw, dict) and raw.get("__failed__"):
        fail_reason = raw.get("reason")
        node = None
    elif raw is None:
        fail_reason = "LLM 未返回任何内容"
    if node is None:
        return {
            "memory_input": memory_input,
            "node": None,
            "report": None,
            "row": None,
            "persisted": False,
            "reason": f"LLM 输出未满足契约，本词跳过：{fail_reason}",
        }

    family_resolved = await resolve_family(
        db, [f.get("word", "") for f in (node.get("family") or [])]
    )
    # 易混词走与 family 一样的两道工序：先用**确定性候选**给模型当清单
    # （load_memory_input 已放进 llm_entry），再用库内检索把落库的那份收窄到
    # 「真实存在且在候选内」。不查库直接落模型输出 = 把编造的对照词写进库。
    confusable_candidates = list(memory_input["llm_entry"].get("confusable_candidates") or [])
    learner_conf = (memory_input["llm_entry"].get("learner_confused_with") or "").strip()
    confusable_resolved = await resolve_family(
        db,
        [
            c.get("word", "")
            for c in (node.get("confusables") or [])
            if isinstance(c, dict) and (c.get("word") or "").strip()
        ],
    )
    # 只保留在候选内的（学习者自报的那个词可能不在库内/候选内，它由门禁单独放行）
    _allowed = {str(c.get("word", "")).strip().lower() for c in confusable_candidates}
    _allowed.add(learner_conf.lower())
    confusable_resolved = [
        r for r in confusable_resolved if str(r.get("word", "")).strip().lower() in _allowed
    ]
    report = verify_memory_node(
        node,
        memory_input=memory_input,
        family_resolved=family_resolved,
        confusable_candidates=confusable_candidates,
    )
    row = build_memory_node(
        node,
        memory_input=memory_input,
        report=report,
        family_resolved=family_resolved,
        generation_model=model,
        confusable_resolved=confusable_resolved,
    )

    persisted = False
    if persist:
        await _upsert_memory_node(db, row)
        persisted = True

    return {
        "memory_input": memory_input,
        "node": node,
        "report": report.to_payload(),
        "row": row,
        "persisted": persisted,
    }


_UPSERT_MEMORY_NODE_SQL = text(
    """
INSERT INTO vocabulary_memory_nodes
    (vocabulary_item_id, tier, core_image, semantic_core, scene, family_network,
     sound_hook, spelling_hook, recall_question, answer, image_prompt,
     animation_candidate, animation_scene, context_tier, context_evidence,
     context_absence_reason, confusable_words, generation_model,
     generation_version, quality_score, verified)
VALUES
    (:vocabulary_item_id, :tier, :core_image, CAST(:semantic_core AS jsonb), :scene,
     CAST(:family_network AS jsonb), :sound_hook, :spelling_hook, :recall_question,
     :answer, :image_prompt, :animation_candidate, :animation_scene, :context_tier,
     CAST(:context_evidence AS jsonb), :context_absence_reason,
     CAST(:confusable_words AS jsonb), :generation_model,
     :generation_version, :quality_score, :verified)
ON CONFLICT (vocabulary_item_id) DO UPDATE SET
    tier = EXCLUDED.tier,
    core_image = EXCLUDED.core_image,
    semantic_core = EXCLUDED.semantic_core,
    scene = EXCLUDED.scene,
    family_network = EXCLUDED.family_network,
    confusable_words = EXCLUDED.confusable_words,
    sound_hook = EXCLUDED.sound_hook,
    spelling_hook = EXCLUDED.spelling_hook,
    recall_question = EXCLUDED.recall_question,
    answer = EXCLUDED.answer,
    image_prompt = EXCLUDED.image_prompt,
    animation_candidate = EXCLUDED.animation_candidate,
    animation_scene = EXCLUDED.animation_scene,
    context_tier = EXCLUDED.context_tier,
    context_evidence = EXCLUDED.context_evidence,
    context_absence_reason = EXCLUDED.context_absence_reason,
    generation_model = EXCLUDED.generation_model,
    generation_version = EXCLUDED.generation_version,
    quality_score = EXCLUDED.quality_score,
    verified = EXCLUDED.verified,
    updated_at = now()
RETURNING (xmax = 0) AS inserted
"""
)


async def _upsert_memory_node(db: AsyncSession, row: dict) -> None:
    """按 vocabulary_item_id upsert（绝不按 word —— word 在本表不唯一）。

    重复生成同一词是**覆盖**而非追加：一张卡只能有一套记忆，否则复习时露出的
    内容会前后不一致。
    """
    import json

    params = dict(row)
    params["semantic_core"] = json.dumps(row["semantic_core"], ensure_ascii=False)
    params["family_network"] = json.dumps(row["family_network"], ensure_ascii=False)
    params["context_evidence"] = json.dumps(row["context_evidence"], ensure_ascii=False)
    # 新增 JSONB 列时**必须**在这里补一行 json.dumps：漏了不会在导入时报错，
    # 而是等到真落库那一刻抛 asyncpg 的「'list' object has no attribute 'encode'」。
    params["confusable_words"] = json.dumps(
        row.get("confusable_words") or [], ensure_ascii=False
    )
    await db.execute(_UPSERT_MEMORY_NODE_SQL, params)


async def tool_get_memory_node(
    db: AsyncSession,
    vocabulary_item_id: str,
    *,
    stage: Optional[str] = None,
    expanded: int = 0,
    student_id: Optional[uuid.UUID] = None,
) -> dict:
    """取一个词的 MemoryNode + FSRS 复习阶梯。

    `expanded` 让愿意深挖的学生每次多揭一层（人决策：首次全展开，之后分层，
    想多看可以主动多看），但**不改变 FSRS 调度**。传 `student_id` 时按该学生的
    fsrs_card_json 推阶段；不给则按首次（learning，全展开）。
    """
    from services.vocab_context import _affix, _collocations  # noqa: PLC0415
    from services.vocab_memory import render_review_ladder

    if not vocabulary_item_id or len(vocabulary_item_id) > 100:
        raise ValueError("vocabulary_item_id 非法")
    if expanded < 0 or expanded > 4:
        raise ValueError("expanded 必须在 0..4")

    row = (
        await db.execute(
            text(
                """
        SELECT m.*, v.word, v.pos, v.meaning_cn
        FROM vocabulary_memory_nodes m
        JOIN vocabulary_items v ON v.id = m.vocabulary_item_id
        WHERE m.vocabulary_item_id = :vid
        LIMIT 1
        """
            ),
            {"vid": vocabulary_item_id},
        )
    ).first()
    if row is None:
        return {"found": False, "vocabulary_item_id": vocabulary_item_id}

    card = None
    if student_id is not None:
        from services.vocab_memory import vocab_kc

        card = (
            await db.execute(
                text(
                    """
            SELECT fsrs_card_json FROM kc_mastery
            WHERE student_id = :sid AND knowledge_point = :kp
            """
                ),
                {"sid": student_id, "kp": vocab_kc(vocabulary_item_id)},
            )
        ).scalar()

    node = {
        "vocabulary_item_id": row.vocabulary_item_id,
        "core_image": row.core_image,
        "semantic_core": row.semantic_core,
        "scene": row.scene,
        "family_network": row.family_network,
        "confusable_words": row.confusable_words,
        "sound_hook": row.sound_hook,
        "spelling_hook": row.spelling_hook,
        "recall_question": row.recall_question,
        "answer": row.answer,
        "image_prompt": row.image_prompt,
        "animation_candidate": row.animation_candidate,
        "context_evidence": row.context_evidence,
        "quality_score": row.quality_score,
        "verified": row.verified,
    }
    affix = await _affix(db, vocabulary_item_id)
    ladder = render_review_ladder(
        node,
        stage=stage,
        card=card,
        expanded=expanded,
        facts={
            "word_origin": affix,
            "collocations": await _collocations(db, vocabulary_item_id),
        },
    )
    return {
        "found": True,
        "word": row.word,
        "pos": row.pos,
        "meaning_cn": row.meaning_cn,
        "tier": row.tier,
        "context_tier": row.context_tier,
        "context_absence_reason": row.context_absence_reason,
        "quality_score": row.quality_score,
        "verified": row.verified,
        "generation_model": row.generation_model,
        "generation_version": row.generation_version,
        "ladder": ladder,
    }


class GenerateMemoryNodeReq(BaseModel):
    vocabulary_item_id: str
    persist: bool = False


@router.post("/GenerateMemoryNode")
async def mcp_generate_memory_node(
    req: GenerateMemoryNodeReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """生成记忆节点。**落库需 admin** —— 它是对全体学生共享的参考内容。

    只生成不落库（persist=false）任何登录用户都能做；落库会改变所有学生看到的
    复习卡内容，故按 W5 Part B 的 deny-by-default 判 admin。
    """
    if req.persist:
        from obase.admin_identity import is_admin

        if not is_admin(current_user):
            raise HTTPException(status_code=403, detail="落库记忆节点需要 admin 权限")
    try:
        result = await tool_generate_memory_node(
            db, req.vocabulary_item_id, persist=req.persist
        )
    except LlmUnavailableError as exc:
        # 生成必须有真模型；没有就明说缺什么，别用桩数据或静默半成品顶上
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    if result.get("persisted"):
        from obase.audit_log import log_usage

        await log_usage(
            db,
            actor=current_user,
            action="generate_memory_node",
            resource_type="vocabulary_memory_node",
            resource_id=req.vocabulary_item_id,
        )
        await db.commit()
    return result


class GetMemoryNodeReq(BaseModel):
    vocabulary_item_id: str
    stage: Optional[str] = None
    expanded: int = 0
    student_id: Optional[uuid.UUID] = None


@router.post("/GetMemoryNode")
async def mcp_get_memory_node(
    req: GetMemoryNodeReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """取记忆节点与复习阶梯。共享参考内容，只需登录。

    传 `student_id` 时按该学生卡片状态推阶段，故需 per-student 授权
    （与 GetWordEnrichment 不同：那个不涉及任何学生数据，这个要读 KCMastery）。
    """
    if req.student_id is not None and req.student_id != current_user.id:
        await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_memory_node(
        db,
        req.vocabulary_item_id,
        stage=req.stage,
        expanded=req.expanded,
        student_id=req.student_id,
    )


# ── GetMasteryPath：学习者可见的掌握路径（mastery_path omodul 的首个服务层调用方）──
# 纯派生/只读（AC.1 定案：advance 零持久化写入）。路径序 = GetPath（章节序）；
# 每个 KC 的状态完全由既有内核 is_mastered（经 map_summary）判定，**不由 LLM 决定**：
#   mastered —— is_mastered 为真；
#   current  —— 路径中第一个未过门的 KC（= next_objective 优先级 3 的那个），唯一可学；
#   locked   —— current 之后的未过门 KC：current 过门前不开放。
# review_due 标记 FSRS 到期复习（复习不受锁约束，复习的本就是已学过的 KC）。


async def tool_get_mastery_path(
    db: AsyncSession, student_id: uuid.UUID, now: Optional[float] = None
) -> dict:
    from mneme_core.domain.omodul.mastery_path import (
        MasteryPathConfig,
        MasteryPathInput,
        mastery_path,
    )

    path = await tool_get_path(db, student_id)
    kc_ids: list[str] = path["kc_ids"]
    base: dict[str, Any] = {"textbook_id": path["textbook_id"]}
    if not kc_ids:
        return {
            **base,
            "status": "empty",
            "nodes": [],
            "current_kc_id": None,
            "next": None,
            "total_mastered": 0,
            "total_kps": 0,
            "pending_review_count": 0,
        }

    ts = now or time.time()
    prog = await build_learning_progress(db, student_id, kc_ids)
    result = mastery_path(
        MasteryPathConfig(), MasteryPathInput(progress=prog, now=ts), None
    )
    if result["status"] != "completed" or result["findings"] is None:
        return {**base, "status": "failed", "error": result["error"], "nodes": []}

    findings = result["findings"]
    due = {t.knowledge_point_id for t in due_reviews(prog.review_queue, ts)}
    nodes: list[dict] = []
    current_kc_id: Optional[str] = None
    for module in findings["modules"]:
        for kp in module["knowledge_points"]:
            if kp["mastered"]:
                state = "mastered"
            elif current_kc_id is None:
                state = "current"
                current_kc_id = kp["id"]
            else:
                state = "locked"
            nodes.append(
                {
                    "kc_id": kp["id"],
                    "name": kp["name"],
                    "kc_type": kp["type"],
                    "state": state,
                    "n_obs": kp["n_obs"],
                    "review_due": kp["id"] in due,
                }
            )
    nxt = findings["next"]
    return {
        **base,
        "status": "completed",
        "nodes": nodes,
        "current_kc_id": current_kc_id,
        "next": {
            "action": nxt["action"],
            "kc_id": nxt["kc_id"],
            "kc_name": nxt["kc_name"],
        },
        "total_mastered": findings["total_mastered"],
        "total_kps": findings["total_kps"],
        "pending_review_count": findings["pending_review_count"],
    }


class GetMasteryPathReq(BaseModel):
    student_id: uuid.UUID
    now: Optional[float] = None


@router.post("/GetMasteryPath")
async def mcp_get_mastery_path(
    req: GetMasteryPathReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_mastery_path(db, req.student_id, req.now)


# ---------------------------------------------------------------- 先修回溯诊断（cn-math-taxonomy）
# 共享知识图 + 客户端持有的无状态会话。授权：services.tool_grants（学生默认放行，admin
# 可经 SetUserGrant 白名单收紧；家长需显式授权）。诊断结论不是 P(L)；学生本人的每道
# 自动判题作答经 prereq_mastery_writeback 登记 pending → tool_submit_answer（SubmitAnswer
# 唯一写路径），逐题回写 BKT/FSRS。自评（result=correct/wrong/skip）与 self 题不回写。

# 上游题型 → SubmitAnswer 判分题型（numeric→fill=sympy；choice/short→answer_match）
_PREREQ_QTYPE = {"numeric": "fill", "choice": "choice", "short": "short"}


def _prereq_call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    from services import prereq_diagnosis_service as pds

    try:
        return fn(*args, **kwargs)
    except pds.PrereqDiagnosisError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# 先修诊断工具（SearchMathTopic / GetMathTopic / StartPrereqDiagnosis /
# SubmitPrereqDiagnosisAnswer）：题库与知识点来源 cn-math-taxonomy（xiaoyang111222），
# CC BY-NC 4.0，https://github.com/xiaoyang111222/cn-math-taxonomy 。


def tool_search_math_topic(q: str, limit: int = 10) -> dict:
    """搜知识点。题库来源：cn-math-taxonomy，CC BY-NC 4.0。"""
    from services import prereq_diagnosis_service as pds

    return {"topics": pds.search_topic(q, limit)}


def tool_get_math_topic(topic_id: str, recursive_prereqs: bool = False) -> dict:
    """取知识点详情。题库来源：cn-math-taxonomy，CC BY-NC 4.0。"""
    from services import prereq_diagnosis_service as pds

    topic = _prereq_call(pds.get_topic, topic_id)
    if recursive_prereqs and not topic.get("deprecated"):
        topic["all_prerequisites"] = _prereq_call(pds.get_prerequisites, topic_id, True)
    return topic


def tool_start_prereq_diagnosis(targets: list[str], limit: Optional[int] = None) -> dict:
    """开始先修诊断会话。题库来源：cn-math-taxonomy，CC BY-NC 4.0。"""
    from services import prereq_diagnosis_service as pds

    return _prereq_call(pds.start, targets, limit=limit)


def tool_submit_prereq_diagnosis_answer(
    session: dict, answer: Optional[str] = None, result: Optional[str] = None
) -> dict:
    """纯诊断推进（不碰 DB）。带 DB 的学生作答走 submit_prereq_answer_with_writeback。题库来源：cn-math-taxonomy，CC BY-NC 4.0。"""
    from services import prereq_diagnosis_service as pds

    return _prereq_call(pds.answer, session, answer, result)


def _prereq_writeback_qid(answered: dict) -> str:
    qid = f"prereq:{answered.get('seed', '')}:{answered.get('question_id')}:{answered.get('attempt')}"
    return qid[:64]


async def prereq_mastery_writeback(
    db: AsyncSession,
    *,
    student_id: uuid.UUID,
    answered: Optional[dict],
    user_answer: Optional[str],
) -> dict:
    """把一道诊断作答经 SubmitAnswer 写路径回写掌握度（逐题，一题一次）。

    只回写：已推进（answered 非空）+ 自动判题（非自评）+ 有作答 + 题型可确定性判分。
    pending 的 kc_id = KU id（cnmath:cnm_xxx），expected = 题库参考答案（只进 gate，不外发）。
    同一 (会话 seed, 题, 第几次) 只写一次（question_ref 去重，防客户端重放）。失败不影响诊断。
    """
    from services import prereq_diagnosis_service as pds

    if not answered:
        return {"written": False, "reason": "not_applied"}
    if answered.get("self_assessed"):
        return {"written": False, "reason": "self_assessed"}
    if not (user_answer or "").strip():
        return {"written": False, "reason": "no_answer"}
    qtype = _PREREQ_QTYPE.get(str(answered.get("type")))
    q = pds.question_by_id(str(answered.get("question_id")))
    if qtype is None or q is None or not q.get("answer"):
        return {"written": False, "reason": "not_auto_gradable"}

    qid = _prereq_writeback_qid(answered)
    from services.models import QuestionRecord

    dup = (
        await db.execute(
            select(QuestionRecord.id).where(
                QuestionRecord.student_id == student_id, QuestionRecord.question_ref == qid
            ).limit(1)
        )
    ).first()
    if dup is not None or await gate_store.get_pending(db, student_id=student_id, question_id=qid):
        return {"written": False, "reason": "duplicate", "question_id": qid}

    try:
        async with db.begin_nested():
            await gate_store.pose_question(
                db,
                question_id=qid,
                student_id=student_id,
                kc_id=str(answered["ku_id"]),
                prompt=str(q.get("prompt") or ""),
                expected=str(q["answer"]),
                qtype=qtype,
            )
            r = await tool_submit_answer(
                db, student_id=student_id, question_id=qid, answer=str(user_answer)
            )
    except Exception as e:  # noqa: BLE001 — 回写失败不拖垮诊断
        logger.warning("prereq mastery writeback failed: %s", e)
        return {"written": False, "reason": "error", "question_id": qid}
    if not r.get("graded"):
        return {"written": False, "reason": str(r.get("error") or "not_graded"), "question_id": qid}
    return {
        "written": True,
        "question_id": qid,
        "kc_id": r.get("kc_id"),
        "is_correct": r.get("is_correct"),
        "verdict_source": r.get("verdict_source"),
    }


async def submit_prereq_answer_with_writeback(
    db: AsyncSession,
    current_user: User,
    session: dict,
    answer: Optional[str] = None,
    result: Optional[str] = None,
    record_mastery: bool = True,
) -> dict:
    """诊断推进 + （学生本人）逐题 SubmitAnswer 回写。家长/admin 代答不写任何学生档案。"""
    from services.tool_grants import _is_student

    out = tool_submit_prereq_diagnosis_answer(session, answer, result)
    if record_mastery and _is_student(current_user):
        out["mastery_writeback"] = await prereq_mastery_writeback(
            db, student_id=current_user.id, answered=out.get("answered"), user_answer=answer
        )
        await db.commit()
    else:
        out["mastery_writeback"] = {"written": False, "reason": "not_student" if record_mastery else "disabled"}
    return out


async def _ensure_tool_allowed(db: AsyncSession, current_user: User, tool: str) -> None:
    from services.tool_grants import is_tool_allowed

    if not await is_tool_allowed(db, current_user, tool):
        raise HTTPException(status_code=403, detail=f"未获授权使用 {tool}")


class SearchMathTopicReq(BaseModel):
    q: str
    limit: int = 10


class GetMathTopicReq(BaseModel):
    topic_id: str
    recursive_prereqs: bool = False


class StartPrereqDiagnosisReq(BaseModel):
    targets: list[str]
    limit: Optional[int] = None


class SubmitPrereqDiagnosisAnswerReq(BaseModel):
    session: dict[str, Any]
    answer: Optional[str] = None
    result: Optional[str] = None
    record_mastery: bool = True


@router.post("/SearchMathTopic")
async def mcp_search_math_topic(
    req: SearchMathTopicReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "SearchMathTopic")
    return tool_search_math_topic(req.q, max(1, min(req.limit, 50)))


@router.post("/GetMathTopic")
async def mcp_get_math_topic(
    req: GetMathTopicReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "GetMathTopic")
    return tool_get_math_topic(req.topic_id, req.recursive_prereqs)


@router.post("/StartPrereqDiagnosis")
async def mcp_start_prereq_diagnosis(
    req: StartPrereqDiagnosisReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "StartPrereqDiagnosis")
    return tool_start_prereq_diagnosis(req.targets, req.limit)


@router.post("/SubmitPrereqDiagnosisAnswer")
async def mcp_submit_prereq_diagnosis_answer(
    req: SubmitPrereqDiagnosisAnswerReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "SubmitPrereqDiagnosisAnswer")
    return await submit_prereq_answer_with_writeback(
        db, current_user, req.session, req.answer, req.result, req.record_mastery
    )


# ---------------------------------------------------------------- 缺口单点练闭环（认知负荷①）
# 诊断 weak_roots → 只练未满足前置 KU 的 5–10 道微题 → 逐题回写 → 过门禁回原题。
# 装配在 services.gap_drill_service（无状态会话，判分确定性）；题库题回写直接复用
# prereq_mastery_writeback（answered 形态同构），变式题期望答案不在题库里，走下面
# 的 gap_drill_variant_writeback（服务端按 seed 重算变式取内核解，绝不信客户端）。


def _gap_call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    from services import gap_drill_service as gds

    try:
        return fn(*args, **kwargs)
    except gds.GapDrillError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def tool_start_gap_drill(
    weak_roots: list[dict],
    original: Optional[dict] = None,
    count: int = 8,
) -> dict:
    from services import gap_drill_service as gds

    return _gap_call(gds.build_drill, weak_roots, original=original, count=count)


def tool_answer_gap_drill(
    session: dict, answer: Optional[str] = None, result: Optional[str] = None
) -> dict:
    """纯单点练推进（不碰 DB）。带 DB 的学生作答走 submit_gap_drill_answer_with_writeback。"""
    from services import gap_drill_service as gds

    return _gap_call(gds.answer_drill, session, answer, result)


async def gap_drill_variant_writeback(
    db: AsyncSession,
    *,
    student_id: uuid.UUID,
    answered: Optional[dict],
    user_answer: Optional[str],
) -> dict:
    """变式题逐题回写：期望答案由服务端按 (base_question_id, variant_seed) 重算。

    与 prereq_mastery_writeback 同一写路径（pose pending → tool_submit_answer），
    同一去重纪律（question_ref 唯一）；自评/无作答/重算失败一律不写。
    """
    from services import gap_drill_service as gds
    from services.models import QuestionRecord

    if not answered:
        return {"written": False, "reason": "not_applied"}
    if answered.get("self_assessed"):
        return {"written": False, "reason": "self_assessed"}
    if not (user_answer or "").strip():
        return {"written": False, "reason": "no_answer"}
    exp = gds.expected_answer(answered)
    if exp is None or not exp.get("submit_qtype"):
        return {"written": False, "reason": "not_auto_gradable"}

    qid = f"gapdrill:{answered.get('variant_seed')}:{answered.get('question_id')}"[:64]
    dup = (
        await db.execute(
            select(QuestionRecord.id).where(
                QuestionRecord.student_id == student_id, QuestionRecord.question_ref == qid
            ).limit(1)
        )
    ).first()
    if dup is not None or await gate_store.get_pending(db, student_id=student_id, question_id=qid):
        return {"written": False, "reason": "duplicate", "question_id": qid}

    try:
        async with db.begin_nested():
            await gate_store.pose_question(
                db,
                question_id=qid,
                student_id=student_id,
                kc_id=str(answered["ku_id"]),
                prompt=exp["prompt"],
                expected=exp["expected"],
                qtype=exp["submit_qtype"],
            )
            r = await tool_submit_answer(
                db, student_id=student_id, question_id=qid, answer=str(user_answer)
            )
    except Exception as e:  # noqa: BLE001 — 回写失败不拖垮单点练
        logger.warning("gap drill variant writeback failed: %s", e)
        return {"written": False, "reason": "error", "question_id": qid}
    if not r.get("graded"):
        return {"written": False, "reason": str(r.get("error") or "not_graded"), "question_id": qid}
    return {
        "written": True,
        "question_id": qid,
        "kc_id": r.get("kc_id"),
        "is_correct": r.get("is_correct"),
        "verdict_source": r.get("verdict_source"),
    }


async def submit_gap_drill_answer_with_writeback(
    db: AsyncSession,
    current_user: User,
    session: dict,
    answer: Optional[str] = None,
    result: Optional[str] = None,
    record_mastery: bool = True,
) -> dict:
    """单点练推进 + （学生本人）逐题 SubmitAnswer 回写。家长/admin 代答不写档案。"""
    from services.tool_grants import _is_student

    out = tool_answer_gap_drill(session, answer, result)
    # 先取原始值：db.commit() 后会话会过期 current_user 的全部属性，此后再读
    # .role/.id 将触发同步懒加载（MissingGreenlet）——finished 分支曾因此 500。
    is_student = _is_student(current_user)
    student_id = current_user.id
    if record_mastery and is_student:
        answered = out.get("answered")
        if answered and answered.get("kind") == "variant":
            out["mastery_writeback"] = await gap_drill_variant_writeback(
                db, student_id=student_id, answered=answered, user_answer=answer
            )
        else:
            out["mastery_writeback"] = await prereq_mastery_writeback(
                db, student_id=student_id, answered=answered, user_answer=answer
            )
        await db.commit()
    else:
        out["mastery_writeback"] = {"written": False, "reason": "not_student" if record_mastery else "disabled"}
    # 练完自动附上回原题核对（只读 KCMastery；未过门禁如实标注，不放行）
    if out.get("finished") and is_student:
        from services import gap_drill_service as gds

        out["return_check"] = await gds.evaluate_return(db, student_id, out["session"])
    return out


class StartGapDrillReq(BaseModel):
    weak_roots: list[dict[str, Any]]
    original_ku_id: Optional[str] = None
    original_question_id: Optional[str] = None
    original_label: Optional[str] = None
    count: int = 8


class SubmitGapDrillAnswerReq(BaseModel):
    session: dict[str, Any]
    answer: Optional[str] = None
    result: Optional[str] = None
    record_mastery: bool = True


class EvaluateGapDrillReturnReq(BaseModel):
    session: dict[str, Any]


@router.post("/StartGapDrill")
async def mcp_start_gap_drill(
    req: StartGapDrillReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "StartGapDrill")
    original = {
        k: v
        for k, v in {
            "ku_id": req.original_ku_id,
            "question_id": req.original_question_id,
            "label": req.original_label,
        }.items()
        if v
    }
    return tool_start_gap_drill(req.weak_roots, original or None, req.count)


@router.post("/SubmitGapDrillAnswer")
async def mcp_submit_gap_drill_answer(
    req: SubmitGapDrillAnswerReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "SubmitGapDrillAnswer")
    return await submit_gap_drill_answer_with_writeback(
        db, current_user, req.session, req.answer, req.result, req.record_mastery
    )


@router.post("/EvaluateGapDrillReturn")
async def mcp_evaluate_gap_drill_return(
    req: EvaluateGapDrillReturnReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_tool_allowed(db, current_user, "EvaluateGapDrillReturn")
    from services import gap_drill_service as gds

    try:
        return await gds.evaluate_return(db, current_user.id, req.session)
    except gds.GapDrillError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ---------------------------------------------------------------- AetherViz 知识点互动课
# 共享内容（按 KU 缓存于 MinIO），授权同 /v1/viz/ku（services.tool_grants，学生默认放行）。
# 课内测验结果只经 /v1/viz/quiz-answer → gate pending → tool_submit_answer 回写。


class GenerateKUVisualizationReq(BaseModel):
    ku_id: str
    weak_points: Optional[list[str]] = None
    force: bool = False
    wait_seconds: float = 25.0


@router.post("/GenerateKUVisualization")
async def mcp_generate_ku_visualization(
    req: GenerateKUVisualizationReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    from services.routers.viz import VizReq, generate_ku_visualization

    return await generate_ku_visualization(
        db,
        current_user,
        VizReq(
            ku_id=req.ku_id,
            weak_points=req.weak_points,
            force=req.force,
            wait_seconds=max(0.0, min(req.wait_seconds, 60.0)),
        ),
    )


# ── 9 项全嫁接：只读 MCP 工具（规格快照＋任务板）────────────────────────
# 只读，不改任何状态；verified 纪律与 HTTP 路由一致（未验证一律 found False）。


class GetVideoLessonReq(BaseModel):
    student_id: uuid.UUID
    spec_id: str


class GetDictationSpecReq(BaseModel):
    student_id: uuid.UUID
    spec_id: str


class GetShadowingSpecReq(BaseModel):
    student_id: uuid.UUID
    spec_id: str


class GetGradedAudioSpecReq(BaseModel):
    student_id: uuid.UUID
    spec_id: str


class GetMockExamSpecReq(BaseModel):
    student_id: uuid.UUID
    spec_id: str


class GetTaskBoardReq(BaseModel):
    student_id: uuid.UUID
    include_archived: bool = False


async def tool_get_video_lesson(
    db: AsyncSession, student_id: uuid.UUID, spec_id: str
) -> dict:
    """视频课规格只读快照（mcp 工具层，嫁接 all-grafts 1）：仅 verified 可见。"""
    from services.models import VideoLessonSpec

    row = await db.get(VideoLessonSpec, spec_id)
    if row is None or not row.verified:
        return {"found": False}
    return {
        "found": True,
        "id": row.id,
        "ku_id": row.ku_id,
        "spec": row.spec,
        "verified": True,
    }


async def tool_get_dictation_spec(
    db: AsyncSession, student_id: uuid.UUID, spec_id: str
) -> dict:
    """听写规格只读快照（mcp 工具层，嫁接 all-grafts 5）：仅 verified 可见。"""
    from services.models import DictationSpec

    row = await db.get(DictationSpec, spec_id)
    if row is None or not row.verified:
        return {"found": False}
    return {"found": True, "id": row.id, "spec": row.spec, "verified": True}


async def tool_get_shadowing_spec(
    db: AsyncSession, student_id: uuid.UUID, spec_id: str
) -> dict:
    """跟读规格只读快照（mcp 工具层，嫁接 all-grafts 6）：仅 verified 可见。"""
    from services.models import ShadowingSpec

    row = await db.get(ShadowingSpec, spec_id)
    if row is None or not row.verified:
        return {"found": False}
    return {"found": True, "id": row.id, "spec": row.spec, "verified": True}


async def tool_get_graded_audio_spec(
    db: AsyncSession, student_id: uuid.UUID, spec_id: str
) -> dict:
    """分级有声规格只读快照（mcp 工具层，嫁接 all-grafts 7）：仅 verified 可见。"""
    from services.models import GradedAudioSpec

    row = await db.get(GradedAudioSpec, spec_id)
    if row is None or not row.verified:
        return {"found": False}
    return {"found": True, "id": row.id, "spec": row.spec, "verified": True}


async def tool_get_mock_exam_spec(
    db: AsyncSession, student_id: uuid.UUID, spec_id: str
) -> dict:
    """模考规格只读快照（mcp 工具层，嫁接 all-grafts 8）：仅 verified 可见，答案不在规格内。"""
    from services.models import MockExamSpec

    row = await db.get(MockExamSpec, spec_id)
    if row is None or not row.verified:
        return {"found": False}
    return {"found": True, "id": row.id, "spec": row.spec, "verified": True}


async def tool_get_task_board(
    db: AsyncSession, student_id: uuid.UUID, include_archived: bool = False
) -> dict:
    """任务板只读快照（mcp 工具层，嫁接 all-grafts 3）：仅本人任务，板序排列。"""
    from services.models import StudyTask
    from services.task_board import sort_tasks

    stmt = select(StudyTask).where(StudyTask.student_id == student_id)
    if not include_archived:
        stmt = stmt.where(StudyTask.archived.is_(False))
    rows = (await db.execute(stmt)).scalars().all()
    items = [
        {
            "id": str(row.id),
            "title": row.title,
            "notes": row.notes,
            "status": row.status,
            "due_date": row.due_date.isoformat() if row.due_date else None,
            "position": row.position,
            "archived": bool(row.archived),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
    return {"items": sort_tasks(items)}


@router.post("/GetVideoLesson")
async def mcp_get_video_lesson(
    req: GetVideoLessonReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_video_lesson(db, req.student_id, req.spec_id)


@router.post("/GetDictationSpec")
async def mcp_get_dictation_spec(
    req: GetDictationSpecReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_dictation_spec(db, req.student_id, req.spec_id)


@router.post("/GetShadowingSpec")
async def mcp_get_shadowing_spec(
    req: GetShadowingSpecReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_shadowing_spec(db, req.student_id, req.spec_id)


@router.post("/GetGradedAudioSpec")
async def mcp_get_graded_audio_spec(
    req: GetGradedAudioSpecReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_graded_audio_spec(db, req.student_id, req.spec_id)


@router.post("/GetMockExamSpec")
async def mcp_get_mock_exam_spec(
    req: GetMockExamSpecReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_mock_exam_spec(db, req.student_id, req.spec_id)


@router.post("/GetTaskBoard")
async def mcp_get_task_board(
    req: GetTaskBoardReq,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_student_access(db, current_user, req.student_id)
    return await tool_get_task_board(db, req.student_id, req.include_archived)
