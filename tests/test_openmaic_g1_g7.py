"""Tests for services/openmaic_cycles.py (OpenMAIC G1-G7).

Pure functions: no DB, no network, no LLM. Fixtures are Mneme-written
toy values (paper planes, one-variable equations, a bus-rental lesson),
never upstream text, TAGI content, or example PBL material.
"""

from __future__ import annotations

import copy

import pytest

from services.learner_evidence import verify_evidence_chain
from services.openmaic_cycles import (
    build_evidence_chain,
    check_evidence_chain,
    classify_shortlist_kind,
    example_fact_check_review,
    example_feynman_cycle,
    example_grading_questions,
    example_literacy_lesson,
    example_poe_leaking_lesson,
    example_poe_lesson,
    example_research_plan,
    example_zpd_lesson,
    feynman_record_to_sample,
    poe_record_to_sample,
    resolve_answer_key_to_value,
    route_grading_path,
    verify_fact_check_review,
    verify_feynman_cycle,
    verify_grading_routing,
    verify_literacy_lesson,
    verify_poe_cycle,
    verify_research_ledger,
    verify_zpd_cycle,
    zpd_record_to_samples,
)

RESULT_TERMS = ["尖头飞得更远", "尖头更远"]


def _codes(result):
    return [i["code"] for i in result["issues"]]


def _chain_extras():
    """statements + decision + per-phase fields a full chain needs."""
    statements = {
        "fact": ["Baseline could not explain why the sign changes."],
        "explanation": [
            "One worked example plus a delayed retest may have stabilised it."
        ],
        "hypothesis": ["A new audience next week will still follow it."],
        "cannot_conclude": "One chain does not prove the method works for every learner.",
    }
    decision = {
        "verdict": "continue",
        "next_minimal_task": "Explain it to a new audience next week.",
        "one_changed_condition": "audience",
        "next_review_date": "2026-12-20",
    }
    return statements, decision


# ── G1 · POE ────────────────────────────────────────────────────────


def test_poe_example_passes():
    assert verify_poe_cycle(example_poe_lesson(), result_terms=RESULT_TERMS)["passed"]


def test_poe_leaking_lesson_fails_three_gates():
    result = verify_poe_cycle(example_poe_leaking_lesson(), result_terms=RESULT_TERMS)
    codes = _codes(result)
    assert not result["passed"]
    assert "result_leaked" in codes
    assert "observation_page_not_neutral" in codes
    assert "submit_leaks_answer" in codes
    assert "one_activity_claims_mastery" in codes


def test_poe_leak_audit_needs_result_terms():
    result = verify_poe_cycle(example_poe_lesson())
    assert "missing_result_terms" in _codes(result)


def test_poe_prediction_rewritten_without_revision():
    lesson = example_poe_lesson()
    lesson["prediction_record"]["prediction"] = "平头机型飞得更远"
    assert "prediction_rewritten" in _codes(
        verify_poe_cycle(lesson, result_terms=RESULT_TERMS)
    )


def test_poe_uncertain_prediction_with_alternatives_passes():
    lesson = example_poe_lesson()
    lesson["prediction_record"]["reason"] = ""
    lesson["prediction_record"]["uncertain"] = True
    lesson["prediction_record"]["considered_alternatives"] = ["尖头更远", "平头更远"]
    assert verify_poe_cycle(lesson, result_terms=RESULT_TERMS)["passed"]


def test_poe_tryout_must_not_read_dom():
    lesson = example_poe_lesson()
    lesson["prediction_record"]["tryout"]["check"]["src"] = (
        "document.querySelector('.x').textContent"
    )
    assert "tryout_check_reads_dom" in _codes(
        verify_poe_cycle(lesson, result_terms=RESULT_TERMS)
    )


def test_poe_tryout_must_use_sim_keys():
    lesson = example_poe_lesson()
    lesson["prediction_record"]["tryout"]["check"]["sim_keys"] = ["answer"]
    assert "tryout_check_not_on_sim" in _codes(
        verify_poe_cycle(lesson, result_terms=RESULT_TERMS)
    )


