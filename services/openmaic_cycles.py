"""OpenMAIC G1-G7 lesson-cycle contracts (clean-room redo, pure functions).

Source: THU-MAIC/OpenMAIC, MIT, Copyright (c) 2026 THU-MAIC, v1.6.1
(2026-12-04). Method sources per gate are named in each section header.
Nothing is copied from the upstream: no runtime code, no classroom
platform, no voice cloning (VoxCPM2 is a red line), no TAGI course
content, no example PBL, no prompt text. This module is a Python clean
rewrite of the teaching-method rules only.

Gates (this module's numbering; the review report's G1-G7):
  G1 verify_poe_cycle            POE inquiry cycle + whole-page leak audit
  G2 verify_zpd_cycle            ZPD exercise-lesson cycle + fading
  G3 verify_literacy_lesson      K12 core-literacy lesson contract (2022 课标)
  G6 verify_feynman_cycle        Feynman teach-back cycle
  G4 verify_fact_check_review    fact-check review protocol + report format
  G5 verify_research_ledger      deep-research ledger procedure (feeds the
                                 vibe-knowledge G1 source-ledger gate)
  G7 route_grading_path / resolve_answer_key_to_value /
     verify_grading_routing      grading path by explicit question type

Reuse (no new schemas where one already exists):
  - Evidence records use byoungd G1's four-time-point shape
    (services.learner_evidence.verify_evidence_chain); the builders
    evidence_sample / build_evidence_chain produce exactly that shape.
  - G1 prediction records carry an optional ``tryout`` object in the
    Visualize G4 shape (check on sim.* only, auto-pause, re-evaluate on
    change); edulab G6 "先猜后看" is the same prediction record, not a
    second schema.
  - G5 validates its ledger through the vibe-knowledge G1 gate
    (services.narration_source_ledger.verify_source_ledger), injected
    so tests can substitute a stub; un-injected it defaults to the
    real gate, never to a silent pass.

All verifiers are fail-closed pure functions: they take plain mappings,
return {"passed": bool, "issues": [...]}, and never touch the DB, the
network, or an LLM. Issue dicts carry gate / field / code / message,
the same shape as services.learner_evidence and
services.physics_contracts.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Optional, Sequence

from services.learner_evidence import verify_evidence_chain
from services.narration_source_ledger import verify_source_ledger

__all__ = [
    "build_evidence_chain",
    "classify_shortlist_kind",
    "evidence_sample",
    "example_fact_check_review",
    "example_feynman_cycle",
    "example_grading_questions",
    "example_literacy_lesson",
    "example_poe_leaking_lesson",
    "example_poe_lesson",
    "example_research_plan",
    "example_zpd_lesson",
    "resolve_answer_key_to_value",
    "route_grading_path",
    "verify_fact_check_review",
    "verify_feynman_cycle",
    "verify_grading_routing",
    "verify_literacy_lesson",
    "verify_poe_cycle",
    "verify_research_ledger",
    "verify_zpd_cycle",
]


# ── shared helpers ──────────────────────────────────────────────────


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _norm_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).casefold()


def _issue(issues: list, gate: str, field: str, code: str, message: str) -> None:
    issues.append({"gate": gate, "field": field, "code": code, "message": message})


def _result(issues: list) -> dict:
    return {"passed": not issues, "issues": issues}


def _normalize_ledger_result(result: object) -> tuple[bool, list]:
    """Accept a ledger_check result as a Mapping or an object with .passed."""
    if isinstance(result, Mapping):
        return bool(result.get("passed")), list(result.get("issues") or [])
    passed = bool(getattr(result, "passed", False))
    issues = getattr(result, "issues", []) or []
    return passed, [_ledger_issue_to_dict(i) for i in issues]


def _ledger_issue_to_dict(issue: object) -> dict:
    if isinstance(issue, Mapping):
        return {
            "gate": str(issue.get("gate", "")),
            "field": str(issue.get("field", "")),
            "code": str(issue.get("code", "")),
            "message": str(issue.get("message", "")),
        }
    return {
        "gate": "",
        "field": str(getattr(issue, "field", "")),
        "code": str(getattr(issue, "code", "")),
        "message": str(getattr(issue, "message", "")),
    }


# ── evidence-chain builders (byoungd G1 shape, reused, not redefined) ──


def evidence_sample(
    *,
    phase: str,
    task: str,
    independent_result: str,
    outcome: str,
    evidence_location: str,
    tools_used: Optional[Sequence[str]] = None,
    conditions: Optional[str] = None,
    delay_days: Optional[int] = None,
    prompts_removed: Optional[Sequence[str]] = None,
    changed: Optional[Sequence[str]] = None,
    changed_condition: Optional[str] = None,
    date: Optional[str] = None,
) -> dict:
    """Build one byoungd G1 evidence-chain sample.

    Phases are baseline / immediate / delayed / transfer; outcome is
    pass / fail / partial. The sample shape is exactly what
    services.learner_evidence.verify_evidence_chain checks. The extra
    keyword arguments carry the fields that gate checks: baseline
    tools_used, immediate conditions, delayed delay_days /
    prompts_removed, transfer changed_condition; each is only
    included when given.
    """
    sample: dict = {
        "phase": phase,
        "task": task,
        "independent_result": independent_result,
        "outcome": outcome,
        "evidence_location": evidence_location,
    }
    if tools_used is not None:
        sample["tools_used"] = list(tools_used)
    if conditions is not None:
        sample["conditions"] = conditions
    if delay_days is not None:
        sample["delay_days"] = delay_days
    if prompts_removed is not None:
        sample["prompts_removed"] = list(prompts_removed)
    if changed is not None:
        sample["changed"] = list(changed)
    if changed_condition is not None:
        sample["changed_condition"] = changed_condition
    if date is not None:
        sample["date"] = date
    return sample


def build_evidence_chain(
    *,
    question: str,
    completion_standard: str,
    samples: Mapping[str, Mapping[str, Any]],
    statements: Optional[Mapping[str, Any]] = None,
    decision: Optional[Mapping[str, Any]] = None,
) -> dict:
    """Build a byoungd G1 evidence chain from per-phase samples.

    ``samples`` maps baseline / immediate / delayed / transfer to the
    dicts produced by evidence_sample. ``statements`` (fact /
    explanation / hypothesis columns + cannot_conclude) and
    ``decision`` (verdict, next minimal task, one changed condition,
    next review date) are the chain-level parts the gate checks; pass
    them when the chain is meant to pass verify_evidence_chain.
    """
    chain: dict = {
        "question": question,
        "completion_standard": completion_standard,
        "samples": dict(samples),
    }
    if statements is not None:
        chain["statements"] = dict(statements)
    if decision is not None:
        chain["decision"] = dict(decision)
    return chain


def check_evidence_chain(chain: Mapping[str, Any]) -> dict:
    """Run the byoungd G1 gate on a chain built by build_evidence_chain."""
    return verify_evidence_chain(chain)


# ── G1 · POE inquiry cycle ──────────────────────────────────────────
# Source: skills/agent-runtime/predict-observe-explain/SKILL.md +
# references/inquiry-lesson.md + references/theory.md (OpenMAIC).
# Prediction records reuse the Visualize G4 tryOut shape and the edulab
# G6 "先猜后看" shape: one prediction record, filled in two passes
# (prediction first, observation + explanation after), never two schemas.

_POE_JUDGEMENT_WORDS = (
    "正确",
    "错误",
    "猜中了",
    "答对了",
    "答错了",
    "correct",
    "wrong",
    "you guessed right",
    "good guess",
)

_POE_OVERCLAIM_PHRASES = (
    "已经完全掌握",
    "概念已稳定转变",
    "长期掌握",
    "真实实验能力已证明",
    "stable mastery",
    "fully mastered",
    "conceptual change is complete",
)

_POE_OBSERVATION_KINDS = ("measured", "video", "dataset", "model")


def _poe_page_surfaces(page: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(field, text) surfaces of one lesson page that can leak a result."""
    surfaces = []
    for field in (
        "title",
        "text",
        "narration",
        "thumbnail_text",
        "options",
        "analysis",
        "role_speech",
        "prompt",
    ):
        value = page.get(field)
        if isinstance(value, str) and value.strip():
            surfaces.append((field, value))
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item.strip():
                    surfaces.append((field, item))
    return surfaces


def _poe_leak_hits(text: str, result_terms: Sequence[str]) -> list[str]:
    haystack = _norm_text(text)
    return [term for term in result_terms if _norm_text(term) in haystack]


def verify_poe_cycle(
    lesson: object,
    *,
    result_terms: Optional[Sequence[str]] = None,
) -> dict:
    """Gate one POE inquiry lesson. Fail-closed; every failure lists a cause.

    ``result_terms`` are the expected-outcome wordings the leak audit
    scans for (e.g. ["同时落地", "加速度相同"]). The audit cannot run
    without them, so a missing list fails the gate instead of passing
    silently. Pages are dicts with a "kind" in prediction / observation /
    explanation / teacher_summary / boundary; the observation page is
    the first page whose kind is "observation".
    """
    issues: list = []
    if not isinstance(lesson, Mapping):
        _issue(issues, "p1", "", "not_an_object", "lesson must be an object")
        return _result(issues)

    pages = lesson.get("pages")
    if not isinstance(pages, list) or not pages:
        _issue(issues, "p1", "pages", "missing_pages", "pages must be a non-empty list")
        pages = []
    kinds = [p.get("kind") if isinstance(p, Mapping) else None for p in pages]
    if "prediction" not in kinds:
        _issue(
            issues,
            "p1",
            "pages",
            "missing_prediction_page",
            "a prediction page is required",
        )
    if "observation" not in kinds:
        _issue(
            issues,
            "p1",
            "pages",
            "missing_observation_page",
            "an observation page is required",
        )
    if "explanation" not in kinds:
        _issue(
            issues,
            "p1",
            "pages",
            "missing_explanation_page",
            "an explanation page is required",
        )
    obs_idx = kinds.index("observation") if "observation" in kinds else len(pages)

    # p1 — prediction + reason recorded before any result appears.
    record = lesson.get("prediction_record")
    if not isinstance(record, Mapping):
        _issue(
            issues,
            "p1",
            "prediction_record",
            "missing_prediction_record",
            "a prediction record is required",
        )
        record = {}
    if not _non_empty_str(record.get("prediction")):
        _issue(
            issues,
            "p1",
            "prediction_record.prediction",
            "missing_prediction",
            "prediction must be a non-empty string",
        )
    uncertain = record.get("uncertain") is True
    if not _non_empty_str(record.get("reason")):
        if (
            uncertain
            and isinstance(record.get("considered_alternatives"), list)
            and record["considered_alternatives"]
        ):
            pass
        else:
            _issue(
                issues,
                "p1",
                "prediction_record.reason",
                "missing_reason",
                "prediction needs a reason, or 'uncertain' with the alternatives considered",
            )
    if record.get("recorded_before_result") is not True:
        _issue(
            issues,
            "p1",
            "prediction_record.recorded_before_result",
            "prediction_not_before_result",
            "prediction must be recorded before any result, answer, derivation or full explanation appears",
        )
    original = record.get("original_text")
    if _non_empty_str(original) and original != record.get("prediction"):
        revisions = record.get("revisions")
        if not isinstance(revisions, list) or not revisions:
            _issue(
                issues,
                "p1",
                "prediction_record.original_text",
                "prediction_rewritten",
                "original prediction text was changed without a revision entry; revisions belong in the explanation column",
            )
        else:
            for pos, rev in enumerate(revisions):
                if not isinstance(rev, Mapping) or not _non_empty_str(rev.get("note")):
                    _issue(
                        issues,
                        "p1",
                        f"prediction_record.revisions[{pos}].note",
                        "revision_without_note",
                        "each revision needs a note saying what changed and why",
                    )
    feedback = lesson.get("prediction_feedback")
    if isinstance(feedback, str) and feedback.strip():
        hits = [
            w for w in _POE_JUDGEMENT_WORDS if _norm_text(w) in _norm_text(feedback)
        ]
        if hits:
            _issue(
                issues,
                "p1",
                "prediction_feedback",
                "prediction_feedback_judges",
                f"prediction-phase feedback must only clarify conditions or probe reasons, not judge: {hits}",
            )

    # p2 — whole-page leak audit on every surface at or before observation.
    if result_terms is None or not list(result_terms):
        _issue(
            issues,
            "p2",
            "result_terms",
            "missing_result_terms",
            "leak audit needs the expected-outcome wordings; without them the audit cannot run",
        )
        result_terms = []
    for idx, page in enumerate(pages):
        if not isinstance(page, Mapping):
            continue
        if idx > obs_idx:
            continue
        for field, text in _poe_page_surfaces(page):
            hits = _poe_leak_hits(text, result_terms)
            if hits:
                _issue(
                    issues,
                    "p2",
                    f"pages[{idx}].{field}",
                    "result_leaked",
                    f"page {idx} ({page.get('kind')}) leaks the result before observation: {hits}",
                )
        if idx == obs_idx:
            title = page.get("title")
            prompt = page.get("prompt")
            for field, text in (("title", title), ("prompt", prompt)):
                if isinstance(text, str):
                    hits = _poe_leak_hits(text, result_terms)
                    if hits:
                        _issue(
                            issues,
                            "p2",
                            f"pages[{idx}].{field}",
                            "observation_page_not_neutral",
                            f"observation page {field} must stay neutral: {hits}",
                        )

    # p3 — submit path: a prediction-only submit must not hand out the
    # answer. Do not assume hasAnswer:false closes AI grading.
    submit = lesson.get("submit_path")
    if not isinstance(submit, Mapping):
        _issue(
            issues,
            "p3",
            "submit_path",
            "submit_path_unverified",
            "the submit path must be verified; do not assume hasAnswer:false closes grading",
        )
    else:
        graded = submit.get("graded_on_submit") is True
        blocked = submit.get("prediction_only_submit_blocked") is True
        two_fill = submit.get("two_fill_record") is True
        if graded and not blocked and not two_fill:
            _issue(
                issues,
                "p3",
                "submit_path",
                "submit_leaks_answer",
                "submitting a prediction-only record must be blocked or use the two-fill record; otherwise submit hands out the answer early",
            )

    # p4 — observation recorded separately from explanation; data labelled.
    obs_record = lesson.get("observation_record")
    if not isinstance(obs_record, Mapping):
        _issue(
            issues,
            "p4",
            "observation_record",
            "missing_observation_record",
            "an observation record, separate from the explanation, is required",
        )
        obs_record = {}
    observations = obs_record.get("observations")
    if (
        not isinstance(observations, list)
        or not observations
        or not all(_non_empty_str(o) for o in observations)
    ):
        _issue(
            issues,
            "p4",
            "observation_record.observations",
            "missing_observations",
            "observation record needs at least one non-empty observation",
        )
    if obs_record.get("separate_from_explanation") is not True:
        _issue(
            issues,
            "p4",
            "observation_record.separate_from_explanation",
            "observation_merged_with_explanation",
            "observation must be recorded separately from the explanation",
        )
    source = lesson.get("observation_source")
    if not isinstance(source, Mapping):
        _issue(
            issues,
            "p4",
            "observation_source",
            "missing_observation_source",
            "observation source, units, controls, approximations and limits are required",
        )
        source = {}
    if source.get("kind") not in _POE_OBSERVATION_KINDS:
        _issue(
            issues,
            "p4",
            "observation_source.kind",
            "bad_observation_kind",
            "observation kind must be measured, video, dataset or model",
        )
    if not _non_empty_str(source.get("source")):
        _issue(
            issues,
            "p4",
            "observation_source.source",
            "missing_observation_source_name",
            "observation source must be named",
        )
    for field in ("controls", "approximations", "limits"):
        if not isinstance(source.get(field), list):
            _issue(
                issues,
                "p4",
                f"observation_source.{field}",
                "missing_observation_context",
                f"observation {field} must be listed (an empty list is allowed only when there genuinely are none)",
            )
    if (
        source.get("kind") == "model"
        and source.get("labelled_model_output") is not True
    ):
        _issue(
            issues,
            "p4",
            "observation_source.labelled_model_output",
            "model_output_posed_as_measured",
            "model output must be labelled as model output, never posed as independent measurement",
        )
    if source.get("kind") in ("measured", "dataset") and not _non_empty_str(
        source.get("unit")
    ):
        _issue(
            issues,
            "p4",
            "observation_source.unit",
            "missing_unit",
            "measured or dataset observations need a unit",
        )

    # p5 — revisit the initial prediction with specific evidence.
    explanation = lesson.get("explanation")
    if not isinstance(explanation, Mapping):
        _issue(
            issues,
            "p5",
            "explanation",
            "missing_explanation",
            "an explanation revisiting the initial prediction is required",
        )
        explanation = {}
    cites = explanation.get("cites_observations")
    if not isinstance(cites, list) or not cites:
        _issue(
            issues,
            "p5",
            "explanation.cites_observations",
            "explanation_cites_nothing",
            "explanation must cite at least one specific observation",
        )
    elif isinstance(observations, list) and any(
        (not _is_int(c)) or not 0 <= c < len(observations) for c in cites
    ):
        _issue(
            issues,
            "p5",
            "explanation.cites_observations",
            "citation_out_of_range",
            "cited observations must be indices into the observation record",
        )
    if explanation.get("stance") not in ("keep", "refine", "revise"):
        _issue(
            issues,
            "p5",
            "explanation.stance",
            "bad_stance",
            "explanation must state keep, refine or revise",
        )
    if not isinstance(explanation.get("uncertainties"), list):
        _issue(
            issues,
            "p5",
            "explanation.uncertainties",
            "missing_uncertainties",
            "explanation must list what remains uncertain (an empty list means none remain)",
        )
    if _non_empty_str(explanation.get("text")) and _norm_text(
        explanation["text"]
    ).startswith("我原来错了"):
        _issue(
            issues,
            "p5",
            "explanation.text",
            "prefilled_admission",
            "do not pre-fill 'I was wrong'; the learner writes their own revision",
        )

    # p6 — boundary test changes only a necessary condition.
    boundary = lesson.get("boundary_test")
    if not isinstance(boundary, Mapping):
        _issue(
            issues,
            "p6",
            "boundary_test",
            "missing_boundary_test",
            "a boundary test that changes only a necessary condition is required",
        )
        boundary = {}
    if not _non_empty_str(boundary.get("question")):
        _issue(
            issues,
            "p6",
            "boundary_test.question",
            "missing_boundary_question",
            "boundary test needs a question",
        )
    elif _poe_leak_hits(boundary["question"], result_terms):
        _issue(
            issues,
            "p6",
            "boundary_test.question",
            "boundary_question_leaks_answer",
            "boundary question must not leak its answer",
        )
    if not _non_empty_str(boundary.get("changed_condition")):
        _issue(
            issues,
            "p6",
            "boundary_test.changed_condition",
            "missing_changed_condition",
            "boundary test must name the one necessary condition it changes",
        )
    unchanged = boundary.get("unchanged_conditions")
    if not isinstance(unchanged, list) or not unchanged:
        _issue(
            issues,
            "p6",
            "boundary_test.unchanged_conditions",
            "missing_unchanged_conditions",
            "boundary test must list the conditions it keeps unchanged",
        )

    # p7 — one activity proves nothing about stable mastery.
    if lesson.get("claims_stable_mastery") is True:
        _issue(
            issues,
            "p7",
            "claims_stable_mastery",
            "one_activity_claims_mastery",
            "one model activity, one correct answer or one total score proves nothing about stable conceptual change, long-term mastery or real experiment ability",
        )
    conclusion = lesson.get("conclusion")
    if isinstance(conclusion, str):
        hits = [
            p for p in _POE_OVERCLAIM_PHRASES if _norm_text(p) in _norm_text(conclusion)
        ]
        if hits:
            _issue(
                issues,
                "p7",
                "conclusion",
                "conclusion_overclaims",
                f"conclusion overclaims from one activity: {hits}",
            )

    # p8 — optional tryOut (Visualize G4 shape): check runs on sim.* only.
    tryout = record.get("tryout") if isinstance(record, Mapping) else None
    if tryout is not None:
        if not isinstance(tryout, Mapping):
            _issue(
                issues,
                "p8",
                "prediction_record.tryout",
                "bad_tryout",
                "tryout must be an object",
            )
        else:
            check = tryout.get("check")
            if not isinstance(check, Mapping):
                _issue(
                    issues,
                    "p8",
                    "prediction_record.tryout.check",
                    "bad_tryout_check",
                    "tryout check must be an object with sim_keys",
                )
            else:
                sim_keys = check.get("sim_keys")
                if (
                    not isinstance(sim_keys, list)
                    or not sim_keys
                    or not all(
                        isinstance(k, str) and k.startswith("sim.") for k in sim_keys
                    )
                ):
                    _issue(
                        issues,
                        "p8",
                        "prediction_record.tryout.check.sim_keys",
                        "tryout_check_not_on_sim",
                        "tryout check may only test sim.* output",
                    )
                src = check.get("src")
                if (
                    isinstance(src, str)
                    and _norm_text(src)
                    and any(w in _norm_text(src) for w in ("document", "window", "dom"))
                ):
                    _issue(
                        issues,
                        "p8",
                        "prediction_record.tryout.check.src",
                        "tryout_check_reads_dom",
                        "tryout check must test sim output, never DOM state",
                    )
            if tryout.get("auto_pause") is not True:
                _issue(
                    issues,
                    "p8",
                    "prediction_record.tryout.auto_pause",
                    "tryout_no_auto_pause",
                    "playback must auto-pause on a step with an unverified tryOut",
                )
            if tryout.get("reevaluate_on_change") is not True:
                _issue(
                    issues,
                    "p8",
                    "prediction_record.tryout.reevaluate_on_change",
                    "tryout_not_reevaluated",
                    "every slider drag or variant change must re-run the check",
                )
    return _result(issues)


def poe_record_to_sample(
    record: Mapping[str, Any],
    *,
    phase: str,
    task: str,
    evidence_location: str,
    outcome: str = "pass",
    **extra: Any,
) -> dict:
    """Turn one POE prediction record into a byoungd G1 evidence sample.

    The independent result is the learner's own prediction + reason
    (plus observation / explanation once they exist); the record stays
    the learner's words, it is not rewritten into a verdict. Extra
    keyword arguments are the evidence_sample chain fields
    (tools_used, conditions, delay_days, prompts_removed, changed,
    changed_condition, date) and are forwarded unchanged.
    """
    parts = []
    if _non_empty_str(record.get("prediction")):
        parts.append(f"预测：{record['prediction']}")
    if _non_empty_str(record.get("reason")):
        parts.append(f"理由：{record['reason']}")
    observations = record.get("observations")
    if isinstance(observations, list) and observations:
        parts.append("观察：" + "；".join(str(o) for o in observations))
    if _non_empty_str(record.get("explanation")):
        parts.append(f"解释：{record['explanation']}")
    return evidence_sample(
        phase=phase,
        task=task,
        independent_result="；".join(parts) if parts else "(no prediction recorded)",
        outcome=outcome,
        evidence_location=evidence_location,
        **extra,
    )


# ── G2 · ZPD exercise-lesson cycle ──────────────────────────────────
# Source: skills/agent-runtime/zone-of-proximal-development/SKILL.md +
# references/exercise-lesson.md + references/theory.md (OpenMAIC).
# The minimal learning record reuses the byoungd G1 four-time-point
# shape through build_evidence_chain; nothing new is invented for it.

_ZPD_FORBIDDEN_ABILITY_BASIS = (
    "self_claimed_beginner",
    "grade",
    "one_wrong_answer",
    "one_question_accuracy",
)

_ZPD_MENTAL_STATE_PHRASES = ("心里其实", "其实心里", "内心想", "你觉得自己")

_ZPD_SUPPORT_HELP = {
    "missed_condition": ("point_at_condition", "directional_question"),
    "too_many_steps": ("step_card", "diagram", "partial_task"),
    "missing_knowledge": ("brief_explicit_teaching", "worked_other_example"),
    "repeated_failure": ("shrink_goal", "prerequisite_task", "other_representation"),
}

_ZPD_RECHECK_CHANGES = ("numbers", "surface", "none")