def test_poe_model_output_must_be_labelled():
    lesson = example_poe_lesson()
    lesson["observation_source"]["kind"] = "model"
    lesson["observation_source"]["labelled_model_output"] = False
    assert "model_output_posed_as_measured" in _codes(
        verify_poe_cycle(lesson, result_terms=RESULT_TERMS)
    )


def test_poe_prediction_feedback_must_not_judge():
    lesson = example_poe_lesson()
    lesson["prediction_feedback"] = "答对了，猜中了！"
    assert "prediction_feedback_judges" in _codes(
        verify_poe_cycle(lesson, result_terms=RESULT_TERMS)
    )


def test_poe_records_form_an_evidence_chain():
    lesson = example_poe_lesson()
    record = lesson["prediction_record"]
    samples = {
        "baseline": poe_record_to_sample(
            record,
            phase="baseline",
            task="写下预测与理由",
            evidence_location="记录页 p.1",
            tools_used=[],
            date="2026-12-09",
        ),
        "immediate": poe_record_to_sample(
            {**record, "observations": lesson["observation_record"]["observations"]},
            phase="immediate",
            task="观察并记录两次落点",
            evidence_location="记录页 p.2",
            conditions="实测在场，记录表可见",
            date="2026-12-09",
        ),
        "delayed": poe_record_to_sample(
            {**record, "explanation": lesson["explanation"]["text"]},
            phase="delayed",
            task="三天后无提示重述解释",
            evidence_location="记录页 p.3",
            delay_days=3,
            prompts_removed=["记录表", "提示卡"],
            date="2026-12-12",
        ),
        "transfer": poe_record_to_sample(
            record,
            phase="transfer",
            task="向新同学解释结论",
            evidence_location="记录页 p.4",
            changed_condition="audience",
            changed=["audience"],
            date="2026-12-13",
        ),
    }
    statements, decision = _chain_extras()
    chain = build_evidence_chain(
        question="哪种纸飞机飞得更远？",
        completion_standard="无提示说清预测、观察与解释。",
        samples=samples,
        statements=statements,
        decision=decision,
    )
    assert check_evidence_chain(chain)["passed"]
    assert verify_evidence_chain(chain)["passed"]


# ── G2 · ZPD ────────────────────────────────────────────────────────


def test_zpd_example_passes():
    assert verify_zpd_cycle(example_zpd_lesson())["passed"]


def test_zpd_attempt_must_come_first():
    lesson = example_zpd_lesson()
    lesson["attempt"]["shown_before"]["answer"] = True
    assert "attempt_not_independent" in _codes(verify_zpd_cycle(lesson))


def test_zpd_diagnosis_must_not_leak_previous_answer():
    lesson = example_zpd_lesson()
    lesson["diagnosis"]["questions"].append(
        {"text": "所以先乘 2 再加 3，对吗？", "leaks_previous": True}
    )
    assert "diagnosis_leaks_previous_answer" in _codes(verify_zpd_cycle(lesson))


def test_zpd_ability_not_judged_from_one_wrong_answer():
    lesson = example_zpd_lesson()
    lesson["diagnosis"]["ability_basis"] = "one_wrong_answer"
    assert "ability_judged_from_one_signal" in _codes(verify_zpd_cycle(lesson))


def test_zpd_judgement_must_be_hedged_and_evidenced():
    lesson = example_zpd_lesson()
    lesson["diagnosis"]["judgement"]["interpretation"] = "你就是不会乘法"
    codes = _codes(verify_zpd_cycle(lesson))
    assert "interpretation_not_hedged" in codes
    lesson["diagnosis"]["judgement"]["interpretation"] = (
        "你心里其实害怕数学，这可能意味着基础弱"
    )
    assert "claims_unspoken_mental_state" in _codes(verify_zpd_cycle(lesson))


def test_zpd_help_must_match_stuck_point():
    lesson = example_zpd_lesson()
    lesson["supports"][0]["help_kind"] = "step_card"
    assert "help_mismatches_stuck_point" in _codes(verify_zpd_cycle(lesson))


def test_zpd_must_not_walk_whole_reasoning():
    lesson = example_zpd_lesson()
    lesson["supports"][0]["walked_full_reasoning"] = True
    assert "walked_whole_reasoning" in _codes(verify_zpd_cycle(lesson))