def verify_zpd_cycle(lesson: object) -> dict:
    """Gate one ZPD exercise lesson. Fail-closed; every failure lists a cause.

    Lesson shape: goal / success_standard, attempt {task, answer,
    reason, shown_before {solution, hint, answer}}, diagnosis
    {questions [{text, leaks_previous}], judgement {evidence,
    interpretation}}, supports [{stuck_point, help_kind, help,
    learner_action, walked_full_reasoning}], fading {faded, basis,
    key_action}, recheck {task, answer, new_rules, changed,
    answer_coincides_with_demo}, record {first_attempt, help_given,
    saw_answer, completed_unaided, faded, recheck_outcome, next_step,
    pending}, mastery_claimed.
    """
    issues: list = []
    if not isinstance(lesson, Mapping):
        _issue(issues, "z1", "", "not_an_object", "lesson must be an object")
        return _result(issues)
    if not _non_empty_str(lesson.get("goal")):
        _issue(
            issues,
            "z1",
            "goal",
            "missing_goal",
            "lesson goal must be a non-empty string",
        )
    if not _non_empty_str(lesson.get("success_standard")):
        _issue(
            issues,
            "z1",
            "success_standard",
            "missing_success_standard",
            "success standard must be a non-empty string",
        )

    # z1 — independent attempt first, nothing shown beforehand.
    attempt = lesson.get("attempt")
    if not isinstance(attempt, Mapping):
        _issue(
            issues,
            "z1",
            "attempt",
            "missing_attempt",
            "an independent attempt is required first",
        )
        attempt = {}
    if not _non_empty_str(attempt.get("task")):
        _issue(
            issues,
            "z1",
            "attempt.task",
            "missing_attempt_task",
            "attempt task must be a non-empty string",
        )
    if not _non_empty_str(attempt.get("answer")):
        _issue(
            issues,
            "z1",
            "attempt.answer",
            "missing_attempt_answer",
            "attempt must record the learner's own answer",
        )
    if not _non_empty_str(attempt.get("reason")):
        _issue(
            issues,
            "z1",
            "attempt.reason",
            "missing_attempt_reason",
            "attempt must record the reason for a key step",
        )
    shown = attempt.get("shown_before")
    if not isinstance(shown, Mapping):
        _issue(
            issues,
            "z1",
            "attempt.shown_before",
            "missing_shown_before",
            "attempt must state what was shown before it",
        )
        shown = {}
    for field in ("solution", "hint", "answer"):
        if shown.get(field) is True:
            _issue(
                issues,
                "z1",
                f"attempt.shown_before.{field}",
                "attempt_not_independent",
                f"first attempt must come before any {field} is shown",
            )

    # z2 — single-question diagnosis; evidence-linked judgement only.
    diagnosis = lesson.get("diagnosis")
    if not isinstance(diagnosis, Mapping):
        _issue(
            issues,
            "z2",
            "diagnosis",
            "missing_diagnosis",
            "a diagnosis step is required",
        )
        diagnosis = {}
    questions = diagnosis.get("questions")
    if not isinstance(questions, list) or not questions:
        _issue(
            issues,
            "z2",
            "diagnosis.questions",
            "missing_diagnosis_questions",
            "diagnosis needs at least one question",
        )
    else:
        for pos, q in enumerate(questions):
            if not isinstance(q, Mapping) or not _non_empty_str(q.get("text")):
                _issue(
                    issues,
                    "z2",
                    f"diagnosis.questions[{pos}].text",
                    "bad_diagnosis_question",
                    "diagnosis question must be a non-empty string",
                )
            elif q.get("leaks_previous") is True:
                _issue(
                    issues,
                    "z2",
                    f"diagnosis.questions[{pos}].leaks_previous",
                    "diagnosis_leaks_previous_answer",
                    "a later question in the same round must not leak the previous answer",
                )
    basis = diagnosis.get("ability_basis")
    if basis in _ZPD_FORBIDDEN_ABILITY_BASIS:
        _issue(
            issues,
            "z2",
            "diagnosis.ability_basis",
            "ability_judged_from_one_signal",
            "never judge ability from a self-claimed level, a grade, one wrong answer, or one question's accuracy",
        )
    judgement = diagnosis.get("judgement")
    if not isinstance(judgement, Mapping):
        _issue(
            issues,
            "z2",
            "diagnosis.judgement",
            "missing_judgement",
            "judgement must link evidence to an interpretation",
        )
        judgement = {}
    if not _non_empty_str(judgement.get("evidence")):
        _issue(
            issues,
            "z2",
            "diagnosis.judgement.evidence",
            "judgement_without_evidence",
            "judgement must quote what the learner actually wrote or did",
        )
    interpretation = judgement.get("interpretation")
    if not _non_empty_str(interpretation):
        _issue(
            issues,
            "z2",
            "diagnosis.judgement.interpretation",
            "missing_interpretation",
            "judgement needs an interpretation",
        )
    else:
        if "可能" not in interpretation:
            _issue(
                issues,
                "z2",
                "diagnosis.judgement.interpretation",
                "interpretation_not_hedged",
                "interpretation must stay hedged ('you wrote…, this may mean…'), never stated as fact",
            )
        hits = [p for p in _ZPD_MENTAL_STATE_PHRASES if p in interpretation]
        if hits:
            _issue(
                issues,
                "z2",
                "diagnosis.judgement.interpretation",
                "claims_unspoken_mental_state",
                f"never write an unspoken mental state as fact: {hits}",
            )
        if "最近发展区" in interpretation and "测出" in interpretation:
            _issue(
                issues,
                "z2",
                "diagnosis.judgement.interpretation",
                "claims_to_measure_zpd",
                "one question cannot measure the zone of proximal development",
            )

    # z3 — scaffold by observed stuck-point, one chunk, never the whole chain.
    supports = lesson.get("supports")
    if not isinstance(supports, list):
        _issue(
            issues,
            "z3",
            "supports",
            "missing_supports",
            "supports must be a list (possibly empty)",
        )
        supports = []
    for pos, support in enumerate(supports):
        field = f"supports[{pos}]"
        if not isinstance(support, Mapping):
            _issue(issues, "z3", field, "bad_support", "support must be an object")
            continue
        stuck = support.get("stuck_point")
        if stuck not in _ZPD_SUPPORT_HELP:
            _issue(
                issues,
                "z3",
                f"{field}.stuck_point",
                "bad_stuck_point",
                "stuck_point must be missed_condition, too_many_steps, missing_knowledge or repeated_failure",
            )
            continue
        if support.get("help_kind") not in _ZPD_SUPPORT_HELP[stuck]:
            _issue(
                issues,
                "z3",
                f"{field}.help_kind",
                "help_mismatches_stuck_point",
                f"help for {stuck} must be one of {_ZPD_SUPPORT_HELP[stuck]}",
            )
        if not _non_empty_str(support.get("help")):
            _issue(
                issues,
                "z3",
                f"{field}.help",
                "missing_help",
                "support needs its help text",
            )
        if not _non_empty_str(support.get("learner_action")):
            _issue(
                issues,
                "z3",
                f"{field}.learner_action",
                "missing_learner_action",
                "support must leave the learner a clear action to take",
            )
        if support.get("walked_full_reasoning") is True:
            _issue(
                issues,
                "z3",
                f"{field}.walked_full_reasoning",
                "walked_whole_reasoning",
                "never walk the whole reasoning in the same reply; give one sufficient chunk, then wait",
            )

    # z4 — fading is judged by the learner taking over the key action.
    fading = lesson.get("fading")
    if not isinstance(fading, Mapping):
        _issue(issues, "z4", "fading", "missing_fading", "a fading step is required")
        fading = {}
    if fading.get("basis") != "learner_took_key_action":
        _issue(
            issues,
            "z4",
            "fading.basis",
            "fading_basis_not_learner_action",
            "fading is judged by the learner taking over the key action, not by page-turns or practice counts",
        )
    if not _non_empty_str(fading.get("key_action")):
        _issue(
            issues,
            "z4",
            "fading.key_action",
            "missing_key_action",
            "fading must name the key action the learner took over",
        )
    faded = fading.get("faded")
    if not isinstance(faded, list) or not faded:
        _issue(
            issues,
            "z4",
            "fading.faded",
            "nothing_faded",
            "fading must name at least one support that was removed",
        )

    # z5 — independent re-check: same knowledge, steps and difficulty.
    recheck = lesson.get("recheck")
    if not isinstance(recheck, Mapping):
        _issue(
            issues,
            "z5",
            "recheck",
            "missing_recheck",
            "an independent re-check task is required",
        )
        recheck = {}
    if not _non_empty_str(recheck.get("task")):
        _issue(
            issues,
            "z5",
            "recheck.task",
            "missing_recheck_task",
            "re-check task must be a non-empty string",
        )
    new_rules = recheck.get("new_rules")
    if new_rules is None:
        new_rules = []
    if not isinstance(new_rules, list):
        _issue(
            issues,
            "z5",
            "recheck.new_rules",
            "bad_new_rules",
            "new_rules must be a list",
        )
    elif new_rules:
        _issue(
            issues,
            "z5",
            "recheck.new_rules",
            "recheck_adds_untaught_rule",
            "re-check must not add an untaught new rule; new difficulty is a separate challenge",
        )
    if recheck.get("changed") not in _ZPD_RECHECK_CHANGES:
        _issue(
            issues,
            "z5",
            "recheck.changed",
            "bad_recheck_change",
            "re-check should change only numbers or surface context, never the goal",
        )
    if recheck.get("answer_coincides_with_demo") is True:
        _issue(
            issues,
            "z5",
            "recheck.answer_coincides_with_demo",
            "recheck_answer_coincides",
            "demo / assisted-task and new-task answers must not coincide by accident",
        )
    if _non_empty_str(recheck.get("task")) and _non_empty_str(attempt.get("task")):
        if _norm_text(recheck["task"]) == _norm_text(attempt["task"]):
            _issue(
                issues,
                "z5",
                "recheck.task",
                "recheck_repeats_attempt",
                "re-check must be a new task, not the original task restated",
            )

    # z6 — minimal learning record: unhappened items stay pending.
    record = lesson.get("record")
    if not isinstance(record, Mapping):
        _issue(
            issues,
            "z6",
            "record",
            "missing_record",
            "a minimal learning record is required",
        )
        record = {}
    if not _non_empty_str(record.get("first_attempt")):
        _issue(
            issues,
            "z6",
            "record.first_attempt",
            "missing_first_attempt",
            "record must keep the first attempt in the learner's own words",
        )
    if not isinstance(record.get("help_given"), list):
        _issue(
            issues,
            "z6",
            "record.help_given",
            "missing_help_given",
            "record must list what help was actually given",
        )
    if not isinstance(record.get("saw_answer"), bool):
        _issue(
            issues,
            "z6",
            "record.saw_answer",
            "missing_saw_answer",
            "record must state whether the learner has seen the target answer",
        )
    if not isinstance(record.get("faded"), list):
        _issue(
            issues,
            "z6",
            "record.faded",
            "missing_faded",
            "record must list what support was faded",
        )
    pending = record.get("pending")
    if not isinstance(pending, list):
        _issue(
            issues,
            "z6",
            "record.pending",
            "missing_pending",
            "record must list what has not happened yet as pending",
        )
        pending = []
    if record.get("completed_unaided") is None and "completed_unaided" not in pending:
        _issue(
            issues,
            "z6",
            "record.pending",
            "unhappened_not_pending",
            "what has not happened stays pending; never pre-fill it",
        )
    if record.get("recheck_outcome") is None and "recheck_outcome" not in pending:
        _issue(
            issues,
            "z6",
            "record.pending",
            "unhappened_not_pending",
            "what has not happened stays pending; never pre-fill it",
        )
    prefilled = record.get("prefilled_claims")
    if isinstance(prefilled, list) and prefilled:
        _issue(
            issues,
            "z6",
            "record.prefilled_claims",
            "prefilled_outcome",
            "never pre-fill success, misunderstanding or progress for what has not happened",
        )

    # z7 — one independent success supports only this question, done unaided.
    if lesson.get("mastery_claimed") is True:
        _issue(
            issues,
            "z7",
            "mastery_claimed",
            "one_success_claims_mastery",
            "one independent success only supports 'this question was completed without step hints', never 'this class is fully mastered'",
        )

    # z8 — cross-leak: help text must not contain the re-check answer.
    recheck_answer = recheck.get("answer")
    if _non_empty_str(recheck_answer):
        for pos, support in enumerate(supports):
            if isinstance(support, Mapping) and _non_empty_str(support.get("help")):
                if _norm_text(recheck_answer) in _norm_text(support["help"]):
                    _issue(
                        issues,
                        "z8",
                        f"supports[{pos}].help",
                        "help_leaks_recheck_answer",
                        "help text must not contain the re-check answer",
                    )
    return _result(issues)


def zpd_record_to_samples(
    record: Mapping[str, Any],
    *,
    question: str,
    completion_standard: str,
    tasks: Mapping[str, str],
    evidence_locations: Mapping[str, str],
    outcomes: Optional[Mapping[str, str]] = None,
    extra_samples: Optional[Mapping[str, Mapping[str, Any]]] = None,
    statements: Optional[Mapping[str, Any]] = None,
    decision: Optional[Mapping[str, Any]] = None,
) -> Optional[dict]:
    """Build a byoungd G1 evidence chain from a ZPD minimal record.

    Baseline is the first attempt, immediate is what the learner
    completed unaided after help, delayed is the re-check outcome,
    transfer is the next step once it has actually happened. Returns
    None (no chain) when any phase has not happened yet — an unhappened
    phase stays pending and is never pre-filled into a chain.
    """
    outcomes = outcomes or {}
    extra_samples = extra_samples or {}
    phases = ("baseline", "immediate", "delayed", "transfer")
    samples: dict[str, dict] = {}
    results = {
        "baseline": record.get("first_attempt"),
        "immediate": record.get("completed_unaided"),
        "delayed": record.get("recheck_outcome"),
        "transfer": record.get("next_step_outcome"),
    }
    for phase in phases:
        result = results.get(phase)
        if not _non_empty_str(result):
            return None
        extra = extra_samples.get(phase) or {}
        samples[phase] = evidence_sample(
            phase=phase,
            task=tasks.get(phase, question),
            independent_result=str(result),
            outcome=outcomes.get(phase, "pass"),
            evidence_location=evidence_locations.get(phase, ""),
            **extra,
        )
    return build_evidence_chain(
        question=question,
        completion_standard=completion_standard,
        samples=samples,
        statements=statements,
        decision=decision,
    )


# ── G3 · K12 core-literacy lesson contract ──────────────────────────
# Source: skills/agent-runtime/k12-core-literacy-planning/SKILL.md +
# references/core-literacy.md + references/subjects/mathematics.md
# (OpenMAIC). Boundary: the skill gives dimension wording and design
# guidance only — NO standard-clause numbers or KU mapping. This gate
# never invents them: any standard-clause number in a plan fails
# unless the caller passes verified_standard_refs=True.

_K3_VISIBLE_VERBS = (
    "标注",
    "建模",
    "比较",
    "论证",
    "检验",
    "修订",
    "设计",
    "决定",
    "创建",
    "展示",
    "annotate",
    "model",
    "compare",
    "justify",
    "test",
    "revise",
    "design",
    "decide",
    "create",
    "present",
)

_K3_WEAK_GOALS = ("理解", "掌握", "培养思维", "了解", "知道")

_K3_BANNED_TITLES = ("概念介绍", "知识讲解", "案例分析", "课堂总结")

_K3_MATH_STAGE_ARCS = {
    "primary_1_3": ["情境问题", "操作感知", "建立表象", "练习表达"],
    "primary_4_6": ["真实问题", "抽象列式", "策略比较", "反思表达"],
    "junior": ["情境问题", "数学抽象", "推理求解", "模型解释", "迁移"],
    "senior": ["真实情境", "数学化", "建模求解", "论证反思", "拓展"],
}

_K3_MATH_DIMENSIONS = {
    "primary": [
        "会用数学的眼光观察现实世界",
        "会用数学的思维思考现实世界",
        "会用数学的语言表达现实世界",
        "数感",
        "量感",
        "符号意识",
        "运算能力",
        "几何直观",
        "空间观念",
        "推理意识",
        "数据意识",
        "模型意识",
        "应用意识",
        "创新意识",
    ],
    "junior": [
        "会用数学的眼光观察现实世界",
        "会用数学的思维思考现实世界",
        "会用数学的语言表达现实世界",
        "抽象能力",
        "运算能力",
        "几何直观",
        "空间观念",
        "推理能力",
        "数据观念",
        "模型观念",
        "应用意识",
        "创新意识",
    ],
    "senior": ["数学抽象", "逻辑推理", "数学建模", "直观想象", "数学运算", "数据分析"],
}

_K3_KNOWN_MATH_MISCONCEPTIONS = (
    "按关键词选运算",
    "式子对但说不清含义",
    "把第一种方法当唯一方法",
)


def verify_literacy_lesson(
    plan: object,
    *,
    verified_standard_refs: bool = False,
    known_misconceptions: Optional[Sequence[str]] = None,
) -> dict:
    """Gate one K12 core-literacy lesson plan. Fail-closed.

    Plan shape: subject, stage (primary_1_3 / primary_4_6 / junior /
    senior), dimensions [{name, action, evidence}], context
    {description, survives_to_transfer, dropped_after_opening,
    is_named_exercise}, pages [{kind, title, learner_action,
    mechanism, varies, observe, establishes, distractors_from_
    misconceptions, feedback_teaches, genuine_multistep, dimension,
    produces_artifact, is_transfer}], math {stage_arc,
    misconceptions, transfer {changes, keeps_structure,
    requires_representation_and_argument}} for subject mathematics,
    standard_clause_numbers (must stay empty unless
    verified_standard_refs is True).
    """
    issues: list = []
    if not isinstance(plan, Mapping):
        _issue(issues, "k1", "", "not_an_object", "plan must be an object")
        return _result(issues)

    subject = plan.get("subject")
    stage = plan.get("stage")
    if not _non_empty_str(subject):
        _issue(
            issues,
            "k1",
            "subject",
            "missing_subject",
            "subject must be a non-empty string",
        )
    if stage not in ("primary_1_3", "primary_4_6", "junior", "senior"):
        _issue(
            issues,
            "k1",
            "stage",
            "bad_stage",
            "stage must be primary_1_3, primary_4_6, junior or senior",
        )

    # k1 — one or two literacy dimensions, written as a contract.
    dimensions = plan.get("dimensions")
    if not isinstance(dimensions, list) or not 1 <= len(dimensions) <= 2:
        _issue(
            issues,
            "k1",
            "dimensions",
            "bad_dimension_count",
            "one lesson takes exactly one or two primary literacy dimensions",
        )
        dimensions = dimensions if isinstance(dimensions, list) else []
    dimension_names: list[str] = []
    for pos, dim in enumerate(dimensions):
        field = f"dimensions[{pos}]"
        if not isinstance(dim, Mapping):
            _issue(issues, "k1", field, "bad_dimension", "dimension must be an object")
            continue
        name = dim.get("name")
        if not _non_empty_str(name):
            _issue(
                issues,
                "k1",
                f"{field}.name",
                "missing_dimension_name",
                "dimension needs a name",
            )
        else:
            dimension_names.append(str(name))
        action = dim.get("action")
        if not _non_empty_str(action):
            _issue(
                issues,
                "k1",
                f"{field}.action",
                "missing_dimension_action",
                "dimension needs a visible learner action",
            )
        elif _norm_text(action) in [_norm_text(w) for w in _K3_WEAK_GOALS]:
            _issue(
                issues,
                "k1",
                f"{field}.action",
                "weak_goal_not_a_contract",
                "understand / master / cultivate thinking is not a contract; use a visible verb",
            )
        elif not any(v in str(action) for v in _K3_VISIBLE_VERBS):
            _issue(
                issues,
                "k1",
                f"{field}.action",
                "action_not_visible",
                "contract action must use a visible verb (annotate, model, compare, justify, test, revise, design, decide, create, present)",
            )
        if not _non_empty_str(dim.get("evidence")):
            _issue(
                issues,
                "k1",
                f"{field}.evidence",
                "missing_dimension_evidence",
                "contract must name the observable evidence Z",
            )
        if subject == "mathematics" and _non_empty_str(name):
            dim_set = (
                "senior"
                if stage == "senior"
                else ("junior" if stage == "junior" else "primary")
            )
            if str(name) not in _K3_MATH_DIMENSIONS[dim_set]:
                _issue(
                    issues,
                    "k1",
                    f"{field}.name",
                    "unknown_math_dimension",
                    f"mathematics dimension must be one of the reference wordings for stage {stage}",
                )

    # k2 — the authentic context must live through to transfer.
    context = plan.get("context")
    if not isinstance(context, Mapping):
        _issue(
            issues,
            "k2",
            "context",
            "missing_context",
            "an authentic context is required",
        )
        context = {}
    if not _non_empty_str(context.get("description")):
        _issue(
            issues,
            "k2",
            "context.description",
            "missing_context_description",
            "context must be a concrete situation, not a label",
        )
    if context.get("survives_to_transfer") is not True:
        _issue(
            issues,
            "k2",
            "context.survives_to_transfer",
            "context_dropped",
            "context must survive from opening through task to transfer; a story dropped after page 1 is decoration",
        )
    if context.get("dropped_after_opening") is True:
        _issue(
            issues,
            "k2",
            "context.dropped_after_opening",
            "context_dropped",
            "context must survive from opening through task to transfer; a story dropped after page 1 is decoration",
        )
    if context.get("is_named_exercise") is True:
        _issue(
            issues,
            "k2",
            "context.is_named_exercise",
            "named_exercise_not_context",
            "a normal exercise with a person's name pasted on it is not an authentic problem",
        )

    # k3/k4 — page-type rules and titles.
    pages = plan.get("pages")
    if not isinstance(pages, list) or not pages:
        _issue(issues, "k3", "pages", "missing_pages", "pages must be a non-empty list")
        pages = []
    slide_run = 0
    has_transfer = False
    has_artifact = False
    pages_by_dimension: dict[str, int] = {}
    for pos, page in enumerate(pages):
        field = f"pages[{pos}]"
        if not isinstance(page, Mapping):
            _issue(issues, "k3", field, "bad_page", "page must be an object")
            continue
        kind = page.get("kind")
        title = page.get("title")
        if isinstance(title, str):
            hits = [t for t in _K3_BANNED_TITLES if t in title]
            if hits:
                _issue(
                    issues,
                    "k4",
                    f"{field}.title",
                    "banned_title",
                    f"titles name what learners discover or make, not {hits}",
                )
        if page.get("is_transfer") is True:
            has_transfer = True
        if page.get("produces_artifact") is True:
            has_artifact = True
        for dim_name in dimension_names:
            page_dims = page.get("dimensions")
            if page.get("dimension") == dim_name or (
                isinstance(page_dims, list) and dim_name in page_dims
            ):
                pages_by_dimension[dim_name] = pages_by_dimension.get(dim_name, 0) + 1
        if kind == "slide":
            if _non_empty_str(page.get("learner_action")):
                slide_run = 0
            else:
                slide_run += 1
                if slide_run >= 2:
                    _issue(
                        issues,
                        "k3",
                        f"{field}.learner_action",
                        "teacher_monologue_streak",
                        "slide must not become a run of teacher exposition; every slide needs a learner action",
                    )
        elif kind == "interactive":
            mechanisms = page.get("mechanisms")
            mechanism = page.get("mechanism")
            if isinstance(mechanisms, list):
                if len(mechanisms) != 1:
                    _issue(
                        issues,
                        "k3",
                        f"{field}.mechanisms",
                        "interactive_many_mechanisms",
                        "one interactive page carries exactly one mechanism",
                    )
            elif not _non_empty_str(mechanism):
                _issue(
                    issues,
                    "k3",
                    f"{field}.mechanism",
                    "missing_mechanism",
                    "one interactive page carries exactly one mechanism",
                )
            for sub in ("varies", "observe", "establishes"):
                if not _non_empty_str(page.get(sub)):
                    _issue(
                        issues,
                        "k3",
                        f"{field}.{sub}",
                        "missing_mechanism_contract",
                        f"interactive page must say what {sub}",
                    )
        elif kind == "quiz":
            if page.get("distractors_from_misconceptions") is not True:
                _issue(
                    issues,
                    "k3",
                    f"{field}.distractors_from_misconceptions",
                    "distractors_not_from_misconceptions",
                    "quiz distractors must come from real misconceptions",
                )
            if page.get("feedback_teaches") is not True:
                _issue(
                    issues,
                    "k3",
                    f"{field}.feedback_teaches",
                    "feedback_only_judges",
                    "quiz feedback must teach, not merely mark wrong",
                )
        elif kind == "pbl":
            if page.get("genuine_multistep") is not True:
                _issue(
                    issues,
                    "k3",
                    f"{field}.genuine_multistep",
                    "pbl_shell_on_exercise",
                    "pbl is for genuine multi-step inquiry, artifact or public performance, never a shell on a simple exercise",
                )
        elif kind is not None:
            _issue(
                issues,
                "k3",
                f"{field}.kind",
                "bad_page_kind",
                "page kind must be slide, interactive, quiz or pbl",
            )
    for dim_name in dimension_names:
        if pages_by_dimension.get(dim_name, 0) == 0:
            _issue(
                issues,
                "k1",
                "pages",
                "dimension_without_page",
                f"dimension {dim_name!r} has no page carrying its evidence",
            )
    if not has_transfer:
        _issue(
            issues,
            "k3",
            "pages",
            "missing_transfer_page",
            "assessment must include a transfer page into a new version of the same context",
        )
    if not has_artifact:
        _issue(
            issues,
            "k3",
            "pages",
            "missing_learner_artifact",
            "learners must produce at least one inspectable artifact",
        )

    # k5/k6 — mathematics: stage arc, misconceptions, transfer.
    if subject == "mathematics":
        math = plan.get("math")
        if not isinstance(math, Mapping):
            _issue(
                issues,
                "k5",
                "math",
                "missing_math_block",
                "mathematics lessons need the math block (stage arc, misconceptions, transfer)",
            )
            math = {}
        expected_arc = _K3_MATH_STAGE_ARCS.get(str(stage))
        if expected_arc is not None and math.get("stage_arc") != expected_arc:
            _issue(
                issues,
                "k5",
                "math.stage_arc",
                "wrong_stage_arc",
                f"stage arc for {stage} is {expected_arc}",
            )
        known = (
            list(known_misconceptions)
            if known_misconceptions is not None
            else list(_K3_KNOWN_MATH_MISCONCEPTIONS)
        )
        misconceptions = math.get("misconceptions")
        if not isinstance(misconceptions, list) or not misconceptions:
            _issue(
                issues,
                "k5",
                "math.misconceptions",
                "missing_misconceptions",
                "mathematics lessons list the typical misconceptions their distractors come from",
            )
        else:
            for m in misconceptions:
                if m not in known:
                    _issue(
                        issues,
                        "k5",
                        "math.misconceptions",
                        "unknown_misconception",
                        f"misconception {m!r} is not one of the known typical misconceptions",
                    )
        transfer = math.get("transfer")
        if not isinstance(transfer, Mapping):
            _issue(
                issues,
                "k6",
                "math.transfer",
                "missing_transfer",
                "transfer task is required",
            )
            transfer = {}
        changes = transfer.get("changes")
        if not isinstance(changes, list) or not changes:
            _issue(
                issues,
                "k6",
                "math.transfer.changes",
                "transfer_changes_nothing",
                "transfer must change numbers, constraints or surface context",
            )
        if transfer.get("keeps_structure") is not True:
            _issue(
                issues,
                "k6",
                "math.transfer.keeps_structure",
                "transfer_breaks_structure",
                "transfer changes the surface, never the mathematical structure",
            )
        if transfer.get("requires_representation_and_argument") is not True:
            _issue(
                issues,
                "k6",
                "math.transfer.requires_representation_and_argument",
                "transfer_without_representation",
                "transfer still requires representation and argument",
            )

    # k7 — never invent a standard number, quote or material fact.
    clause_numbers = plan.get("standard_clause_numbers")
    if isinstance(clause_numbers, list) and clause_numbers:
        if not verified_standard_refs:
            _issue(
                issues,
                "k7",
                "standard_clause_numbers",
                "invented_standard_number",
                "never invent a standard number; align to a named edition or say the lesson is not aligned to a specific edition",
            )
    return _result(issues)