def test_zpd_fading_basis_must_be_learner_action():
    lesson = example_zpd_lesson()
    lesson["fading"]["basis"] = "page_turn"
    assert "fading_basis_not_learner_action" in _codes(verify_zpd_cycle(lesson))


def test_zpd_recheck_must_not_add_untaught_rule():
    lesson = example_zpd_lesson()
    lesson["recheck"]["new_rules"] = ["负系数"]
    assert "recheck_adds_untaught_rule" in _codes(verify_zpd_cycle(lesson))


def test_zpd_recheck_must_be_a_new_task():
    lesson = example_zpd_lesson()
    lesson["recheck"]["task"] = lesson["attempt"]["task"]
    assert "recheck_repeats_attempt" in _codes(verify_zpd_cycle(lesson))


def test_zpd_unhappened_items_stay_pending():
    lesson = example_zpd_lesson()
    lesson["record"]["completed_unaided"] = None
    lesson["record"]["pending"] = []
    assert "unhappened_not_pending" in _codes(verify_zpd_cycle(lesson))
    lesson["record"]["prefilled_claims"] = ["已经掌握"]
    assert "prefilled_outcome" in _codes(verify_zpd_cycle(lesson))


def test_zpd_one_success_is_not_mastery():
    lesson = example_zpd_lesson()
    lesson["mastery_claimed"] = True
    assert "one_success_claims_mastery" in _codes(verify_zpd_cycle(lesson))


def test_zpd_help_must_not_leak_recheck_answer():
    lesson = example_zpd_lesson()
    lesson["supports"][0]["help"] = "注意答案是 x=6，看看怎么得到的？"
    assert "help_leaks_recheck_answer" in _codes(verify_zpd_cycle(lesson))


def test_zpd_record_forms_an_evidence_chain():
    record = example_zpd_lesson()["record"]
    statements, decision = _chain_extras()
    chain = zpd_record_to_samples(
        record,
        question="能独立解一元一次方程 ax+b=c 吗？",
        completion_standard="无步骤提示独立解题并说出关键一步的理由。",
        tasks={
            "baseline": "独立尝试解 3x+5=20",
            "immediate": "在提示后自己重算",
            "delayed": "三天后无提示解 5x+4=34",
            "transfer": "向新同学讲一遍解法",
        },
        evidence_locations={
            "baseline": "练习本 p.1",
            "immediate": "练习本 p.2",
            "delayed": "练习本 p.3",
            "transfer": "练习本 p.4",
        },
        extra_samples={
            "baseline": {"tools_used": [], "date": "2026-12-09"},
            "immediate": {"conditions": "条件提示可见", "date": "2026-12-09"},
            "delayed": {
                "delay_days": 3,
                "prompts_removed": ["条件提示"],
                "date": "2026-12-12",
            },
            "transfer": {
                "changed_condition": "audience",
                "changed": ["audience"],
                "date": "2026-12-13",
            },
        },
        statements=statements,
        decision=decision,
    )
    assert chain is not None
    assert verify_evidence_chain(chain)["passed"]


def test_zpd_record_without_transfer_forms_no_chain():
    record = example_zpd_lesson()["record"]
    record = copy.deepcopy(record)
    record["next_step_outcome"] = None
    chain = zpd_record_to_samples(
        record,
        question="能独立解一元一次方程吗？",
        completion_standard="无提示独立解题。",
        tasks={},
        evidence_locations={},
    )
    assert chain is None


# ── G3 · core-literacy lesson ───────────────────────────────────────


def test_literacy_example_passes():
    assert verify_literacy_lesson(example_literacy_lesson())["passed"]


def test_literacy_dimension_count_is_one_or_two():
    plan = example_literacy_lesson()
    plan["dimensions"].append(
        {"name": "数学建模", "action": "建模比较", "evidence": "模型"}
    )
    assert "bad_dimension_count" in _codes(verify_literacy_lesson(plan))


def test_literacy_weak_goal_is_not_a_contract():
    plan = example_literacy_lesson()
    plan["dimensions"][0]["action"] = "理解"
    assert "weak_goal_not_a_contract" in _codes(verify_literacy_lesson(plan))