# ── G6 · Feynman teach-back cycle ───────────────────────────────────
# Source: skills/agent-runtime/feynman-learning/SKILL.md (OpenMAIC).
# The final record is in the learner's own words; the seven items are
# the record, not a verdict. Planning language never appears in
# learner-visible titles, and a static page never claims real-time
# grading.

_FEYNMAN_PLANNING_TERMS = (
    "Teach-back",
    "Jargon Challenge",
    "Transfer",
    "概念定界",
    "缺口诊断",
    "类比破坏测试",
    "费曼循环",
    "概念变化轨迹",
)

_FEYNMAN_RECORD_FIELDS = (
    "now_can_explain",
    "first_understanding",
    "stuck_where",
    "new_explanation",
    "analogy_and_failure",
    "new_problems",
    "still_cannot",
    "next_goal",
)


def verify_feynman_cycle(cycle: object) -> dict:
    """Gate one Feynman teach-back cycle. Fail-closed.

    Cycle shape: concept, concept_boundary, audience,
    allow_answer_after_probing, initial_explanation {text,
    before_standard_content}, gaps [{description}], probing
    [{question, target_gap, gave_answer}], second_explanation {text,
    differs_from_first}, jargon_strip {terms, terms_from_learner,
    re_explained, blacklist_shown}, analogy {text, failure_points,
    learner_proposed}, transfer {task, new_situation,
    boundary_or_counterexample, leaves_original_case}, record (the
    seven items, still_cannot + next_goal as the seventh), visible_titles,
    claims_realtime_grading.
    """
    issues: list = []
    if not isinstance(cycle, Mapping):
        _issue(issues, "f1", "", "not_an_object", "cycle must be an object")
        return _result(issues)

    # f1 — learner explains first; no standard content before that.
    if not _non_empty_str(cycle.get("concept")):
        _issue(
            issues,
            "f1",
            "concept",
            "missing_concept",
            "cycle needs one learnable core concept",
        )
    if not _non_empty_str(cycle.get("concept_boundary")):
        _issue(
            issues,
            "f1",
            "concept_boundary",
            "missing_concept_boundary",
            "cycle must state what it covers and what it does not",
        )
    if not _non_empty_str(cycle.get("audience")):
        _issue(
            issues,
            "f1",
            "audience",
            "missing_audience",
            "cycle must name who the learner explains to",
        )
    initial = cycle.get("initial_explanation")
    if not isinstance(initial, Mapping) or not _non_empty_str(initial.get("text")):
        _issue(
            issues,
            "f1",
            "initial_explanation.text",
            "missing_initial_explanation",
            "no initial explanation, no Feynman cycle",
        )
    elif initial.get("before_standard_content") is not True:
        _issue(
            issues,
            "f1",
            "initial_explanation.before_standard_content",
            "standard_content_before_explanation",
            "authoritative definitions and standard procedures must not precede the initial explanation",
        )

    # f2 — one minimal gap at a time: 1-2 breakpoints.
    gaps = cycle.get("gaps")
    if not isinstance(gaps, list) or not 1 <= len(gaps) <= 2:
        _issue(
            issues,
            "f2",
            "gaps",
            "bad_gap_count",
            "fix only the 1-2 most critical breakpoints at a time",
        )
        gaps = gaps if isinstance(gaps, list) else []
    else:
        for pos, gap in enumerate(gaps):
            if not isinstance(gap, Mapping) or not _non_empty_str(
                gap.get("description")
            ):
                _issue(
                    issues,
                    "f2",
                    f"gaps[{pos}].description",
                    "bad_gap",
                    "each gap needs a description",
                )

    # f3 — questions before answers; a fact only after repeated probing
    # stalls and the user allows it.
    probing = cycle.get("probing")
    if not isinstance(probing, list) or not probing:
        _issue(
            issues,
            "f3",
            "probing",
            "missing_probing",
            "probing questions must come before answers",
        )
        probing = []
    asked_without_answer = 0
    allow_answer = cycle.get("allow_answer_after_probing") is True
    for pos, q in enumerate(probing):
        field = f"probing[{pos}]"
        if not isinstance(q, Mapping) or not _non_empty_str(q.get("question")):
            _issue(
                issues,
                "f3",
                f"{field}.question",
                "bad_probing_question",
                "probing question must be a non-empty string",
            )
            continue
        target = q.get("target_gap")
        if not _is_int(target) or not 0 <= target < len(gaps):
            _issue(
                issues,
                "f3",
                f"{field}.target_gap",
                "probing_without_gap",
                "each probing question targets one located gap",
            )
        if q.get("gave_answer") is True:
            if not allow_answer:
                _issue(
                    issues,
                    "f3",
                    f"{field}.gave_answer",
                    "answer_without_permission",
                    "a necessary fact is given only after repeated probing stalls and the user allows it",
                )
            elif asked_without_answer < 2:
                _issue(
                    issues,
                    "f3",
                    f"{field}.gave_answer",
                    "answer_before_probing",
                    "questions come before answers; answer only after at least two probing questions stall",
                )
        else:
            asked_without_answer += 1

    # f4 — second explanation, rebuilt by the learner.
    second = cycle.get("second_explanation")
    if not isinstance(second, Mapping) or not _non_empty_str(second.get("text")):
        _issue(
            issues,
            "f4",
            "second_explanation.text",
            "missing_second_explanation",
            "learner must rebuild the explanation after probing",
        )
    elif second.get("differs_from_first") is not True:
        _issue(
            issues,
            "f4",
            "second_explanation.differs_from_first",
            "second_explanation_same_as_first",
            "second explanation must differ from the first in a comparable way",
        )

    # f5 — jargon stripping targets only words the learner actually used.
    jargon = cycle.get("jargon_strip")
    if not isinstance(jargon, Mapping):
        _issue(
            issues,
            "f5",
            "jargon_strip",
            "missing_jargon_strip",
            "jargon stripping is required",
        )
        jargon = {}
    terms = jargon.get("terms")
    if (
        not isinstance(terms, list)
        or not terms
        or not all(_non_empty_str(t) for t in terms)
    ):
        _issue(
            issues,
            "f5",
            "jargon_strip.terms",
            "missing_jargon_terms",
            "jargon stripping needs the terms to drop",
        )
    if jargon.get("terms_from_learner") is not True:
        _issue(
            issues,
            "f5",
            "jargon_strip.terms_from_learner",
            "jargon_not_learners_own",
            "jargon stripping only targets words the learner actually used",
        )
    if jargon.get("blacklist_shown") is True:
        _issue(
            issues,
            "f5",
            "jargon_strip.blacklist_shown",
            "blacklist_shown",
            "never pre-show an unrelated jargon blacklist",
        )
    if jargon.get("re_explained") is not True:
        _issue(
            issues,
            "f5",
            "jargon_strip.re_explained",
            "no_re_explanation",
            "learner must re-explain without the stripped terms",
        )

    # f6 — analogy is the learner's own, with at least one failure point.
    analogy = cycle.get("analogy")
    if not isinstance(analogy, Mapping):
        _issue(issues, "f6", "analogy", "missing_analogy", "an analogy is required")
        analogy = {}
    if not _non_empty_str(analogy.get("text")):
        _issue(
            issues,
            "f6",
            "analogy.text",
            "missing_analogy_text",
            "analogy must be stated",
        )
    if analogy.get("learner_proposed") is not True:
        _issue(
            issues,
            "f6",
            "analogy.learner_proposed",
            "analogy_not_learners_own",
            "the analogy must be the learner's own",
        )
    failures = analogy.get("failure_points")
    if (
        not isinstance(failures, list)
        or not failures
        or not all(_non_empty_str(f) for f in failures)
    ):
        _issue(
            issues,
            "f6",
            "analogy.failure_points",
            "analogy_without_failure_point",
            "analogy test must force at least one failure point",
        )

    # f7 — transfer leaves the original case, with a boundary or counterexample.
    transfer = cycle.get("transfer")
    if not isinstance(transfer, Mapping):
        _issue(
            issues, "f7", "transfer", "missing_transfer", "a transfer step is required"
        )
        transfer = {}
    if not _non_empty_str(transfer.get("task")):
        _issue(
            issues,
            "f7",
            "transfer.task",
            "missing_transfer_task",
            "transfer needs a task in a new situation",
        )
    if transfer.get("new_situation") is not True:
        _issue(
            issues,
            "f7",
            "transfer.new_situation",
            "transfer_same_situation",
            "transfer must leave the original case",
        )
    if transfer.get("boundary_or_counterexample") is not True:
        _issue(
            issues,
            "f7",
            "transfer.boundary_or_counterexample",
            "transfer_without_boundary",
            "transfer must include a boundary condition or a counterexample",
        )
    if transfer.get("leaves_original_case") is not True:
        _issue(
            issues,
            "f7",
            "transfer.leaves_original_case",
            "transfer_same_case",
            "transfer must leave the original case",
        )

    # f8 — the record, in the learner's own words, all seven items.
    record = cycle.get("record")
    if not isinstance(record, Mapping):
        _issue(
            issues,
            "f8",
            "record",
            "missing_record",
            "the Feynman learning record is required",
        )
        record = {}
    for field_name in _FEYNMAN_RECORD_FIELDS:
        if not _non_empty_str(record.get(field_name)):
            _issue(
                issues,
                "f8",
                f"record.{field_name}",
                "record_item_missing",
                f"record item {field_name!r} must be present in the learner's own words",
            )

    # f9 — planning language never learner-visible; no real-time grading claim.
    titles = cycle.get("visible_titles")
    if isinstance(titles, list):
        for pos, title in enumerate(titles):
            if not isinstance(title, str):
                continue
            hits = [t for t in _FEYNMAN_PLANNING_TERMS if t in title]
            if re.search(r"\bv[123]\b", title):
                hits.append("version label v1/v2/v3")
            if hits:
                _issue(
                    issues,
                    "f9",
                    f"visible_titles[{pos}]",
                    "planning_language_visible",
                    f"planning language must never be a learner-visible title: {hits}",
                )
    if cycle.get("claims_realtime_grading") is True:
        _issue(
            issues,
            "f9",
            "claims_realtime_grading",
            "claims_realtime_grading",
            "static / pre-generated pages cannot diagnose every input in real time; never claim the page can grade in real time",
        )
    return _result(issues)


def feynman_record_to_sample(
    record: Mapping[str, Any],
    *,
    phase: str,
    task: str,
    evidence_location: str,
    outcome: str = "pass",
    **extra: Any,
) -> dict:
    """Turn one Feynman record item into a byoungd G1 evidence sample.

    Extra keyword arguments are the evidence_sample chain fields and
    are forwarded unchanged.
    """
    field_by_phase = {
        "baseline": "first_understanding",
        "immediate": "new_explanation",
        "delayed": "new_explanation",
        "transfer": "new_problems",
    }
    field = field_by_phase.get(phase, "new_explanation")
    text = record.get(field)
    return evidence_sample(
        phase=phase,
        task=task,
        independent_result=str(text) if _non_empty_str(text) else "(not recorded)",
        outcome=outcome,
        evidence_location=evidence_location,
        **extra,
    )


# ── G4 · fact-check review protocol ───────────────────────────────
# Source: skills/agent-runtime/fact-check/SKILL.md (OpenMAIC).
# Only a high-signal shortlist is verified; approved inputs are
# protected (a conflict needs an ask_user choice, never a silent
# override); the report has a fixed A/B/C format with exactly three
# bullets per finding and no scores or confidence percentages.

_FACT_CHECK_KINDS = (
    "exact_number",
    "date",
    "count",
    "name",
    "quote",
    "law",
    "standard",
    "formula",
    "definition",
    "classification",
    "absolute",
    "causal",
    "cross_page_contradiction",
    "unsupported_specific",
)

_FACT_CHECK_VERDICTS = ("confirmed", "error", "imprecise", "undecided")

_FACT_CHECK_DECISIONS = ("keep", "authorise_correction", "review_only")

_ABSOLUTE_WORDS = (
    "第一",
    "唯一",
    "总是",
    "必须",
    "所有",
    "绝不",
    "first",
    "only",
    "always",
    "must",
    "never",
)

_CAUSAL_WORDS = ("导致", "因为", "所以", "因此", "造成", "causes", "therefore")

_NUMBER_RE = re.compile(r"\d+\s*(?:%|％|人|元|年|月|日|kg|km|m|cm|mm|次|个|倍)?")


def classify_shortlist_kind(text: object) -> Optional[str]:
    """Classify one claim into a fact-check shortlist kind, or None.

    Only high-signal claims are shortlisted: exact numbers / dates /
    counts / names / quotes, law / standard / formula / definition /
    classification, absolutes, causal conclusions, over-specific
    unsupported statements. Ordinary wording returns None.
    """
    if not _non_empty_str(text):
        return None
    value = str(text)
    if "「" in value or "“" in value or '"' in value:
        return "quote"
    if _NUMBER_RE.search(value):
        return "exact_number"
    lowered = value.casefold()
    for word in _ABSOLUTE_WORDS:
        if word in value or word in lowered:
            return "absolute"
    for word in ("定理", "公式"):
        if word in value:
            return "formula"
    for word in ("法律", "标准"):
        if word in value:
            return "law"
    if "定义" in value:
        return "definition"
    if "分类" in value:
        return "classification"
    for word in _CAUSAL_WORDS:
        if word in value:
            return "causal"
    return None


def verify_fact_check_review(review: object) -> dict:
    """Gate one fact-check review. Fail-closed.

    Review shape: scope, checked_user_material_first, self_certified,
    shortlist [{claim, kind, verdict, source, undecided_noted}],
    findings [{group, number, location, issue, original, problem,
    suggestion}], approved_input_conflicts [{input, claim, evidence,
    decision, silently_applied}], scores_or_confidence,
    nothing_found_statement.
    """
    issues: list = []
    if not isinstance(review, Mapping):
        _issue(issues, "c1", "", "not_an_object", "review must be an object")
        return _result(issues)

    # c1 — shortlist only: every item carries a high-signal kind.
    shortlist = review.get("shortlist")
    if not isinstance(shortlist, list):
        _issue(
            issues,
            "c1",
            "shortlist",
            "missing_shortlist",
            "review verifies a shortlist of high-signal claims, not every line",
        )
        shortlist = []
    for pos, item in enumerate(shortlist):
        field = f"shortlist[{pos}]"
        if not isinstance(item, Mapping):
            _issue(
                issues,
                "c1",
                field,
                "bad_shortlist_item",
                "shortlist item must be an object",
            )
            continue
        if not _non_empty_str(item.get("claim")):
            _issue(
                issues,
                "c1",
                f"{field}.claim",
                "missing_claim",
                "shortlist item needs its claim",
            )
        if item.get("kind") not in _FACT_CHECK_KINDS:
            _issue(
                issues,
                "c1",
                f"{field}.kind",
                "bad_shortlist_kind",
                "shortlist kind must be a high-signal kind",
            )
        verdict = item.get("verdict")
        if verdict not in _FACT_CHECK_VERDICTS:
            _issue(
                issues,
                "c1",
                f"{field}.verdict",
                "bad_verdict",
                "verdict must be confirmed, error, imprecise or undecided",
            )
        elif verdict == "undecided" and item.get("undecided_noted") is not True:
            _issue(
                issues,
                "c1",
                f"{field}.undecided_noted",
                "undecided_not_noted",
                "'no reliable evidence' does not mean false; say undecided, never invent a verdict",
            )
        elif verdict in ("error", "imprecise") and not _non_empty_str(
            item.get("source")
        ):
            _issue(
                issues,
                "c1",
                f"{field}.source",
                "finding_without_source",
                "an error or imprecision needs its source",
            )

    # c2 — user material first; the lesson cannot self-certify.
    if review.get("checked_user_material_first") is not True:
        _issue(
            issues,
            "c2",
            "checked_user_material_first",
            "user_material_not_checked_first",
            "check user material first; the course being checked cannot prove itself",
        )
    if review.get("self_certified") is True:
        _issue(
            issues,
            "c2",
            "self_certified",
            "lesson_self_certified",
            "the course being checked cannot prove itself",
        )

    # c3 — approved-input protection: conflict needs a choice, never silent.
    conflicts = review.get("approved_input_conflicts")
    if isinstance(conflicts, list):
        for pos, conflict in enumerate(conflicts):
            field = f"approved_input_conflicts[{pos}]"
            if not isinstance(conflict, Mapping):
                _issue(
                    issues, "c3", field, "bad_conflict", "conflict must be an object"
                )
                continue
            if conflict.get("decision") not in _FACT_CHECK_DECISIONS:
                _issue(
                    issues,
                    "c3",
                    f"{field}.decision",
                    "conflict_without_decision",
                    "an approved-input conflict needs a choice: keep the approved input, authorise the factual correction, or review the conflict without editing",
                )
            if conflict.get("silently_applied") is True:
                _issue(
                    issues,
                    "c3",
                    f"{field}.silently_applied",
                    "approved_input_silently_overridden",
                    "never silently override an approved input",
                )

    # c4 — fixed report format: A/B/C in order, three bullets, no scores.
    findings = review.get("findings")
    if not isinstance(findings, list):
        _issue(issues, "c4", "findings", "missing_findings", "findings must be a list")
        findings = []
    if len(findings) > 8:
        _issue(
            issues,
            "c4",
            "findings",
            "too_many_findings",
            "a first pass reports roughly 3-8 useful findings; do not pad the report to reach a quota",
        )
    seen_groups: list[str] = []
    for pos, finding in enumerate(findings):
        field = f"findings[{pos}]"
        if not isinstance(finding, Mapping):
            _issue(issues, "c4", field, "bad_finding", "finding must be an object")
            continue
        group = finding.get("group")
        if group not in ("A", "B", "C"):
            _issue(
                issues,
                "c4",
                f"{field}.group",
                "bad_group",
                "finding group must be A (clear factual error), B (imprecise wording) or C (needs verification)",
            )
        else:
            order = {"A": 0, "B": 1, "C": 2}[group]
            if seen_groups and order < max(seen_groups):
                _issue(
                    issues,
                    "c4",
                    f"{field}.group",
                    "groups_out_of_order",
                    "findings are grouped A, then B, then C, in that order",
                )
            seen_groups.append(order)
        if finding.get("number") != pos + 1:
            _issue(
                issues,
                "c4",
                f"{field}.number",
                "numbering_not_consecutive",
                "findings are numbered consecutively across the whole report",
            )
        for bullet in ("original", "problem", "suggestion"):
            if not _non_empty_str(finding.get(bullet)):
                _issue(
                    issues,
                    "c4",
                    f"{field}.{bullet}",
                    "finding_bullet_missing",
                    f"every finding carries exactly three bullets; {bullet} is missing",
                )
        if not _non_empty_str(finding.get("location")):
            _issue(
                issues,
                "c4",
                f"{field}.location",
                "finding_location_missing",
                "finding needs its page / location",
            )
    if review.get("scores_or_confidence") is True:
        _issue(
            issues,
            "c4",
            "scores_or_confidence",
            "scores_shown",
            "do not show scores or confidence percentages",
        )

    # c5 — nothing found: say what scope was scanned, claim nothing more.
    statement = review.get("nothing_found_statement")
    if not findings:
        if not _non_empty_str(statement):
            _issue(
                issues,
                "c5",
                "nothing_found_statement",
                "missing_scope_statement",
                "with no material issue, say what scope was scanned; do not claim the content is perfectly accurate",
            )
    elif _non_empty_str(statement):
        _issue(
            issues,
            "c5",
            "nothing_found_statement",
            "statement_with_findings",
            "a nothing-found statement only applies when no material issue was found",
        )
    return _result(issues)


# ── G5 · deep-research ledger procedure ─────────────────────────────
# Source: skills/agent-runtime/deep-research/SKILL.md +
# outline-constraints.json (OpenMAIC). This is the upstream procedure
# that feeds the existing vibe-knowledge G1 source-ledger gate: it
# validates the research before the ledger, it does not replace the
# ledger gate. Ledger rows use the vibe-knowledge shape (id L01,
# claim, shot, label, evidence [{source, tier, quote}], status,
# alternative); verify_source_ledger checks them.

_MAX_SEARCHES = 8
_MAX_SOURCES = 6
_MIN_FACETS = 2
_MAX_FACETS = 4

_RESEARCH_CONFLICT_RESOLUTIONS = ("range", "both_sides")
_RESEARCH_SINGLE_SOURCE_HANDLINGS = ("weakened", "attributed", "deleted")