def test_literacy_context_must_survive_to_transfer():
    plan = example_literacy_lesson()
    plan["context"]["survives_to_transfer"] = False
    assert "context_dropped" in _codes(verify_literacy_lesson(plan))
    plan = example_literacy_lesson()
    plan["context"]["is_named_exercise"] = True
    assert "named_exercise_not_context" in _codes(verify_literacy_lesson(plan))


def test_literacy_slide_must_not_be_monologue_streak():
    plan = example_literacy_lesson()
    plan["pages"][0]["learner_action"] = ""
    plan["pages"][4]["learner_action"] = ""
    # pages 4 and 5 are slide then quiz; make two consecutive slides silent
    plan["pages"][4] = {
        "kind": "slide",
        "title": "教师总结",
        "learner_action": "",
        "dimension": "会用数学的思维思考现实世界",
    }
    plan["pages"].insert(
        5,
        {
            "kind": "slide",
            "title": "教师再讲一点",
            "learner_action": "",
            "dimension": "会用数学的思维思考现实世界",
        },
    )
    assert "teacher_monologue_streak" in _codes(verify_literacy_lesson(plan))


def test_literacy_interactive_carries_one_mechanism():
    plan = example_literacy_lesson()
    plan["pages"][1]["mechanisms"] = ["人数滑块", "里程滑块"]
    assert "interactive_many_mechanisms" in _codes(verify_literacy_lesson(plan))


def test_literacy_quiz_needs_misconception_distractors():
    plan = example_literacy_lesson()
    plan["pages"][2]["distractors_from_misconceptions"] = False
    assert "distractors_not_from_misconceptions" in _codes(verify_literacy_lesson(plan))
    plan = example_literacy_lesson()
    plan["pages"][2]["feedback_teaches"] = False
    assert "feedback_only_judges" in _codes(verify_literacy_lesson(plan))


def test_literacy_pbl_is_not_a_shell():
    plan = example_literacy_lesson()
    plan["pages"].append(
        {"kind": "pbl", "title": "做一个租车项目", "genuine_multistep": False}
    )
    assert "pbl_shell_on_exercise" in _codes(verify_literacy_lesson(plan))


def test_literacy_banned_titles():
    plan = example_literacy_lesson()
    plan["pages"][0]["title"] = "概念介绍"
    assert "banned_title" in _codes(verify_literacy_lesson(plan))


def test_literacy_math_arc_and_misconceptions():
    plan = example_literacy_lesson()
    plan["math"]["stage_arc"] = ["情境问题", "操作感知", "建立表象", "练习表达"]
    assert "wrong_stage_arc" in _codes(verify_literacy_lesson(plan))
    plan = example_literacy_lesson()
    plan["math"]["misconceptions"] = ["学生太粗心"]
    assert "unknown_misconception" in _codes(verify_literacy_lesson(plan))


def test_literacy_transfer_keeps_structure():
    plan = example_literacy_lesson()
    plan["math"]["transfer"]["keeps_structure"] = False
    assert "transfer_breaks_structure" in _codes(verify_literacy_lesson(plan))


def test_literacy_never_invents_standard_numbers():
    plan = example_literacy_lesson()
    plan["standard_clause_numbers"] = ["数学课标 3.2.1"]
    assert "invented_standard_number" in _codes(verify_literacy_lesson(plan))
    assert verify_literacy_lesson(plan, verified_standard_refs=True)["passed"]


def test_literacy_dimension_needs_a_page():
    plan = example_literacy_lesson()
    for page in plan["pages"]:
        page.pop("dimension", None)
    assert "dimension_without_page" in _codes(verify_literacy_lesson(plan))


# ── G6 · Feynman ────────────────────────────────────────────────────


def test_feynman_example_passes():
    assert verify_feynman_cycle(example_feynman_cycle())["passed"]


def test_feynman_standard_content_must_not_precede_explanation():
    cycle = example_feynman_cycle()
    cycle["initial_explanation"]["before_standard_content"] = False
    assert "standard_content_before_explanation" in _codes(verify_feynman_cycle(cycle))