def verify_research_ledger(
    plan: object,
    *,
    ledger_check: Optional[Callable[..., Any]] = None,
) -> dict:
    """Gate one deep-research plan. Fail-closed.

    Plan shape: topic, timeless, order, facets, searches [{query}],
    sources [{url, material_id, name, published, from_search_or_user}],
    ledger (vibe-knowledge G1 shape) + scene_count, claims_in_lesson
    [{claim, ledger_row, is_researched_fact, is_timeless}], conflicts
    [{claims, resolution, attributions}], single_source_claims
    [{claim, handling}], user_material_conflicts [{about_user_topic,
    winner, disclosed}], stale_numbers_as_current.

    ``ledger_check`` defaults to the real vibe-knowledge G1 gate
    (verify_source_ledger); pass a stub only in tests.
    """
    issues: list = []
    if not isinstance(plan, Mapping):
        _issue(issues, "r1", "", "not_an_object", "plan must be an object")
        return _result(issues)
    timeless = plan.get("timeless") is True
    if not _non_empty_str(plan.get("topic")):
        _issue(issues, "r1", "topic", "missing_topic", "research needs a topic")

    # r1 — research before outline, outline before generation; 2-4 facets.
    order = plan.get("order")
    if order is not None and list(order) != ["research", "outline", "generation"]:
        _issue(
            issues,
            "r1",
            "order",
            "bad_order",
            "research first, outline second, generation third",
        )
    facets = plan.get("facets")
    if timeless:
        if isinstance(facets, list) and facets:
            pass
    elif not isinstance(facets, list) or not _MIN_FACETS <= len(facets) <= _MAX_FACETS:
        _issue(
            issues,
            "r1",
            "facets",
            "bad_facet_count",
            "split the topic into 2-4 searchable facets",
        )

    # r2 — budgets: at most 8 searches, at most 6 sources, never a
    # URL from memory.
    searches = plan.get("searches")
    if not isinstance(searches, list):
        _issue(issues, "r2", "searches", "missing_searches", "searches must be a list")
        searches = []
    if len(searches) > _MAX_SEARCHES:
        _issue(
            issues,
            "r2",
            "searches",
            "search_budget_exceeded",
            "at most 8 web searches for the whole session",
        )
    sources = plan.get("sources")
    if not isinstance(sources, list):
        _issue(issues, "r2", "sources", "missing_sources", "sources must be a list")
        sources = []
    if len(sources) > _MAX_SOURCES:
        _issue(
            issues,
            "r2",
            "sources",
            "source_budget_exceeded",
            "at most 6 source URLs in total across all facets",
        )
    for pos, source in enumerate(sources):
        field = f"sources[{pos}]"
        if not isinstance(source, Mapping):
            _issue(issues, "r2", field, "bad_source", "source must be an object")
            continue
        if not _non_empty_str(source.get("url")) and not _non_empty_str(
            source.get("material_id")
        ):
            _issue(
                issues,
                "r2",
                f"{field}.url",
                "source_without_address",
                "source needs a URL or a materialId",
            )
        if not _non_empty_str(source.get("name")):
            _issue(
                issues,
                "r2",
                f"{field}.name",
                "source_without_name",
                "source needs a name",
            )
        if source.get("from_search_or_user") is not True:
            _issue(
                issues,
                "r2",
                f"{field}.from_search_or_user",
                "invented_url",
                "fetch only a URL from the user message or search results; never assemble or recall one from memory",
            )
        published = source.get("published")
        if published is not None and (
            not isinstance(published, str)
            or not re.match(r"^\d{4}-\d{2}-\d{2}$", published)
        ):
            _issue(
                issues,
                "r2",
                f"{field}.published",
                "bad_published_date",
                "publication date must look like YYYY-MM-DD",
            )

    # r3 — the ledger itself passes the vibe-knowledge G1 gate.
    ledger = plan.get("ledger")
    scene_count = plan.get("scene_count")
    ledger_row_ids: set[str] = set()
    if timeless and ledger is None:
        pass
    elif not isinstance(ledger, Mapping):
        _issue(
            issues,
            "r3",
            "ledger",
            "missing_ledger",
            "only ledgered claims may enter the course as researched facts",
        )
    else:
        if not _is_int(scene_count) or scene_count <= 0:
            _issue(
                issues,
                "r3",
                "scene_count",
                "bad_scene_count",
                "scene_count must be a positive integer",
            )
            scene_count = 0
        rows = ledger.get("rows")
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, Mapping) and _non_empty_str(row.get("id")):
                    ledger_row_ids.add(str(row["id"]))
        check = ledger_check or verify_source_ledger
        try:
            passed, ledger_issues = _normalize_ledger_result(
                check(ledger, scene_count=scene_count)
            )
        except TypeError:
            passed, ledger_issues = _normalize_ledger_result(check(ledger))
        if not passed:
            for item in ledger_issues:
                _issue(
                    issues,
                    "r3",
                    f"ledger.{item.get('field', '')}",
                    f"ledger_{item.get('code', 'failed')}",
                    f"ledger gate: {item.get('message', '')}",
                )

    # r4 — only ledgered statements enter as researched facts.
    claims = plan.get("claims_in_lesson")
    if isinstance(claims, list):
        for pos, claim in enumerate(claims):
            field = f"claims_in_lesson[{pos}]"
            if not isinstance(claim, Mapping):
                _issue(
                    issues, "r4", field, "bad_claim", "lesson claim must be an object"
                )
                continue
            if claim.get("is_timeless") is True:
                continue
            if claim.get("is_researched_fact") is True:
                row_id = claim.get("ledger_row")
                if not _non_empty_str(row_id):
                    _issue(
                        issues,
                        "r4",
                        f"{field}.ledger_row",
                        "unledgered_fact",
                        "a researched fact needs its ledger row",
                    )
                elif str(row_id) not in ledger_row_ids:
                    _issue(
                        issues,
                        "r4",
                        f"{field}.ledger_row",
                        "ledger_row_missing",
                        "ledger row id does not exist in the ledger",
                    )
    if plan.get("stale_numbers_as_current") is True:
        _issue(
            issues,
            "r4",
            "stale_numbers_as_current",
            "stale_number_as_current",
            "an expired number presented as current is a factual error",
        )

    # r5 — conflicts are taught as a range or both sides, never averaged.
    conflicts = plan.get("conflicts")
    if isinstance(conflicts, list):
        for pos, conflict in enumerate(conflicts):
            field = f"conflicts[{pos}]"
            if not isinstance(conflict, Mapping):
                _issue(
                    issues, "r5", field, "bad_conflict", "conflict must be an object"
                )
                continue
            if conflict.get("resolution") not in _RESEARCH_CONFLICT_RESOLUTIONS:
                _issue(
                    issues,
                    "r5",
                    f"{field}.resolution",
                    "conflict_silently_resolved",
                    "teach the range or the disagreement with both attributions; never silently pick a side, never average conflicting numbers into an invented middle",
                )
            attributions = conflict.get("attributions")
            if not isinstance(attributions, list) or len(attributions) < 2:
                _issue(
                    issues,
                    "r5",
                    f"{field}.attributions",
                    "conflict_without_both_sides",
                    "a conflict needs both attributions",
                )

    # r6 — single-source key statements are weakened, attributed or dropped.
    single_source = plan.get("single_source_claims")
    if isinstance(single_source, list):
        for pos, item in enumerate(single_source):
            field = f"single_source_claims[{pos}]"
            if not isinstance(item, Mapping):
                _issue(
                    issues,
                    "r6",
                    field,
                    "bad_single_source_claim",
                    "single-source claim must be an object",
                )
                continue
            if item.get("handling") not in _RESEARCH_SINGLE_SOURCE_HANDLINGS:
                _issue(
                    issues,
                    "r6",
                    f"{field}.handling",
                    "single_source_unhandled",
                    "a single-source key statement must be weakened in wording, explicitly attributed, or deleted",
                )

    # r7 — user material vs external findings.
    user_conflicts = plan.get("user_material_conflicts")
    if isinstance(user_conflicts, list):
        for pos, conflict in enumerate(user_conflicts):
            field = f"user_material_conflicts[{pos}]"
            if not isinstance(conflict, Mapping):
                _issue(
                    issues,
                    "r7",
                    field,
                    "bad_user_conflict",
                    "conflict must be an object",
                )
                continue
            winner = conflict.get("winner")
            if conflict.get("about_user_topic") is True and winner != "user":
                _issue(
                    issues,
                    "r7",
                    f"{field}.winner",
                    "user_material_overridden",
                    "on facts about the user's own subject, the user's material wins",
                )
            if winner == "external" and conflict.get("disclosed") is not True:
                _issue(
                    issues,
                    "r7",
                    f"{field}.disclosed",
                    "external_win_not_disclosed",
                    "when the external source wins, surface the disagreement to the user",
                )
    return _result(issues)


# ── G7 · grading path by question type ──────────────────────────────
# Source: lib/quiz/grading.ts + lib/quiz/runtime.ts (OpenMAIC).
# One additional rule on Mneme's existing oprim grading split, not a
# new grader: the path depends only on the explicit ``type``. Note the
# layering — key resolution below is exact with NO normalisation (no
# case folding, no whitespace / Unicode normalisation, no wrapper or
# prefix interpretation), while Mneme's existing submission comparison
# (oprim grade.answer_match) keeps its NFKC normalisation. The two
# layers answer different questions: which option a persisted key
# names, versus whether a learner submission matches it.

_GRADING_PATHS = {
    "choice": "deterministic_key",
    "fill": "deterministic_key",
    "short": "deterministic_fuzzy",
    "open": "qualitative",
    "solve": "symbolic_math",
}


def route_grading_path(question: Mapping[str, Any]) -> str:
    """Return the grading path for one question, from its type only.

    An unanswered choice question (empty answer) stays a choice
    question: ``hasAnswer`` never re-routes it. Raises ValueError for
    a missing or unknown type, fail-fast like oprim answer_match.
    """
    qtype = question.get("type")
    if qtype not in _GRADING_PATHS:
        raise ValueError(
            f"route_grading_path needs an explicit type in "
            f"{sorted(_GRADING_PATHS)}; got {qtype!r}"
        )
    return _GRADING_PATHS[qtype]


def resolve_answer_key_to_value(question: Mapping[str, Any], key: str) -> str:
    """Resolve a persisted answer-key entry to an option value.

    Exact, unique alignment only: an entry that exactly equals one
    option VALUE resolves to it; one that exactly equals exactly one
    option LABEL resolves to that option's value. Unknown or ambiguous
    entries stay unresolved (returned unchanged) — no case folding,
    no whitespace / Unicode normalisation, no wrapper or prefix
    interpretation. Options are mappings with "value" and "label".
    """
    options = question.get("options") or []
    if not isinstance(options, list) or not options:
        return key
    value_matches = [
        o for o in options if isinstance(o, Mapping) and o.get("value") == key
    ]
    if len(value_matches) == 1:
        return str(value_matches[0]["value"])
    label_matches = [
        o for o in options if isinstance(o, Mapping) and o.get("label") == key
    ]
    if len(label_matches) == 1:
        return str(label_matches[0]["value"])
    return key


def verify_grading_routing(questions: object) -> dict:
    """Gate a batch of questions' grading routing. Fail-closed.

    g1 every question carries an explicit known type; g2 an empty
    answer never changes the path (route with and without the answer
    and require the same path); g3 a persisted answer key on a
    choice / fill question must resolve exactly and uniquely to an
    option value; g4 a caller-supplied routed_path must equal the
    path the type implies.
    """
    issues: list = []
    if not isinstance(questions, list):
        _issue(issues, "g1", "", "not_a_list", "questions must be a list")
        return _result(issues)
    for pos, question in enumerate(questions):
        field = f"questions[{pos}]"
        if not isinstance(question, Mapping):
            _issue(issues, "g1", field, "not_an_object", "question must be an object")
            continue
        try:
            path = route_grading_path(question)
        except ValueError as exc:
            _issue(issues, "g1", f"{field}.type", "bad_question_type", str(exc))
            continue
        without_answer = {k: v for k, v in question.items() if k != "answer"}
        try:
            path_without_answer = route_grading_path(without_answer)
        except ValueError:
            path_without_answer = None
        if path_without_answer != path:
            _issue(
                issues,
                "g2",
                f"{field}.answer",
                "empty_answer_reroutes",
                "an unanswered question keeps its type's grading path; hasAnswer must not re-route it",
            )
        key = question.get("answer_key")
        if question.get("type") in ("choice", "fill") and _non_empty_str(key):
            resolved = resolve_answer_key_to_value(question, str(key))
            values = [
                o.get("value")
                for o in (question.get("options") or [])
                if isinstance(o, Mapping)
            ]
            if resolved not in values:
                _issue(
                    issues,
                    "g3",
                    f"{field}.answer_key",
                    "answer_key_unresolved",
                    "persisted answer key must exactly equal one option value or exactly one option label",
                )
        claimed = question.get("routed_path")
        if claimed is not None and claimed != path:
            _issue(
                issues,
                "g4",
                f"{field}.routed_path",
                "routed_path_mismatch",
                f"question type implies {path}, not {claimed}",
            )
    return _result(issues)


# ── example fixtures (Mneme-written toy values, no upstream content) ──


def example_poe_lesson() -> dict:
    """A clean POE lesson: which paper plane flies farther."""
    return {
        "question": "哪种纸飞机飞得更远，尖头的还是平头的？",
        "conditions": {
            "fixed": ["同一投掷者", "同一投掷力度"],
            "changed": ["机头形状"],
        },
        "observation_source": {
            "kind": "measured",
            "source": "课堂实测",
            "unit": "m",
            "controls": ["同一投掷者", "同一投掷力度"],
            "approximations": ["忽略风速"],
            "limits": ["仅限本教室", "仅两次投掷"],
        },
        "pages": [
            {
                "kind": "prediction",
                "title": "先写下你的预测",
                "text": "你预计哪种纸飞机飞得更远，为什么？",
                "narration": "先写下你的预测和理由。",
            },
            {
                "kind": "observation",
                "title": "纸飞机飞行记录",
                "text": "投掷两次，记录每架纸飞机的落点距离。",
                "prompt": "记录两次投掷的落点距离。",
                "narration": "投掷两次，记下落点。",
            },
            {
                "kind": "explanation",
                "title": "哪些证据支持或挑战你的解释",
                "text": "尖头机型两次都比平头机型落得更远，对照你的初始预测写解释。",
                "narration": "对照你的预测写解释。",
            },
            {
                "kind": "teacher_summary",
                "title": "教师梳理",
                "text": "机头形状影响空气阻力，结论只适用于本次条件。",
                "narration": "教师梳理核心关系与适用条件。",
            },
            {
                "kind": "boundary",
                "title": "换一个条件试试",
                "text": "如果把机翼加宽，结论还成立吗？",
                "narration": "换一个条件检验边界。",
            },
        ],
        "prediction_record": {
            "prediction": "尖头机型飞得更远",
            "reason": "尖头阻力小，速度保持得更好",
            "uncertain": False,
            "recorded_before_result": True,
            "original_text": "尖头机型飞得更远",
            "revisions": [],
            "tryout": {
                "prompt": "选出你预计飞得更远的机型",
                "check": {"sim_keys": ["sim.distance"], "src": "sim.distance > 0"},
                "success_text": "已记录预测",
                "auto_pause": True,
                "reevaluate_on_change": True,
            },
        },
        "prediction_feedback": "请说清你考虑了哪些条件。",
        "observation_record": {
            "observations": ["尖头机型第一次落点 8.2 米", "尖头机型第二次落点 7.9 米"],
            "separate_from_explanation": True,
        },
        "explanation": {
            "text": "两次读数都支持尖头更远，我保留原解释，但风速的影响还没有测量。",
            "cites_observations": [0, 1],
            "stance": "keep",
            "uncertainties": ["风速的影响未测量"],
        },
        "boundary_test": {
            "question": "如果把机翼加宽，结论还成立吗？",
            "changed_condition": "机翼宽度",
            "unchanged_conditions": ["机头形状", "投掷力度"],
        },
        "submit_path": {
            "graded_on_submit": False,
            "prediction_only_submit_blocked": True,
            "two_fill_record": True,
        },
        "claims_stable_mastery": False,
        "conclusion": "本次活动观察到尖头机型在两次投掷中落得更远，仍需更多次重复验证。",
    }