def test_feynman_gap_count_is_one_or_two():
    cycle = example_feynman_cycle()
    cycle["gaps"].append({"description": "第三个断点"})
    assert "bad_gap_count" in _codes(verify_feynman_cycle(cycle))


def test_feynman_answer_only_after_probing_stalls():
    cycle = example_feynman_cycle()
    cycle["probing"][0]["gave_answer"] = True
    assert "answer_before_probing" in _codes(verify_feynman_cycle(cycle))
    cycle = example_feynman_cycle()
    cycle["allow_answer_after_probing"] = False
    cycle["probing"][2]["gave_answer"] = True
    assert "answer_without_permission" in _codes(verify_feynman_cycle(cycle))


def test_feynman_jargon_must_be_learners_own():
    cycle = example_feynman_cycle()
    cycle["jargon_strip"]["terms_from_learner"] = False
    assert "jargon_not_learners_own" in _codes(verify_feynman_cycle(cycle))
    cycle = example_feynman_cycle()
    cycle["jargon_strip"]["blacklist_shown"] = True
    assert "blacklist_shown" in _codes(verify_feynman_cycle(cycle))


def test_feynman_analogy_needs_a_failure_point():
    cycle = example_feynman_cycle()
    cycle["analogy"]["failure_points"] = []
    assert "analogy_without_failure_point" in _codes(verify_feynman_cycle(cycle))


def test_feynman_transfer_needs_boundary():
    cycle = example_feynman_cycle()
    cycle["transfer"]["boundary_or_counterexample"] = False
    assert "transfer_without_boundary" in _codes(verify_feynman_cycle(cycle))


def test_feynman_record_needs_all_seven_items():
    cycle = example_feynman_cycle()
    cycle["record"]["still_cannot"] = ""
    assert "record_item_missing" in _codes(verify_feynman_cycle(cycle))


def test_feynman_planning_language_never_visible():
    cycle = example_feynman_cycle()
    cycle["visible_titles"][0] = "Teach-back：先讲一遍"
    assert "planning_language_visible" in _codes(verify_feynman_cycle(cycle))
    cycle = example_feynman_cycle()
    cycle["visible_titles"][0] = "概念变化轨迹 v2"
    assert "planning_language_visible" in _codes(verify_feynman_cycle(cycle))


def test_feynman_page_must_not_claim_realtime_grading():
    cycle = example_feynman_cycle()
    cycle["claims_realtime_grading"] = True
    assert "claims_realtime_grading" in _codes(verify_feynman_cycle(cycle))


def test_feynman_record_forms_an_evidence_chain():
    cycle = example_feynman_cycle()
    record = cycle["record"]
    samples = {
        "baseline": feynman_record_to_sample(
            record,
            phase="baseline",
            task="第一次解释移项",
            evidence_location="记录页 p.1",
            tools_used=[],
            date="2026-12-09",
        ),
        "immediate": feynman_record_to_sample(
            record,
            phase="immediate",
            task="追问后重讲一遍",
            evidence_location="记录页 p.2",
            conditions="追问可见",
            date="2026-12-09",
        ),
        "delayed": feynman_record_to_sample(
            record,
            phase="delayed",
            task="三天后无提示重述",
            evidence_location="记录页 p.3",
            delay_days=3,
            prompts_removed=["追问卡", "术语表"],
            date="2026-12-12",
        ),
        "transfer": feynman_record_to_sample(
            record,
            phase="transfer",
            task="向新同学讲 2x+3=11",
            evidence_location="记录页 p.4",
            changed_condition="audience",
            changed=["audience"],
            date="2026-12-13",
        ),
    }
    statements, decision = _chain_extras()
    chain = build_evidence_chain(
        question="能解释移项为什么变号吗？",
        completion_standard="无提示说清移项的道理。",
        samples=samples,
        statements=statements,
        decision=decision,
    )
    assert verify_evidence_chain(chain)["passed"]


# ── G4 · fact-check review ──────────────────────────────────────────


def test_fact_check_example_passes():
    assert verify_fact_check_review(example_fact_check_review())["passed"]


def test_fact_check_shortlist_kinds():
    review = example_fact_check_review()
    review["shortlist"][0]["kind"] = "vibes"
    assert "bad_shortlist_kind" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["shortlist"][0]["verdict"] = "undecided"
    assert "undecided_not_noted" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["shortlist"][0]["verdict"] = "error"
    review["shortlist"][0]["source"] = ""
    assert "finding_without_source" in _codes(verify_fact_check_review(review))


def test_fact_check_user_material_first():
    review = example_fact_check_review()
    review["checked_user_material_first"] = False
    assert "user_material_not_checked_first" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["self_certified"] = True
    assert "lesson_self_certified" in _codes(verify_fact_check_review(review))


def test_fact_check_approved_input_needs_a_choice():
    review = example_fact_check_review()
    review["approved_input_conflicts"] = [
        {
            "input": "已定课计划",
            "claim": "补贴 100 亿",
            "evidence": "财政部称 120 亿",
            "decision": None,
        }
    ]
    assert "conflict_without_decision" in _codes(verify_fact_check_review(review))
    review["approved_input_conflicts"][0]["decision"] = "authorise_correction"
    review["approved_input_conflicts"][0]["silently_applied"] = True
    assert "approved_input_silently_overridden" in _codes(
        verify_fact_check_review(review)
    )


def test_fact_check_report_format():
    review = example_fact_check_review()
    review["findings"].append(
        {
            "group": "A",
            "number": 2,
            "location": "第 1 页",
            "issue": "数字错误",
            "original": "产量 100 万辆",
            "problem": "与中汽协数据不符。",
            "suggestion": "按中汽协数据改写。",
        }
    )
    assert "groups_out_of_order" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["findings"][0]["number"] = 2
    assert "numbering_not_consecutive" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["findings"][0]["suggestion"] = ""
    assert "finding_bullet_missing" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["scores_or_confidence"] = True
    assert "scores_shown" in _codes(verify_fact_check_review(review))
    review = example_fact_check_review()
    review["findings"] = [{**review["findings"][0], "number": i + 1} for i in range(9)]
    assert "too_many_findings" in _codes(verify_fact_check_review(review))


def test_fact_check_nothing_found_states_scope():
    review = example_fact_check_review()
    review["findings"] = []
    review["nothing_found_statement"] = None
    assert "missing_scope_statement" in _codes(verify_fact_check_review(review))
    review["nothing_found_statement"] = (
        "已核查第 1-8 页全部可见文字与旁白，未发现明显错误。"
    )
    assert verify_fact_check_review(review)["passed"]
    review = example_fact_check_review()
    review["nothing_found_statement"] = "没有发现问题。"
    assert "statement_with_findings" in _codes(verify_fact_check_review(review))


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("2024 年产量 1288 万辆", "exact_number"),
        ("所有金属都导电", "absolute"),
        ("因为摩擦，所以速度变慢", "causal"),
        ("勾股定理说 a²+b²=c²", "formula"),
        ("他说：“教育就是生长。”", "quote"),
        ("我喜欢数学课", None),
        ("", None),
    ],
)
def test_classify_shortlist_kind(text, kind):
    assert classify_shortlist_kind(text) == kind


# ── G5 · deep-research ledger ───────────────────────────────────────


def test_research_example_passes():
    assert verify_research_ledger(example_research_plan())["passed"]


def test_research_facets_and_order():
    plan = example_research_plan()
    plan["facets"] = ["只有一个分面"]
    assert "bad_facet_count" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["order"] = ["outline", "research", "generation"]
    assert "bad_order" in _codes(verify_research_ledger(plan))


def test_research_budgets():
    plan = example_research_plan()
    plan["searches"] = [{"query": f"q{i}"} for i in range(9)]
    assert "search_budget_exceeded" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["sources"] = [
        {
            "url": f"https://example.org/{i}",
            "name": f"源 {i}",
            "from_search_or_user": True,
        }
        for i in range(7)
    ]
    assert "source_budget_exceeded" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["sources"][0]["from_search_or_user"] = False
    assert "invented_url" in _codes(verify_research_ledger(plan))