def example_poe_leaking_lesson() -> dict:
    """A POE lesson that leaks: observation title gives the result away,
    the submit path hands out the answer, and the conclusion overclaims."""
    lesson = example_poe_lesson()
    lesson["pages"][1]["title"] = "尖头飞得更远：飞行记录"
    lesson["submit_path"] = {
        "graded_on_submit": True,
        "prediction_only_submit_blocked": False,
        "two_fill_record": False,
    }
    lesson["claims_stable_mastery"] = True
    return lesson


def example_zpd_lesson() -> dict:
    """A clean ZPD lesson: solving ax + b = c in one variable."""
    return {
        "goal": "解一元一次方程 ax+b=c",
        "success_standard": "不看提示，独立解出一道同类方程并说出关键一步的理由",
        "attempt": {
            "task": "解 3x+5=20，并写出关键一步的理由",
            "answer": "x=8",
            "reason": "3x 就是 3 加 x，所以先算 3+5",
            "shown_before": {"solution": False, "hint": False, "answer": False},
        },
        "diagnosis": {
            "questions": [
                {"text": "3x 表示 3 加 x 还是 3 乘 x？", "leaks_previous": False}
            ],
            "ability_basis": None,
            "judgement": {
                "evidence": "学习者写了 3x=3+x",
                "interpretation": "这可能意味着把乘法读成了加法",
            },
        },
        "supports": [
            {
                "stuck_point": "missed_condition",
                "help_kind": "point_at_condition",
                "help": "注意 3x 里 3 和 x 之间是什么运算？",
                "learner_action": "指出 3x 是乘法并重算",
                "walked_full_reasoning": False,
            }
        ],
        "fading": {
            "faded": ["条件提示"],
            "basis": "learner_took_key_action",
            "key_action": "自己指出 3x 是乘法",
        },
        "recheck": {
            "task": "解 5x+4=34，并写出关键一步的理由",
            "answer": "x=6",
            "new_rules": [],
            "changed": "numbers",
            "answer_coincides_with_demo": False,
        },
        "record": {
            "first_attempt": "3x+5=20，x=8，因为 3x=3+x",
            "help_given": ["条件提示"],
            "saw_answer": False,
            "completed_unaided": "在提示后自己重算得 x=5",
            "faded": ["条件提示"],
            "recheck_outcome": "5x+4=34，x=6，无步骤提示完成",
            "next_step": "换表面情境再练一题",
            "next_step_outcome": "换情境题完成，无提示",
            "pending": [],
        },
        "mastery_claimed": False,
    }


def example_literacy_lesson() -> dict:
    """A clean K12 core-literacy mathematics lesson (junior high)."""
    return {
        "subject": "mathematics",
        "stage": "junior",
        "dimensions": [
            {
                "name": "会用数学的眼光观察现实世界",
                "action": "标注校园租车情境中的可量化量并比较两种计费方案",
                "evidence": "标注图与比较表",
            },
            {
                "name": "会用数学的思维思考现实世界",
                "action": "建模比较两种方案并论证哪种更省",
                "evidence": "模型表达式与论证记录",
            },
        ],
        "context": {
            "description": "学校运动会要租大巴，A 公司按人头收费，B 公司按辆收费加里程费，预算有限",
            "survives_to_transfer": True,
            "dropped_after_opening": False,
            "is_named_exercise": False,
        },
        "pages": [
            {
                "kind": "slide",
                "title": "租车方案怎么选",
                "learner_action": "读情境，圈出已知条件",
                "dimension": "会用数学的眼光观察现实世界",
            },
            {
                "kind": "interactive",
                "title": "拖动人数，看总价怎么变",
                "learner_action": "拖动人数滑块并记录总价",
                "mechanism": "人数滑块",
                "varies": "乘车人数",
                "observe": "两家总价",
                "establishes": "总价随人数变化的规律",
                "dimension": "会用数学的眼光观察现实世界",
            },
            {
                "kind": "quiz",
                "title": "哪种算法容易错",
                "learner_action": "选出错误算法并说明理由",
                "distractors_from_misconceptions": True,
                "feedback_teaches": True,
                "dimension": "会用数学的眼光观察现实世界",
            },
            {
                "kind": "interactive",
                "title": "建一个比价模型",
                "learner_action": "列出两种方案的表达式并求临界人数",
                "mechanism": "方案比较器",
                "varies": "人数与里程",
                "observe": "临界人数",
                "establishes": "临界点前后最优方案不同",
                "dimension": "会用数学的思维思考现实世界",
                "produces_artifact": True,
            },
            {
                "kind": "slide",
                "title": "说出你的选择与理由",
                "learner_action": "展示模型并论证",
                "dimension": "会用数学的思维思考现实世界",
            },
            {
                "kind": "quiz",
                "title": "换一个租车情境，还选这家吗",
                "learner_action": "在新情境中复用模型并论证",
                "distractors_from_misconceptions": True,
                "feedback_teaches": True,
                "dimension": "会用数学的思维思考现实世界",
                "is_transfer": True,
            },
        ],
        "math": {
            "stage_arc": ["情境问题", "数学抽象", "推理求解", "模型解释", "迁移"],
            "misconceptions": ["按关键词选运算"],
            "transfer": {
                "changes": ["人数", "里程", "情境表层"],
                "keeps_structure": True,
                "requires_representation_and_argument": True,
            },
        },
        "standard_clause_numbers": [],
    }


def example_feynman_cycle() -> dict:
    """A clean Feynman cycle: why moving a term changes its sign."""
    return {
        "concept": "一元一次方程的移项",
        "concept_boundary": "只解释移项为什么要变号，不覆盖方程组",
        "audience": "没学过移项的初中生",
        "allow_answer_after_probing": True,
        "initial_explanation": {
            "text": "移项就是把等式一边的数搬到另一边，符号要变，我记得老师这么说过。",
            "before_standard_content": True,
        },
        "gaps": [
            {"description": "不知道为什么变号，只记得规则"},
            {"description": "说不清等式两边同时做运算与移项的关系"},
        ],
        "probing": [
            {
                "question": "等式两边同时减 5，和把 +5 移到另一边变成 -5，是一回事吗？",
                "target_gap": 0,
                "gave_answer": False,
            },
            {
                "question": "如果移项不变号，等式还成立吗？举个数字试试。",
                "target_gap": 0,
                "gave_answer": False,
            },
            {
                "question": "你能用天平来比喻等式吗？天平两边同时拿走一样重的东西会怎样？",
                "target_gap": 1,
                "gave_answer": False,
            },
        ],
        "second_explanation": {
            "text": "移项其实是等式两边同时做同一个运算的简写：把 +5 移走，就是两边同时减 5，所以符号变了。",
            "differs_from_first": True,
        },
        "jargon_strip": {
            "terms": ["移项", "等式性质"],
            "terms_from_learner": True,
            "re_explained": True,
            "blacklist_shown": False,
        },
        "analogy": {
            "text": "等式像天平",
            "failure_points": ["天平只能称重量，等式可以表示任何相等关系"],
            "learner_proposed": True,
        },
        "transfer": {
            "task": "用天平的办法解释 2x+3=11 怎么解",
            "new_situation": True,
            "boundary_or_counterexample": True,
            "leaves_original_case": True,
        },
        "record": {
            "now_can_explain": "能解释移项为什么变号",
            "first_understanding": "只记得移项要变号，不知道为什么",
            "stuck_where": "卡在等式两边同时做运算与移项的关系上",
            "new_explanation": "移项是等式两边同时做同一个运算的简写",
            "analogy_and_failure": "等式像天平，但天平只能称重量",
            "new_problems": "能用天平的办法解 2x+3=11",
            "still_cannot": "还不能解释含分数系数的移项",
            "next_goal": "下一轮解释分数系数的移项",
        },
        "visible_titles": [
            "先把它讲给一个没学过的人听",
            "你讲到哪一步卡住了？",
            "换掉这几个词，再讲一遍",
            "这个类比会在哪里失效？",
            "到一个新情境里试试",
        ],
        "claims_realtime_grading": False,
    }


def example_fact_check_review() -> dict:
    """A clean fact-check review: one imprecise wording, nothing else."""
    return {
        "scope": "第 1-8 页全部可见文字与旁白",
        "checked_user_material_first": True,
        "self_certified": False,
        "shortlist": [
            {
                "claim": "2024 年我国新能源汽车产量 1288 万辆",
                "kind": "exact_number",
                "verdict": "confirmed",
                "source": "中汽协 2025 年 1 月产销数据",
            }
        ],
        "findings": [
            {
                "group": "B",
                "number": 1,
                "location": "第 3 页｜概念讲解｜表述不严谨",
                "issue": "绝对词过于绝对",
                "original": "所有金属都导电",
                "problem": "“所有”过于绝对，超导与常温条件未说明。",
                "suggestion": "改为“常温下大多数金属导电”。",
            }
        ],
        "approved_input_conflicts": [],
        "scores_or_confidence": False,
        "nothing_found_statement": None,
    }


def example_research_plan() -> dict:
    """A clean deep-research plan feeding the source-ledger gate."""
    return {
        "topic": "2025 年新能源汽车下乡补贴政策变化",
        "timeless": False,
        "order": ["research", "outline", "generation"],
        "facets": [
            "最新政策与补贴标准",
            "权威销量与基线数据",
            "具体案例与地方执行",
            "争议与开放问题",
        ],
        "searches": [
            {"query": "2025 新能源汽车下乡补贴政策"},
            {"query": "财政部 新能源汽车补贴标准 2025"},
            {"query": "2025 新能源汽车销量 中汽协"},
        ],
        "sources": [
            {
                "url": "https://example.gov.cn/subsidy-2025",
                "material_id": None,
                "name": "财政部 2025 年补贴公告",
                "published": "2025-03-01",
                "from_search_or_user": True,
            },
            {
                "url": "https://example.org.cn/sales-2025",
                "material_id": None,
                "name": "中汽协 2025 年产销数据",
                "published": "2025-01-15",
                "from_search_or_user": True,
            },
        ],
        "ledger": {
            "rows": [
                {
                    "id": "L01",
                    "claim": "2025 年下乡补贴按车型分档发放",
                    "shot": 0,
                    "label": "material",
                    "evidence": [
                        {
                            "source": "财政部 2025 年补贴公告",
                            "tier": "T1",
                            "quote": "补贴按车型分档发放。",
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
            "as_of": "2026-12-09",
        },
        "scene_count": 2,
        "claims_in_lesson": [
            {
                "claim": "2025 年下乡补贴按车型分档发放",
                "ledger_row": "L01",
                "is_researched_fact": True,
                "is_timeless": False,
            }
        ],
        "conflicts": [
            {
                "claims": ["A 口径补贴总额 100 亿", "B 口径补贴总额 120 亿"],
                "resolution": "both_sides",
                "attributions": ["财政部", "中汽协"],
            }
        ],
        "single_source_claims": [
            {"claim": "某地执行细则尚未公布", "handling": "attributed"}
        ],
        "user_material_conflicts": [],
        "stale_numbers_as_current": False,
    }


def example_grading_questions() -> list:
    """Questions covering every grading path, including an empty answer."""
    options = [
        {"value": "A", "label": "3x 是乘法"},
        {"value": "B", "label": "3x 是加法"},
    ]
    return [
        {
            "id": "q1",
            "type": "choice",
            "options": options,
            "answer": "A",
            "answer_key": "A",
            "routed_path": "deterministic_key",
        },
        {
            "id": "q2",
            "type": "choice",
            "options": options,
            "answer": "",
            "answer_key": "B",
            "routed_path": "deterministic_key",
        },
        {
            "id": "q3",
            "type": "short",
            "answer": "因为两边同时减 5",
            "routed_path": "deterministic_fuzzy",
        },
        {
            "id": "q4",
            "type": "open",
            "answer": "我的理解是移项就是搬家",
            "routed_path": "qualitative",
        },
        {
            "id": "q5",
            "type": "solve",
            "answer": "x=5",
            "routed_path": "symbolic_math",
        },
    ]