def test_research_ledger_is_required_and_checked():
    plan = example_research_plan()
    plan["ledger"] = None
    assert "missing_ledger" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["ledger"]["rows"][0]["status"] = "verified"
    plan["ledger"]["rows"][0]["evidence"] = []
    assert any(c.startswith("ledger_") for c in _codes(verify_research_ledger(plan)))
    plan = example_research_plan()
    plan["timeless"] = True
    plan["ledger"] = None
    plan["claims_in_lesson"] = []
    assert verify_research_ledger(plan)["passed"]


def test_research_only_ledgered_facts_enter():
    plan = example_research_plan()
    plan["claims_in_lesson"].append(
        {
            "claim": "补贴总额 500 亿",
            "ledger_row": None,
            "is_researched_fact": True,
            "is_timeless": False,
        }
    )
    assert "unledgered_fact" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["claims_in_lesson"][0]["ledger_row"] = "L99"
    assert "ledger_row_missing" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["stale_numbers_as_current"] = True
    assert "stale_number_as_current" in _codes(verify_research_ledger(plan))


def test_research_conflicts_are_never_averaged():
    plan = example_research_plan()
    plan["conflicts"][0]["resolution"] = "averaged"
    assert "conflict_silently_resolved" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["conflicts"][0]["attributions"] = ["财政部"]
    assert "conflict_without_both_sides" in _codes(verify_research_ledger(plan))


def test_research_single_source_and_user_material():
    plan = example_research_plan()
    plan["single_source_claims"][0]["handling"] = "kept_as_fact"
    assert "single_source_unhandled" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["user_material_conflicts"] = [
        {"about_user_topic": True, "winner": "external", "disclosed": True}
    ]
    assert "user_material_overridden" in _codes(verify_research_ledger(plan))
    plan = example_research_plan()
    plan["user_material_conflicts"] = [
        {"about_user_topic": False, "winner": "external", "disclosed": False}
    ]
    assert "external_win_not_disclosed" in _codes(verify_research_ledger(plan))


# ── G7 · grading path by type ───────────────────────────────────────


def test_grading_example_passes():
    assert verify_grading_routing(example_grading_questions())["passed"]


def test_route_grading_path_by_type_only():
    assert route_grading_path({"type": "choice", "answer": ""}) == "deterministic_key"
    assert route_grading_path({"type": "fill"}) == "deterministic_key"
    assert route_grading_path({"type": "short"}) == "deterministic_fuzzy"
    assert route_grading_path({"type": "open"}) == "qualitative"
    assert route_grading_path({"type": "solve"}) == "symbolic_math"
    with pytest.raises(ValueError):
        route_grading_path({"type": "mystery"})
    with pytest.raises(ValueError):
        route_grading_path({"answer": "A"})


def test_resolve_answer_key_exact_unique_only():
    question = {
        "options": [
            {"value": "A", "label": "3x 是乘法"},
            {"value": "B", "label": "3x 是加法"},
        ]
    }
    assert resolve_answer_key_to_value(question, "A") == "A"
    assert resolve_answer_key_to_value(question, "3x 是乘法") == "A"
    assert resolve_answer_key_to_value(question, "a") == "a"
    assert resolve_answer_key_to_value(question, " A") == " A"
    assert resolve_answer_key_to_value(question, "3x是乘法") == "3x是乘法"
    ambiguous = {
        "options": [
            {"value": "A", "label": "相同"},
            {"value": "B", "label": "相同"},
        ]
    }
    assert resolve_answer_key_to_value(ambiguous, "相同") == "相同"


def test_grading_empty_answer_keeps_its_path():
    questions = example_grading_questions()
    empty_choice = questions[1]
    assert empty_choice["answer"] == ""
    assert route_grading_path(empty_choice) == "deterministic_key"
    assert (
        route_grading_path({k: v for k, v in empty_choice.items() if k != "answer"})
        == "deterministic_key"
    )


def test_grading_routing_failures():
    questions = example_grading_questions()
    questions[1]["answer_key"] = "C"
    assert "answer_key_unresolved" in _codes(verify_grading_routing(questions))
    questions = example_grading_questions()
    questions[2]["routed_path"] = "qualitative"
    assert "routed_path_mismatch" in _codes(verify_grading_routing(questions))
    questions = example_grading_questions()
    questions[0]["type"] = "mystery"
    assert "bad_question_type" in _codes(verify_grading_routing(questions))
