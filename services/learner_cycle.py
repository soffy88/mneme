"""Learner diagnostic, evidence-card, cycle and state-file schemas
(byoungd/up G5-G8, clean rewrite).

Method and field structures adapted from byoungd/up, "Life Level-Up Guide"
(``https://github.com/byoungd/up``), by byoungd and contributors, licensed
CC BY-NC 4.0 (content). Source pages: ``docs/templates/english-diagnostic.md``,
``docs/templates/vocabulary-audit.md``, ``docs/templates/grammar-evidence.md``,
``docs/templates/listening-audit.md``, ``docs/templates/reading-evidence.md``,
``docs/templates/speaking-evidence.md``, ``docs/templates/writing-evidence.md``,
``docs/templates/90-day-cycle.md``, ``docs/templates/rhythm-ledger.md``,
``docs/templates/learning-state.md``, ``docs/templates/toolkit-walkthrough.md``,
``docs/threads/part-1/0-cefr.md`` and ``docs/threads/part-5/90-day-plan.md``
(v1.1.0, 2026-11-23).

This is a clean rewrite for Mneme's learner: only field structures and
methods were borrowed, reworded for students and turned into fail-closed
pure-function gates. No book prose, no English content and no personal
narrative was copied. Mneme is non-commercial, which is compatible with
CC BY-NC 4.0; commercial use would need a separate licence from the author.

What each contract is, and what it is not:

- G5 CEFR diagnostic: per-skill baselines with a 0-2 five-dimension scale.
  Skills are NEVER averaged into one grade: a record carrying an overall
  level or an average score fails. The CEFR level words here are the
  author's Chinese summary for action, NOT an official translation of the
  Council of Europe global scale (see ``CEFR_NOTE``); the record must say
  so whenever a CEFR direction is given.
- G6 English evidence cards: the evidence layer on top of Word Atlas, not
  a replacement for it. Word Atlas holds vocabulary plus FSRS scheduling;
  these cards hold first-encounter conditions, error impact, listener
  evidence and delayed retests. An ``fsrs_card_id`` may link a card to a
  Word Atlas card; this module never imports the Word Atlas code.
- G7 90-day cycle + rhythm ledger: an ADULT self-study cycle, rewritten
  in student wording and aligned to FSRS / BKT scheduling terms. It is
  NOT a K12 syllabus cycle: a record presenting itself as one fails.
  FSRS decides when to review; this cycle decides what the 90 days are
  for and what evidence counts as done.
- G8 learning-state file: a portable, versioned, hand-over-able state
  file. ``services.learner_model`` holds live learner state inside
  Mneme; this schema is the file a learner can carry across sessions.
  The recovery-prompt rule is fail-closed: restate the state first, point
  out conflicts and gaps, NEVER invent a fact that is not in the file, and
  design practice only for the next smallest task.

Pure functions: no DB, no network, no LLM. Mastery thresholds stay
single-sourced in services.learner_model (GATE / MASTERED); this module
never redefines them.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Mapping, Optional

# ── shared vocabulary ─────────────────────────────────────────────────────

CEFR_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")

CEFR_GLOBAL_SCALE_URL = (
    "https://www.coe.int/en/web/common-european-framework-reference-languages/"
    "table-1-cefr-3.3-common-reference-levels-global-scale"
)

CEFR_NOTE = (
    "CEFR level words here are the author's Chinese summary for action, "
    "not an official translation of the Council of Europe global scale."
)

SKILLS = ("listening", "reading", "speaking", "writing")

SCORE_DIMENSIONS = (
    "task_completion",
    "comprehensibility",
    "accuracy_range",
    "organisation_fluency",
    "revision_transfer",
)
"""The five 0-2 dimensions scored per skill, per card row and per retest."""

SCORE_MIN = 0
SCORE_MAX = 2

IMPACT_TYPES = frozenset(
    {
        "meaning_change",
        "task_blocked",
        "high_frequency",
        "effortful",
        "low_impact",
    }
)
"""Impact of one error or obstacle on the task. ``low_impact`` may wait."""

TASK_OUTCOMES = ("yes", "partial", "no")

DIAGNOSTIC_DECISIONS = frozenset(
    {"continue", "downgrade", "change_variable", "pause_or_stop"}
)

# G5 baseline task specs: (low, high) bounds the template fixes.
LISTENING_MINUTES = (2, 4)
READING_WORDS = (600, 1000)
SPEAKING_MINUTES = (1.5, 2.5)
WRITING_WORDS = (180, 250)
WRITING_MINUTES = 20

COLLABORATION_DIMENSIONS = (
    "paraphrase_mediation",
    "async_interaction",
    "misunderstanding_repair",
)

PRIMARY_OBSTACLES = {
    "listening": frozenset(
        {"vocabulary", "sound", "syntax", "background", "attention", "equipment"}
    ),
    "reading": frozenset(
        {"vocabulary", "structure", "background", "evidence", "layout", "capacity"}
    ),
    "speaking": frozenset(
        {
            "chunks",
            "pronunciation",
            "organisation",
            "interaction",
            "register",
            "follow_up",
        }
    ),
    "writing": frozenset(
        {"task", "fact", "structure", "sentence", "register", "delivery"}
    ),
}

CEFR_BASES = frozenset({"coe_global_scale_summary", "teacher_judgement", "formal_exam"})

# ── G6 shared vocabulary ──────────────────────────────────────────────────

UNKNOWN_IMPACTS = frozenset({"blocking", "important", "minor", "none"})
UNKNOWN_DECISIONS = frozenset(
    {"skip", "infer", "quick_check", "actively_learn", "expert_verify"}
)
MAX_ACTIVE_ITEMS = 8

VOCAB_AUDIT_DIMENSIONS = (
    "form",
    "sound",
    "sense",
    "collocation",
    "grammar",
    "register",
    "concept_boundary",
    "recall_condition",
)
"""The eight dimensions audited per high-value word or chunk."""

VOCAB_SCORE_ROWS = (
    "recognise",
    "judge_sense_impact",
    "collocation_register",
    "unprompted_recall",
    "listener_receives_meaning",
    "transfer",
)

GRAMMAR_SCORE_ROWS = (
    "explain_difference",
    "recognise_new",
    "use_in_output",
    "self_repair",
    "no_longer_changes_key_meaning",
)

LISTENING_ERROR_LAYERS = frozenset(
    {
        "technical_environment",
        "unknown_language",
        "known_not_heard",
        "structure_reference",
        "background_inference",
        "attention_capacity",
    }
)

LISTENING_SCORE_ROWS = (
    "first_listen_keeps_main_line",
    "recover_details_relations",
    "locate_obstacle_layer",
    "understand_without_subtitles",
    "reconstruct_respond_or_act",
    "transfer_new_material_speaker_or_device",
)

READING_OBSTACLE_LAYERS = frozenset(
    {
        "vocabulary_grammar",
        "structure_reference",
        "background_schema",
        "argument_evidence",
        "layout_technical",
        "attention_capacity",
    }
)

READING_SCORE_ROWS = (
    "first_read_keeps_main_line",
    "distinguish_claim_evidence_inference",
    "locate_obstacle_and_act",
    "verify_technical_fact_or_source",
    "reconstruct_without_tools",
    "deliver_after_transfer",
)

SPEAKING_PROBLEM_TYPES = frozenset(
    {"sound", "ending", "stress", "pause", "chunk", "grammar", "organisation"}
)

SPEAKING_SCORE_ROWS = (
    "task_and_main_line_done",
    "listener_recovered_key_info",
    "no_sustained_guessing_or_relisten",
    "handle_unrehearsed_follow_up",
    "notice_and_repair_break",
    "transfer_new_listener_device_or_topic",
)

UNDERSTANDING_COSTS = frozenset(
    {"understood", "effortful_but_understood", "meaning_lost"}
)

WRITING_CLAIM_TYPES = frozenset(
    {"fact", "number", "quote", "experience", "inference", "advice", "others_info"}
)

WRITING_SCORE_ROWS = (
    "independent_first_draft",
    "task_reader_next_step_clear",
    "fact_source_inference_distinct",
    "structure_evidence_support_conclusion",
    "can_explain_translation_ai_feedback_changes",
    "async_reader_can_continue_or_roll_back",
    "deliver_after_transfer",
)

AUTHORSHIP_DECISIONS = frozenset(
    {"willing_to_sign", "needs_recheck", "narrow_scope", "do_not_deliver"}
)

ASYNC_CHECKLIST_ITEMS = (
    "one_line_conclusion",
    "done_with_evidence",
    "risks_blockers_unknowns",
    "who_decides_what_by_when",
    "next_step_owner_checkpoint",
    "no_response_handling",
    "failure_stop_rollback",
    "links_attachments_permissions",
)

VOCAB_DECISIONS = frozenset(
    {"keep_learning", "split_or_change_cue", "archive", "expert_verify"}
)
GRAMMAR_DECISIONS = frozenset(
    {"continue_same_structure", "add_variants", "move_to_another_problem", "pause"}
)
LISTENING_DECISIONS = frozenset(
    {
        "continue_main_material",
        "drop_to_extensive",
        "change_material",
        "move_to_another_problem",
    }
)
READING_DECISIONS = LISTENING_DECISIONS
SPEAKING_DECISIONS = frozenset(
    {"continue_same_problem", "add_variants", "move_to_another_problem", "pause"}
)
WRITING_DECISIONS = frozenset(
    {"continue_same_task", "parallel_text", "move_on", "pause"}
)

# ── G7 shared vocabulary ──────────────────────────────────────────────────

CYCLE_KINDS = ("adult_self_study", "student_self_study")
"""Allowed kinds. A K12 syllabus cycle is not this cycle; see CYCLE_SCOPE_NOTE."""

CYCLE_SCOPE_NOTE = (
    "This is an adult self-study cycle, rewritten in student wording and "
    "aligned to FSRS / BKT scheduling terms. It is not a K12 syllabus cycle."
)

CYCLE_LENGTH_DAYS = 89
"""Day 1 to day 90 inclusive is an 89-day span."""

CYCLE_PHASE_RANGES = {
    "calibration": (1, 14),
    "stacking": (15, 56),
    "delivery": (57, 90),
}

RESISTANCE_KINDS = frozenset(
    {"time", "difficulty", "energy", "environment", "responsibility"}
)

WEEKLY_SCORECARD_ITEMS = (
    "two_active_outputs",
    "one_specific_feedback",
    "one_error_turned_practice",
    "one_showable_result",
    "space_for_sleep_exercise_relationships",
)

REVIEW_SCHEDULES = ("fsrs", "bkt", "manual")

# ── G8 shared vocabulary ──────────────────────────────────────────────────

STATE_SECTIONS = frozenset(
    {
        "goal",
        "boundaries",
        "baseline",
        "done",
        "error_risk",
        "verified_methods",
        "hypotheses",
        "handover",
        "next_step",
    }
)

RECOVERY_PROMPT_RULE = (
    "Restate the state file first in at most six points (version, goal, "
    "current evidence, main errors, boundaries, next step), point out "
    "conflicts or gaps, NEVER invent a fact that is not in the file, and "
    "design practice only for the next smallest task. Ask for the "
    "learner's own attempt first; give a full answer only when the "
    "learner asks for one. End with five paste-back updates: done, "
    "evidence, errors or risks, handover, next step."
)


# ── helpers ───────────────────────────────────────────────────────────────


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _parse_date(value: object) -> Optional[date]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _issue(issues: list, gate: str, field: str, code: str, message: str) -> None:
    issues.append({"gate": gate, "field": field, "code": code, "message": message})


def _check_scores(
    scores: object,
    issues: list,
    gate: str,
    field: str,
    rows: tuple,
    timepoints: tuple,
) -> None:
    """Scores are {timepoint: {row: {"score": 0-2, "evidence": str}}}.

    The first timepoint is required and complete; later timepoints are
    optional but complete when present.
    """
    if not isinstance(scores, Mapping):
        _issue(issues, gate, field, "missing_scores", "scores must be an object")
        return
    for index, point in enumerate(timepoints):
        block = scores.get(point)
        if block is None:
            if index == 0:
                _issue(
                    issues,
                    gate,
                    f"{field}.{point}",
                    "missing_scores",
                    f"scores for {point} are required",
                )
            continue
        if not isinstance(block, Mapping):
            _issue(
                issues,
                gate,
                f"{field}.{point}",
                "bad_scores",
                f"scores for {point} must be an object",
            )
            continue
        for row in rows:
            cell = block.get(row)
            if not isinstance(cell, Mapping):
                _issue(
                    issues,
                    gate,
                    f"{field}.{point}.{row}",
                    "missing_score",
                    f"score for {row} at {point} is required",
                )
                continue
            value = cell.get("score")
            if not _is_int(value) or value < SCORE_MIN or value > SCORE_MAX:
                _issue(
                    issues,
                    gate,
                    f"{field}.{point}.{row}.score",
                    "bad_score",
                    "score must be an integer from 0 to 2",
                )
            if not _non_empty_str(cell.get("evidence")):
                _issue(
                    issues,
                    gate,
                    f"{field}.{point}.{row}.evidence",
                    "missing_score_evidence",
                    "every score needs its evidence location or reason",
                )


def _check_retests(
    retests: object,
    issues: list,
    gate: str,
    field: str,
    baseline_date: Optional[date] = None,
) -> None:
    """Delayed retests: prompts removed, at most one condition changed,
    dates increasing and after the baseline date when one is known."""
    if not isinstance(retests, list) or not retests:
        _issue(
            issues,
            gate,
            field,
            "missing_retests",
            "at least one delayed retest is required",
        )
        return
    previous: Optional[date] = baseline_date
    for index, entry in enumerate(retests):
        where = f"{field}[{index}]"
        if not isinstance(entry, Mapping):
            _issue(issues, gate, where, "not_an_object", "retest must be an object")
            continue
        removed = entry.get("prompts_removed")
        if (
            not isinstance(removed, list)
            or not removed
            or not all(_non_empty_str(x) for x in removed)
        ):
            _issue(
                issues,
                gate,
                f"{where}.prompts_removed",
                "prompts_not_removed",
                "a delayed retest must list the prompts that were removed",
            )
        changed = entry.get("changed_conditions")
        if changed is not None and (not isinstance(changed, list) or len(changed) > 1):
            _issue(
                issues,
                gate,
                f"{where}.changed_conditions",
                "too_many_changes",
                "at most one condition may change per retest",
            )
        if not _non_empty_str(entry.get("output")):
            _issue(
                issues,
                gate,
                f"{where}.output",
                "missing_output",
                "a retest must record its output",
            )
        if not _non_empty_str(entry.get("evidence_location")):
            _issue(
                issues,
                gate,
                f"{where}.evidence_location",
                "missing_evidence_location",
                "a retest must point at its raw evidence",
            )
        when = _parse_date(entry.get("date"))
        if when is None:
            _issue(
                issues,
                gate,
                f"{where}.date",
                "bad_date",
                "retest date must be YYYY-MM-DD",
            )
        elif previous is not None and when <= previous:
            _issue(
                issues,
                gate,
                f"{where}.date",
                "retest_not_after_previous",
                "retest dates must increase and come after the baseline",
            )
        else:
            previous = when


def _check_next_step(
    record: Mapping[str, Any],
    issues: list,
    gate: str,
    field: str,
    decisions: frozenset,
) -> None:
    """Every card ends with one decision, one smallest task, one review
    date and one statement of what cannot be concluded."""
    decision = record.get("decision")
    if decision not in decisions:
        _issue(
            issues,
            gate,
            f"{field}.decision",
            "bad_decision",
            f"decision must be one of {sorted(decisions)}",
        )
    if not _non_empty_str(record.get("next_smallest_task")):
        _issue(
            issues,
            gate,
            f"{field}.next_smallest_task",
            "missing_next_smallest_task",
            "the next smallest task must be a non-empty string",
        )
    if _parse_date(record.get("next_review_date")) is None:
        _issue(
            issues,
            gate,
            f"{field}.next_review_date",
            "bad_next_review_date",
            "next review date must be YYYY-MM-DD",
        )
    if not _non_empty_str(record.get("cannot_conclude")):
        _issue(
            issues,
            gate,
            f"{field}.cannot_conclude",
            "missing_cannot_conclude",
            "the card must state what cannot be concluded from it",
        )


def _check_task_header(
    card: Mapping[str, Any],
    issues: list,
    gate: str,
    field: str,
    task_kinds: Optional[frozenset] = None,
) -> None:
    """The task, its conditions and its boundaries, shared by the cards."""
    if not _non_empty_str(card.get("scenario")):
        _issue(
            issues,
            gate,
            f"{field}.scenario",
            "missing_scenario",
            "scenario must be a non-empty string",
        )
    task = card.get("task")
    if task_kinds is not None:
        if task not in task_kinds:
            _issue(
                issues,
                gate,
                f"{field}.task",
                "bad_task",
                f"task must be one of {sorted(task_kinds)}",
            )
    elif not _non_empty_str(task):
        _issue(
            issues,
            gate,
            f"{field}.task",
            "missing_task",
            "task must be a non-empty string",
        )
    if not _non_empty_str(card.get("material")):
        _issue(
            issues,
            gate,
            f"{field}.material",
            "missing_material",
            "material and its source must be named",
        )
    if not _non_empty_str(card.get("completion_standard")):
        _issue(
            issues,
            gate,
            f"{field}.completion_standard",
            "missing_completion_standard",
            "completion standard must be a non-empty string",
        )
    aids = card.get("allowed_aids")
    if not isinstance(aids, list):
        _issue(
            issues,
            gate,
            f"{field}.allowed_aids",
            "missing_allowed_aids",
            "allowed aids must be recorded as a list (empty when none)",
        )
    if not _non_empty_str(card.get("boundaries")):
        _issue(
            issues,
            gate,
            f"{field}.boundaries",
            "missing_boundaries",
            "privacy, copyright and exam boundaries must be stated",
        )


def _check_interruption(entry: object, issues: list, gate: str, field: str) -> None:
    """One interruption: state facts, classify the resistance, shrink the
    task to at most one third, produce a tiny output within 24 hours, and
    never catch up by staying up late."""
    if not isinstance(entry, Mapping):
        _issue(issues, gate, field, "not_an_object", "interruption must be an object")
        return
    if not _non_empty_str(entry.get("facts")):
        _issue(
            issues,
            gate,
            f"{field}.facts",
            "missing_facts",
            "an interruption must state the facts without a verdict on the person",
        )
    if entry.get("resistance") not in RESISTANCE_KINDS:
        _issue(
            issues,
            gate,
            f"{field}.resistance",
            "bad_resistance",
            f"resistance must be one of {sorted(RESISTANCE_KINDS)}",
        )
    fraction = entry.get("shrunk_fraction")
    if not _is_num(fraction) or fraction <= 0 or fraction > 1 / 3 + 1e-9:
        _issue(
            issues,
            gate,
            f"{field}.shrunk_fraction",
            "task_not_shrunk",
            "the task must shrink to at most one third of its size",
        )
    if not _non_empty_str(entry.get("tiny_output_within_24h")):
        _issue(
            issues,
            gate,
            f"{field}.tiny_output_within_24h",
            "missing_tiny_output",
            "a tiny output within 24 hours is required",
        )
    if entry.get("no_late_night_makeup") is not True:
        _issue(
            issues,
            gate,
            f"{field}.no_late_night_makeup",
            "late_night_makeup",
            "missed work is never caught up by staying up late",
        )
    if _parse_date(entry.get("recheck_date")) is None:
        _issue(
            issues,
            gate,
            f"{field}.recheck_date",
            "bad_recheck_date",
            "recheck date must be YYYY-MM-DD",
        )


def _result(passed_issues: list, **extra: Any) -> dict:
    return {"passed": not passed_issues, "issues": passed_issues, **extra}


# ── G5 · CEFR diagnostic ──────────────────────────────────────────────────


def verify_cefr_diagnostic(diagnostic: object) -> dict:
    """Gate one four-skill CEFR diagnostic (G5). Fail-closed.

    Each skill keeps its own baseline, its own five-dimension 0-2 scores
    and its own CEFR direction. An overall level, an average score or any
    single grade across skills fails outright: skills that differ widely
    are graded separately, never averaged. A CEFR direction is only a
    direction for the next practice, never a permanent level, and the
    record must acknowledge that the level words are the author's summary,
    not an official translation (see CEFR_NOTE).
    """
    issues: list = []
    if not isinstance(diagnostic, Mapping):
        return _result(
            [
                {
                    "gate": "d1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "diagnostic must be an object",
                }
            ],
            per_skill_totals={},
            skills_graded=[],
            collaboration_measured=[],
        )
    if not _non_empty_str(diagnostic.get("theme")):
        _issue(
            issues, "d1", "theme", "missing_theme", "theme must be a non-empty string"
        )
    if not _non_empty_str(diagnostic.get("scenario")):
        _issue(
            issues,
            "d1",
            "scenario",
            "missing_scenario",
            "scenario must be a non-empty string",
        )
    if not _non_empty_str(diagnostic.get("shared_minimum_delivery")):
        _issue(
            issues,
            "d1",
            "shared_minimum_delivery",
            "missing_shared_minimum_delivery",
            "the four skills need one shared minimum delivery",
        )
    start = _parse_date(diagnostic.get("start_date"))
    end = _parse_date(diagnostic.get("end_date"))
    if start is None or end is None or end < start:
        _issue(
            issues,
            "d1",
            "start_date",
            "bad_dates",
            "start and end dates must be YYYY-MM-DD with end on or after start",
        )
    if not _non_empty_str(diagnostic.get("shared_limits")):
        _issue(
            issues,
            "d1",
            "shared_limits",
            "missing_shared_limits",
            "shared limits (time, device, environment) must be stated",
        )
    aids = diagnostic.get("allowed_aids")
    if not isinstance(aids, list):
        _issue(
            issues,
            "d1",
            "allowed_aids",
            "missing_allowed_aids",
            "allowed aids must be recorded as a list (empty when none)",
        )
    if not _non_empty_str(diagnostic.get("boundaries")):
        _issue(
            issues,
            "d1",
            "boundaries",
            "missing_boundaries",
            "privacy, copyright and exam boundaries must be stated",
        )

    # d2: never average across skills.
    for key in ("overall_level", "average_score", "overall_score", "average_level"):
        if key in diagnostic:
            _issue(
                issues,
                "d2",
                key,
                "averaged_grade",
                "skills are never averaged into one grade; grade each skill separately",
            )

    samples = diagnostic.get("samples")
    if not isinstance(samples, Mapping):
        _issue(
            issues,
            "d2",
            "samples",
            "missing_samples",
            "samples must hold listening, reading, speaking and writing",
        )
        samples = {}
    per_skill_totals: dict = {}
    skills_graded: list = []
    for skill in SKILLS:
        sample = samples.get(skill)
        if not isinstance(sample, Mapping):
            _issue(
                issues,
                "d2",
                f"samples.{skill}",
                "missing_sample",
                f"{skill} sample is required",
            )
            continue
        skills_graded.append(skill)
        where = f"samples.{skill}"
        if not _non_empty_str(sample.get("evidence_location")):
            _issue(
                issues,
                "d2",
                f"{where}.evidence_location",
                "missing_evidence_location",
                "each skill sample must point at its raw evidence",
            )
        used = sample.get("aids_used")
        if not isinstance(used, list):
            _issue(
                issues,
                "d2",
                f"{where}.aids_used",
                "missing_aids_used",
                "each skill sample must record which aids were used (empty when none)",
            )
        if sample.get("ai_wrote_or_answered") is True:
            _issue(
                issues,
                "d2",
                f"{where}.ai_wrote_or_answered",
                "first_version_not_independent",
                "the first version must be the learner's own, not AI-written or AI-answered",
            )
        if skill == "listening":
            minutes = sample.get("audio_minutes")
            if (
                not _is_num(minutes)
                or minutes < LISTENING_MINUTES[0]
                or minutes > LISTENING_MINUTES[1]
            ):
                _issue(
                    issues,
                    "d2",
                    f"{where}.audio_minutes",
                    "bad_listening_length",
                    "listening baseline is 2-4 minutes of real audio",
                )
            if sample.get("subtitles_used_first_listen") is not False:
                _issue(
                    issues,
                    "d2",
                    f"{where}.subtitles_used_first_listen",
                    "subtitles_on_first_listen",
                    "the first listen is without subtitles",
                )
            details = sample.get("details")
            if not isinstance(details, list) or len(details) < 3:
                _issue(
                    issues,
                    "d2",
                    f"{where}.details",
                    "too_few_details",
                    "listening baseline needs a main idea and at least 3 certain details",
                )
            if not _non_empty_str(sample.get("main_idea")):
                _issue(
                    issues,
                    "d2",
                    f"{where}.main_idea",
                    "missing_main_idea",
                    "listening baseline needs its main idea",
                )
            if not _non_empty_str(sample.get("action_after")):
                _issue(
                    issues,
                    "d2",
                    f"{where}.action_after",
                    "missing_action_after",
                    "listening baseline needs the action it leads to",
                )
        elif skill == "reading":
            words = sample.get("word_count")
            if (
                not _is_int(words)
                or words < READING_WORDS[0]
                or words > READING_WORDS[1]
            ):
                _issue(
                    issues,
                    "d2",
                    f"{where}.word_count",
                    "bad_reading_length",
                    "reading baseline is 600-1000 words of real text",
                )
            points = sample.get("main_points")
            if not isinstance(points, list) or len(points) < 5:
                _issue(
                    issues,
                    "d2",
                    f"{where}.main_points",
                    "too_few_main_points",
                    "reading baseline needs five main-line sentences",
                )
            if not _non_empty_str(sample.get("evidence_position")):
                _issue(
                    issues,
                    "d2",
                    f"{where}.evidence_position",
                    "missing_evidence_position",
                    "reading baseline needs one evidence position",
                )
            if not _non_empty_str(sample.get("question_or_unknown")):
                _issue(
                    issues,
                    "d2",
                    f"{where}.question_or_unknown",
                    "missing_question_or_unknown",
                    "reading baseline needs one question or unknown",
                )
        elif skill == "speaking":
            minutes = sample.get("duration_minutes")
            if (
                not _is_num(minutes)
                or minutes < SPEAKING_MINUTES[0]
                or minutes > SPEAKING_MINUTES[1]
            ):
                _issue(
                    issues,
                    "d2",
                    f"{where}.duration_minutes",
                    "bad_speaking_length",
                    "speaking baseline is 2 minutes unscripted",
                )
            if sample.get("scripted") is not False:
                _issue(
                    issues,
                    "d2",
                    f"{where}.scripted",
                    "speaking_scripted",
                    "speaking baseline is unscripted",
                )
            if not _non_empty_str(sample.get("listener_can_repeat")):
                _issue(
                    issues,
                    "d2",
                    f"{where}.listener_can_repeat",
                    "missing_listener_can_repeat",
                    "speaking baseline needs what the listener can repeat back",
                )
        elif skill == "writing":
            words = sample.get("word_count")
            if (
                not _is_int(words)
                or words < WRITING_WORDS[0]
                or words > WRITING_WORDS[1]
            ):
                _issue(
                    issues,
                    "d2",
                    f"{where}.word_count",
                    "bad_writing_length",
                    "writing baseline is 180-250 words",
                )
            minutes = sample.get("minutes_used")
            if not _is_num(minutes) or minutes > WRITING_MINUTES:
                _issue(
                    issues,
                    "d2",
                    f"{where}.minutes_used",
                    "bad_writing_time",
                    "writing baseline is 20 minutes",
                )
            covers = sample.get("covers")
            if not isinstance(covers, list) or set(covers) != {
                "conclusion",
                "basis",
                "limits",
                "action",
            }:
                _issue(
                    issues,
                    "d2",
                    f"{where}.covers",
                    "writing_not_covered",
                    "the reader must learn the conclusion, basis, limits and action",
                )
        scores = sample.get("scores")
        total = 0
        scored = 0
        if isinstance(scores, Mapping):
            for dim in SCORE_DIMENSIONS:
                cell = scores.get(dim)
                if isinstance(cell, Mapping) and _is_int(cell.get("score")):
                    total += cell["score"]
                    scored += 1
        _check_scores(
            {"day_1": scores},
            issues,
            "d3",
            f"{where}.scores",
            SCORE_DIMENSIONS,
            ("day_1",),
        )
        if scored == len(SCORE_DIMENSIONS):
            per_skill_totals[skill] = total
        obstacle = sample.get("primary_obstacle")
        if obstacle not in PRIMARY_OBSTACLES[skill]:
            _issue(
                issues,
                "d3",
                f"{where}.primary_obstacle",
                "bad_primary_obstacle",
                f"primary obstacle for {skill} must be one of "
                f"{sorted(PRIMARY_OBSTACLES[skill])}",
            )
        if not _non_empty_str(sample.get("obstacle_evidence")):
            _issue(
                issues,
                "d3",
                f"{where}.obstacle_evidence",
                "missing_obstacle_evidence",
                "an obstacle without a sample or time span is not a conclusion yet",
            )
        direction = sample.get("cefr_direction")
        if direction is not None:
            if direction not in CEFR_LEVELS:
                _issue(
                    issues,
                    "d3",
                    f"{where}.cefr_direction",
                    "bad_cefr_direction",
                    f"CEFR direction must be one of {list(CEFR_LEVELS)}",
                )
            if sample.get("cefr_basis") not in CEFR_BASES:
                _issue(
                    issues,
                    "d3",
                    f"{where}.cefr_basis",
                    "missing_cefr_basis",
                    "a CEFR direction needs its basis: summary, teacher judgement or exam",
                )
            if sample.get("cefr_note_acknowledged") is not True:
                _issue(
                    issues,
                    "d3",
                    f"{where}.cefr_note_acknowledged",
                    "cefr_note_not_acknowledged",
                    "CEFR level words are the author's summary, not an official "
                    "translation; the record must say so",
                )

    # d4: collaboration dimensions are task dimensions, not extra levels.
    collaboration = diagnostic.get("collaboration")
    collaboration_measured: list = []
    if collaboration is not None:
        if not isinstance(collaboration, Mapping):
            _issue(
                issues,
                "d4",
                "collaboration",
                "bad_collaboration",
                "collaboration must be an object",
            )
        else:
            required = bool(diagnostic.get("collaboration_required"))
            for dim in COLLABORATION_DIMENSIONS:
                entry = collaboration.get(dim)
                if entry is None:
                    if required:
                        _issue(
                            issues,
                            "d4",
                            f"collaboration.{dim}",
                            "missing_collaboration",
                            f"{dim} is required when collaboration is required",
                        )
                    continue
                collaboration_measured.append(dim)
                if not isinstance(entry, Mapping):
                    _issue(
                        issues,
                        "d4",
                        f"collaboration.{dim}",
                        "not_an_object",
                        "collaboration entry must be an object",
                    )
                    continue
                if not _non_empty_str(entry.get("evidence_location")):
                    _issue(
                        issues,
                        "d4",
                        f"collaboration.{dim}.evidence_location",
                        "missing_evidence_location",
                        "a collaboration dimension needs its sample and evidence",
                    )
                if not _non_empty_str(entry.get("result")):
                    _issue(
                        issues,
                        "d4",
                        f"collaboration.{dim}.result",
                        "missing_result",
                        "a collaboration dimension needs its result",
                    )
                if entry.get("high_risk") is True and not _non_empty_str(
                    entry.get("sample")
                ):
                    _issue(
                        issues,
                        "d4",
                        f"collaboration.{dim}.sample",
                        "high_risk_unmeasured",
                        "a high-risk collaboration link must keep its sample; "
                        "no skill score may stand in for it",
                    )

    # d5: retest plan keeps the first version; it never overwrites it.
    day7 = _parse_date(diagnostic.get("day_7_parallel_date"))
    day30 = _parse_date(diagnostic.get("day_30_retest_date"))
    if day7 is not None and end is not None and day7 <= end:
        _issue(
            issues,
            "d5",
            "day_7_parallel_date",
            "retest_too_early",
            "the day-7 parallel task comes after the diagnostic",
        )
    if day30 is not None and end is not None and day30 <= end:
        _issue(
            issues,
            "d5",
            "day_30_retest_date",
            "retest_too_early",
            "the day-30 retest comes after the diagnostic",
        )
    if day7 is not None and day30 is not None and day30 <= day7:
        _issue(
            issues,
            "d5",
            "day_30_retest_date",
            "retest_out_of_order",
            "the day-30 retest comes after the day-7 parallel task",
        )

    # d6: one decision for the next cycle, per skill direction only.
    decision_block = diagnostic.get("decision")
    if not isinstance(decision_block, Mapping):
        _issue(
            issues,
            "d6",
            "decision",
            "missing_decision",
            "the diagnostic must end with a decision block",
        )
    else:
        _check_next_step(decision_block, issues, "d6", "decision", DIAGNOSTIC_DECISIONS)
        if not _non_empty_str(decision_block.get("strongest_evidence")):
            _issue(
                issues,
                "d6",
                "decision.strongest_evidence",
                "missing_strongest_evidence",
                "the decision needs the strongest real evidence",
            )
        if not _non_empty_str(decision_block.get("weakest_evidence")):
            _issue(
                issues,
                "d6",
                "decision.weakest_evidence",
                "missing_weakest_evidence",
                "the decision needs the weakest, most life-affecting evidence",
            )

    return _result(
        issues,
        per_skill_totals=per_skill_totals,
        skills_graded=skills_graded,
        collaboration_measured=collaboration_measured,
        cefr_note=CEFR_NOTE,
        cefr_global_scale_url=CEFR_GLOBAL_SCALE_URL,
    )


def _score_cells(values: Mapping[str, int]) -> dict:
    return {
        dim: {"score": values[dim], "evidence": f"sample {dim}"}
        for dim in SCORE_DIMENSIONS
    }


def example_cefr_diagnostic() -> dict:
    """A synthetic four-skill diagnostic that passes every G5 gate."""
    return {
        "theme": "Explain a delayed delivery to a customer",
        "scenario": "work",
        "shared_minimum_delivery": "a short status update the customer can act on",
        "start_date": "2026-11-02",
        "end_date": "2026-11-02",
        "shared_limits": "quiet room, phone microphone, no extra time",
        "allowed_aids": ["paper dictionary after the first version"],
        "boundaries": "no customer data, no exam material",
        "day_7_parallel_date": "2026-11-09",
        "day_30_retest_date": "2026-12-02",
        "samples": {
            "listening": {
                "evidence_location": "evidence/day-01/listening.mp3",
                "aids_used": [],
                "ai_wrote_or_answered": False,
                "audio_minutes": 3,
                "subtitles_used_first_listen": False,
                "main_idea": "the shipment is delayed by customs",
                "details": ["new date", "customs hold", "next update time"],
                "action_after": "tell the customer the new date",
                "scores": _score_cells(
                    {
                        "task_completion": 2,
                        "comprehensibility": 1,
                        "accuracy_range": 1,
                        "organisation_fluency": 1,
                        "revision_transfer": 1,
                    }
                ),
                "primary_obstacle": "sound",
                "obstacle_evidence": "missed word boundaries at 01:12",
                "cefr_direction": "B1",
                "cefr_basis": "coe_global_scale_summary",
                "cefr_note_acknowledged": True,
            },
            "reading": {
                "evidence_location": "evidence/day-01/reading.md",
                "aids_used": [],
                "ai_wrote_or_answered": False,
                "word_count": 800,
                "main_points": ["p1", "p2", "p3", "p4", "p5"],
                "evidence_position": "paragraph 3, line 2",
                "question_or_unknown": "what counts as a customs exception",
                "scores": _score_cells(
                    {
                        "task_completion": 2,
                        "comprehensibility": 2,
                        "accuracy_range": 1,
                        "organisation_fluency": 2,
                        "revision_transfer": 1,
                    }
                ),
                "primary_obstacle": "vocabulary",
                "obstacle_evidence": "three unknown verbs in paragraph 2",
                "cefr_direction": "B2",
                "cefr_basis": "teacher_judgement",
                "cefr_note_acknowledged": True,
            },
            "speaking": {
                "evidence_location": "evidence/day-01/speaking.mp3",
                "aids_used": [],
                "ai_wrote_or_answered": False,
                "duration_minutes": 2,
                "scripted": False,
                "listener_can_repeat": "delay reason and new date",
                "scores": _score_cells(
                    {
                        "task_completion": 1,
                        "comprehensibility": 1,
                        "accuracy_range": 1,
                        "organisation_fluency": 1,
                        "revision_transfer": 0,
                    }
                ),
                "primary_obstacle": "chunks",
                "obstacle_evidence": "paused twice looking for a phrase at 00:40",
            },
            "writing": {
                "evidence_location": "evidence/day-01/writing.md",
                "aids_used": [],
                "ai_wrote_or_answered": False,
                "word_count": 210,
                "minutes_used": 20,
                "covers": ["conclusion", "basis", "limits", "action"],
                "scores": _score_cells(
                    {
                        "task_completion": 2,
                        "comprehensibility": 2,
                        "accuracy_range": 1,
                        "organisation_fluency": 2,
                        "revision_transfer": 1,
                    }
                ),
                "primary_obstacle": "structure",
                "obstacle_evidence": "request buried in paragraph 3",
                "cefr_direction": "B1",
                "cefr_basis": "coe_global_scale_summary",
                "cefr_note_acknowledged": True,
            },
        },
        "collaboration": {
            "paraphrase_mediation": {
                "sample": "two short texts with different positions",
                "evidence_location": "evidence/day-01/mediation.md",
                "result": "listener could tell the two positions apart",
            },
        },
        "decision": {
            "decision": "continue",
            "strongest_evidence": "reading kept the main line without aids",
            "weakest_evidence": "speaking stalls when a phrase is missing",
            "next_smallest_task": "record one 90-second unscripted update",
            "next_review_date": "2026-11-09",
            "cannot_conclude": "one diagnostic cannot fix a permanent level",
        },
    }


# ── G6 · English evidence cards ───────────────────────────────────────────


def verify_vocabulary_card(card: object) -> dict:
    """Gate one vocabulary evidence card (G6).

    One real theme, one first encounter without a dictionary, an
    unknown-item decision queue, an eight-dimension audit per high-value
    item, and delayed retests. This is the evidence layer on top of Word
    Atlas (vocabulary plus FSRS); it never replaces FSRS scheduling.
    """
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "v1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "card must be an object",
                }
            ],
            active_items=0,
            audited_items=0,
        )
    _check_task_header(
        card,
        issues,
        "v1",
        "",
        frozenset({"listening", "reading", "speaking", "writing", "exam", "handover"}),
    )
    if card.get("fsrs_card_id") is not None and not _non_empty_str(
        card.get("fsrs_card_id")
    ):
        _issue(
            issues,
            "v1",
            "fsrs_card_id",
            "bad_fsrs_card_id",
            "a Word Atlas link must name the FSRS card",
        )

    first = card.get("first_encounter")
    if not isinstance(first, Mapping):
        _issue(
            issues,
            "v2",
            "first_encounter",
            "missing_first_encounter",
            "the first encounter without a dictionary must be saved",
        )
    else:
        if not _non_empty_str(first.get("understood_main")):
            _issue(
                issues,
                "v2",
                "first_encounter.understood_main",
                "missing_understood_main",
                "record what was understood before checking any word",
            )
        spots = first.get("uncertain_spots")
        if (
            not isinstance(spots, list)
            or not spots
            or not all(_non_empty_str(x) for x in spots)
        ):
            _issue(
                issues,
                "v2",
                "first_encounter.uncertain_spots",
                "missing_uncertain_spots",
                "the first encounter needs its uncertain spots",
            )
        if not _non_empty_str(first.get("raw_location")):
            _issue(
                issues,
                "v2",
                "first_encounter.raw_location",
                "missing_raw_location",
                "the raw retelling, recording or writing must be kept",
            )
        if first.get("task_completed") not in TASK_OUTCOMES:
            _issue(
                issues,
                "v2",
                "first_encounter.task_completed",
                "bad_task_completed",
                "task completion must be yes, partial or no",
            )

    queue = card.get("unknown_queue")
    active_items = 0
    if not isinstance(queue, list) or not queue:
        _issue(
            issues,
            "v3",
            "unknown_queue",
            "missing_unknown_queue",
            "the unknown-item decision queue is required",
        )
    else:
        for index, item in enumerate(queue):
            where = f"unknown_queue[{index}]"
            if not isinstance(item, Mapping):
                _issue(
                    issues, "v3", where, "not_an_object", "queue item must be an object"
                )
                continue
            if not _non_empty_str(item.get("item")):
                _issue(
                    issues,
                    "v3",
                    f"{where}.item",
                    "missing_item",
                    "queue item must name the word or chunk",
                )
            impact = item.get("impact")
            if impact not in UNKNOWN_IMPACTS:
                _issue(
                    issues,
                    "v3",
                    f"{where}.impact",
                    "bad_impact",
                    f"impact must be one of {sorted(UNKNOWN_IMPACTS)}",
                )
            decision = item.get("decision")
            if decision not in UNKNOWN_DECISIONS:
                _issue(
                    issues,
                    "v3",
                    f"{where}.decision",
                    "bad_decision",
                    f"decision must be one of {sorted(UNKNOWN_DECISIONS)}",
                )
            if impact == "blocking" and decision == "skip":
                _issue(
                    issues,
                    "v3",
                    f"{where}.decision",
                    "blocking_skipped",
                    "a blocking item may not be skipped",
                )
            if decision == "actively_learn":
                active_items += 1
            if decision == "expert_verify" and not _non_empty_str(item.get("verifier")):
                _issue(
                    issues,
                    "v3",
                    f"{where}.verifier",
                    "missing_verifier",
                    "an expert-verify item must name its verifier",
                )
            if not _non_empty_str(item.get("basis")):
                _issue(
                    issues,
                    "v3",
                    f"{where}.basis",
                    "missing_basis",
                    "each queue decision needs its basis",
                )
            if not _non_empty_str(item.get("next_check")):
                _issue(
                    issues,
                    "v3",
                    f"{where}.next_check",
                    "missing_next_check",
                    "each queue item needs its next check point",
                )
        if active_items > MAX_ACTIVE_ITEMS:
            _issue(
                issues,
                "v3",
                "unknown_queue",
                "too_many_active_items",
                f"at most {MAX_ACTIVE_ITEMS} items enter active learning per round",
            )
        if active_items < 1:
            _issue(
                issues,
                "v3",
                "unknown_queue",
                "no_active_items",
                "at least one item must enter active learning per round",
            )

    audit = card.get("audit_items")
    audited_items = 0
    if not isinstance(audit, list) or not audit:
        _issue(
            issues,
            "v4",
            "audit_items",
            "missing_audit_items",
            "at least one high-value item needs its eight-dimension audit",
        )
    else:
        for index, item in enumerate(audit):
            where = f"audit_items[{index}]"
            if not isinstance(item, Mapping):
                _issue(
                    issues, "v4", where, "not_an_object", "audit item must be an object"
                )
                continue
            audited_items += 1
            if not _non_empty_str(item.get("item")):
                _issue(
                    issues,
                    "v4",
                    f"{where}.item",
                    "missing_item",
                    "audit item must name the word or chunk",
                )
            for dim in VOCAB_AUDIT_DIMENSIONS:
                if not _non_empty_str(item.get(dim)):
                    _issue(
                        issues,
                        "v4",
                        f"{where}.{dim}",
                        "missing_audit_dimension",
                        f"audit dimension {dim} must be recorded",
                    )
            if not _non_empty_str(item.get("near_synonym_or_counterexample")):
                _issue(
                    issues,
                    "v4",
                    f"{where}.near_synonym_or_counterexample",
                    "missing_counterexample",
                    "each audited item needs one near synonym or counterexample",
                )

    checks = card.get("verification")
    if not isinstance(checks, list) or not checks:
        _issue(
            issues,
            "v5",
            "verification",
            "missing_verification",
            "at least one sense, collocation or register check is required",
        )
    else:
        for index, check in enumerate(checks):
            where = f"verification[{index}]"
            if not isinstance(check, Mapping):
                _issue(
                    issues,
                    "v5",
                    where,
                    "not_an_object",
                    "verification entry must be an object",
                )
                continue
            if not _non_empty_str(check.get("content")):
                _issue(
                    issues,
                    "v5",
                    f"{where}.content",
                    "missing_content",
                    "verification entry must name what is checked",
                )
            if not _non_empty_str(check.get("source")):
                _issue(
                    issues,
                    "v5",
                    f"{where}.source",
                    "missing_source",
                    "a dictionary, corpus or first-hand source must be named",
                )
            if not _non_empty_str(check.get("result")):
                _issue(
                    issues,
                    "v5",
                    f"{where}.result",
                    "missing_result",
                    "verification entry needs its result",
                )
    if _parse_date(card.get("checked_date")) is None:
        _issue(
            issues,
            "v5",
            "checked_date",
            "bad_checked_date",
            "check date must be YYYY-MM-DD",
        )
    if not _non_empty_str(card.get("final_judge_for_high_risk_terms")):
        _issue(
            issues,
            "v5",
            "final_judge_for_high_risk_terms",
            "missing_final_judge",
            "high-risk terms need a named final judge",
        )

    recall = card.get("unprompted_recall")
    if not isinstance(recall, Mapping):
        _issue(
            issues,
            "v6",
            "unprompted_recall",
            "missing_unprompted_recall",
            "an unprompted recall design is required",
        )
    else:
        if not _non_empty_str(recall.get("real_intent")):
            _issue(
                issues,
                "v6",
                "unprompted_recall.real_intent",
                "missing_real_intent",
                "recall needs its real intent or situation cue",
            )
        if not _non_empty_str(recall.get("prompts_to_remove_next")):
            _issue(
                issues,
                "v6",
                "unprompted_recall.prompts_to_remove_next",
                "missing_prompts_to_remove",
                "the next round must name the prompts it removes",
            )
        attempts = recall.get("attempts")
        if not isinstance(attempts, list) or not attempts:
            _issue(
                issues,
                "v6",
                "unprompted_recall.attempts",
                "missing_attempts",
                "at least one recall attempt is required",
            )
        elif not all(
            isinstance(a, Mapping)
            and _non_empty_str(a.get("conditions"))
            and _non_empty_str(a.get("expression"))
            and _non_empty_str(a.get("result"))
            for a in attempts
        ):
            _issue(
                issues,
                "v6",
                "unprompted_recall.attempts",
                "bad_attempt",
                "each attempt needs conditions, expression and result",
            )

    listener = card.get("listener_check")
    if not isinstance(listener, Mapping):
        _issue(
            issues,
            "v7",
            "listener_check",
            "missing_listener_check",
            "a real listener check is required",
        )
    else:
        if not _non_empty_str(listener.get("listener_rephrase")):
            _issue(
                issues,
                "v7",
                "listener_check.listener_rephrase",
                "missing_listener_rephrase",
                "the listener must repeat back what was received",
            )
        if listener.get("task_completed") not in TASK_OUTCOMES:
            _issue(
                issues,
                "v7",
                "listener_check.task_completed",
                "bad_task_completed",
                "task completion must be yes, partial or no",
            )

    errors = card.get("errors")
    if not isinstance(errors, list):
        _issue(
            issues,
            "v8",
            "errors",
            "missing_errors",
            "errors must be a list (empty only with a no-error statement)",
        )
    elif errors:
        for index, error in enumerate(errors):
            where = f"errors[{index}]"
            if not isinstance(error, Mapping):
                _issue(issues, "v8", where, "not_an_object", "error must be an object")
                continue
            if error.get("error_type") not in (
                "form",
                "sound",
                "sense",
                "collocation",
                "grammar",
                "register",
                "slow_recall",
                "transfer_failure",
            ):
                _issue(
                    issues,
                    "v8",
                    f"{where}.error_type",
                    "bad_error_type",
                    "error type must be a known vocabulary error type",
                )
            if not _non_empty_str(error.get("next_change")):
                _issue(
                    issues,
                    "v8",
                    f"{where}.next_change",
                    "missing_next_change",
                    "each error needs the one thing changed next",
                )
    elif not _non_empty_str(card.get("no_error_statement")):
        _issue(
            issues,
            "v8",
            "no_error_statement",
            "missing_no_error_statement",
            "a card with no errors must say so explicitly",
        )

    baseline_date = _parse_date(card.get("date"))
    _check_retests(card.get("retests"), issues, "v9", "retests", baseline_date)
    _check_scores(
        card.get("scores"),
        issues,
        "v9",
        "scores",
        VOCAB_SCORE_ROWS,
        ("day_1", "day_7", "day_14"),
    )
    _check_next_step(card, issues, "v10", "", VOCAB_DECISIONS)
    return _result(issues, active_items=active_items, audited_items=audited_items)


def example_vocabulary_card() -> dict:
    """A synthetic vocabulary card that passes every G6 vocabulary gate."""
    return {
        "scenario": "work handover",
        "task": "reading",
        "material": "supplier notice, 2026-11-02 version",
        "completion_standard": "the reader knows the new date and the next step",
        "allowed_aids": ["paper dictionary after the first encounter"],
        "boundaries": "no supplier pricing, no exam material",
        "fsrs_card_id": "wordatlas-123",
        "date": "2026-11-02",
        "first_encounter": {
            "understood_main": "the delivery date moves",
            "uncertain_spots": ["one verb in sentence 2", "a date phrase"],
            "raw_location": "evidence/vocab/day-01/first.md",
            "task_completed": "partial",
        },
        "unknown_queue": [
            {
                "item": "postpone",
                "impact": "important",
                "decision": "actively_learn",
                "basis": "it carries the new date",
                "next_check": "day 7 recall",
            },
            {
                "item": "customs clearance",
                "impact": "blocking",
                "decision": "quick_check",
                "basis": "the whole notice turns on it",
                "next_check": "day 1 retest",
            },
            {
                "item": "whereas",
                "impact": "minor",
                "decision": "skip",
                "basis": "it does not change the date",
                "next_check": "next reading",
            },
            {
                "item": "tariff code",
                "impact": "important",
                "decision": "expert_verify",
                "verifier": "supplier contact",
                "basis": "a wrong code changes the fee",
                "next_check": "supplier reply",
            },
        ],
        "audit_items": [
            {
                "item": "postpone",
                "task_function": "state the new date",
                "form": "postpone / postponed / postponing",
                "sound": "stress on the second syllable",
                "sense": "move to a later time",
                "collocation": "postpone the delivery",
                "grammar": "transitive verb",
                "register": "neutral, work email",
                "concept_boundary": "not cancel, only later",
                "recall_condition": "needs the date as a cue",
                "near_synonym_or_counterexample": "delay is looser; postpone is decided",
            }
        ],
        "verification": [
            {
                "content": "sense",
                "candidate": "move to a later time",
                "source": "paper dictionary, 2024 edition, p. 812",
                "result": "confirmed",
                "still_unknown": "none",
            }
        ],
        "checked_date": "2026-11-02",
        "final_judge_for_high_risk_terms": "supplier contact",
        "unprompted_recall": {
            "real_intent": "tell a colleague the delivery moved",
            "first_prompts_allowed": ["the notice sentence"],
            "prompts_to_remove_next": "the notice sentence",
            "attempts": [
                {
                    "conditions": "no answer shown",
                    "expression": "we postpone the delivery to Friday",
                    "recall_time": "4 seconds",
                    "result": "correct",
                }
            ],
        },
        "listener_check": {
            "listener_rephrase": "delivery moves to Friday",
            "task_completed": "yes",
        },
        "errors": [
            {
                "sample": "we postpone to Friday",
                "error_type": "collocation",
                "gap": "missing the object once",
                "next_change": "always say postpone + what",
                "retest_conditions": "new topic, same task",
            }
        ],
        "retests": [
            {
                "date": "2026-11-09",
                "prompts_removed": ["the notice sentence"],
                "changed_conditions": ["audience"],
                "output": "told a colleague the new date",
                "evidence_location": "evidence/vocab/day-07/retest.md",
            }
        ],
        "scores": {
            "day_1": {
                row: {"score": 1, "evidence": "day-1 attempt"}
                for row in VOCAB_SCORE_ROWS
            },
            "day_7": {
                row: {"score": 2, "evidence": "day-7 retest"}
                for row in VOCAB_SCORE_ROWS
            },
        },
        "decision": "keep_learning",
        "next_smallest_task": "use postpone in one real message",
        "next_review_date": "2026-11-16",
        "cannot_conclude": "one card cannot prove the word is learned for good",
    }


def verify_grammar_card(card: object) -> dict:
    """Gate one grammar evidence card (G6): one high-impact structure,
    tracked from the original sentence through a contrast card, revisions
    and delayed retests."""
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "g1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "card must be an object",
                }
            ],
            structure=None,
        )
    _check_task_header(card, issues, "g1", "")
    if not _non_empty_str(card.get("structure")):
        _issue(
            issues,
            "g1",
            "structure",
            "missing_structure",
            "one high-impact structure is tracked per card",
        )
    problem = card.get("problem")
    if not isinstance(problem, Mapping):
        _issue(
            issues,
            "g2",
            "problem",
            "missing_problem",
            "the structure problem must be saved",
        )
    else:
        for key in ("original", "listener_likely_reading", "intended_meaning"):
            if not _non_empty_str(problem.get(key)):
                _issue(
                    issues,
                    "g2",
                    f"problem.{key}",
                    "missing_problem_field",
                    f"problem needs {key}",
                )
        if problem.get("impact_type") not in (
            "meaning_change",
            "task_blocked",
            "high_frequency",
            "register_mismatch",
            "low_impact",
        ):
            _issue(
                issues,
                "g2",
                "problem.impact_type",
                "bad_impact_type",
                "impact type must be a known impact type",
            )
        contrasts = problem.get("contrasts")
        if not isinstance(contrasts, list) or len(contrasts) < 2:
            _issue(
                issues,
                "g2",
                "problem.contrasts",
                "too_few_contrasts",
                "at least two contrast forms are required",
            )
        elif not all(
            isinstance(c, Mapping)
            and _non_empty_str(c.get("form_choice"))
            and _non_empty_str(c.get("reality_relation"))
            and isinstance(c.get("fits_task"), bool)
            for c in contrasts
        ):
            _issue(
                issues,
                "g2",
                "problem.contrasts",
                "bad_contrast",
                "each contrast needs its form, its reality relation and fits_task",
            )

    contrast = card.get("contrast_card")
    if not isinstance(contrast, Mapping):
        _issue(
            issues,
            "g3",
            "contrast_card",
            "missing_contrast_card",
            "the meaning contrast card is required",
        )
    else:
        for key in (
            "meaning",
            "confusable_form",
            "example_with_source",
            "own_explanation",
            "counterexample_or_boundary",
        ):
            if not _non_empty_str(contrast.get(key)):
                _issue(
                    issues,
                    "g3",
                    f"contrast_card.{key}",
                    "missing_contrast_field",
                    f"contrast card needs {key}",
                )

    revisions = card.get("revisions")
    if not isinstance(revisions, list):
        _issue(
            issues, "g4", "revisions", "missing_revisions", "revisions must be a list"
        )
    else:
        kinds = [r.get("kind") for r in revisions if isinstance(r, Mapping)]
        for kind in ("first", "revised", "independent_redo"):
            if kind not in kinds:
                _issue(
                    issues,
                    "g4",
                    "revisions",
                    "missing_revision_kind",
                    f"revision kind {kind} is required",
                )
        for index, revision in enumerate(revisions):
            where = f"revisions[{index}]"
            if not isinstance(revision, Mapping):
                _issue(
                    issues, "g4", where, "not_an_object", "revision must be an object"
                )
                continue
            for key in ("conditions", "text_location", "what_changed", "why"):
                if not _non_empty_str(revision.get(key)):
                    _issue(
                        issues,
                        "g4",
                        f"{where}.{key}",
                        "missing_revision_field",
                        f"revision needs {key}",
                    )
            if (
                revision.get("kind") == "independent_redo"
                and revision.get("closed_material") is not True
            ):
                _issue(
                    issues,
                    "g4",
                    f"{where}.closed_material",
                    "independent_redo_not_closed",
                    "the independent redo is done with the material closed",
                )

    skill_use = card.get("skill_use")
    if not isinstance(skill_use, list) or not skill_use:
        _issue(
            issues,
            "g5",
            "skill_use",
            "missing_skill_use",
            "at least one skill use is required",
        )
    else:
        used = set()
        for index, entry in enumerate(skill_use):
            where = f"skill_use[{index}]"
            if not isinstance(entry, Mapping):
                _issue(
                    issues, "g5", where, "not_an_object", "skill use must be an object"
                )
                continue
            skill = entry.get("skill")
            if skill not in SKILLS:
                _issue(
                    issues,
                    "g5",
                    f"{where}.skill",
                    "bad_skill",
                    "skill must be listening, reading, speaking or writing",
                )
            else:
                used.add(skill)
            for key in ("small_task", "result", "evidence"):
                if not _non_empty_str(entry.get(key)):
                    _issue(
                        issues,
                        "g5",
                        f"{where}.{key}",
                        "missing_skill_use_field",
                        f"skill use needs {key}",
                    )
        if not (used & {"listening", "reading"}):
            _issue(
                issues,
                "g5",
                "skill_use",
                "missing_input_observation",
                "at least one input observation (listening or reading) is required",
            )
        if not (used & {"speaking", "writing"}):
            _issue(
                issues,
                "g5",
                "skill_use",
                "missing_active_output",
                "at least one active output (speaking or writing) is required",
            )

    baseline_date = _parse_date(card.get("date"))
    _check_retests(card.get("retests"), issues, "g6", "retests", baseline_date)
    _check_scores(
        card.get("scores"),
        issues,
        "g7",
        "scores",
        GRAMMAR_SCORE_ROWS,
        ("day_1", "day_7", "day_14"),
    )
    _check_next_step(card, issues, "g8", "", GRAMMAR_DECISIONS)
    return _result(issues, structure=card.get("structure"))


def example_grammar_card() -> dict:
    """A synthetic grammar card that passes every G6 grammar gate."""
    return {
        "scenario": "work email",
        "task": "write a short delay notice",
        "material": "supplier notice, 2026-11-02 version",
        "completion_standard": "the reader knows the new date and the next step",
        "allowed_aids": ["grammar reference after the first version"],
        "boundaries": "no customer data, no exam material",
        "date": "2026-11-02",
        "structure": "past perfect vs simple past for the delay reason",
        "problem": {
            "original": "we delayed the delivery because customs held it",
            "listener_likely_reading": "the delay happened once, order unclear",
            "intended_meaning": "customs held it first, then we delayed",
            "impact_type": "meaning_change",
            "contrasts": [
                {
                    "form_choice": "simple past for both verbs",
                    "reality_relation": "order unclear",
                    "fits_task": False,
                },
                {
                    "form_choice": "past perfect for the earlier event",
                    "reality_relation": "order clear",
                    "fits_task": True,
                },
            ],
        },
        "contrast_card": {
            "meaning": "which event happened first",
            "confusable_form": "simple past for both events",
            "example_with_source": "textbook unit 4, example 2",
            "own_explanation": "past perfect marks the earlier of two past events",
            "counterexample_or_boundary": "one past event alone needs no past perfect",
        },
        "revisions": [
            {
                "kind": "first",
                "conditions": "no help",
                "text_location": "evidence/grammar/day-01/first.md",
                "what_changed": "nothing yet",
                "why": "baseline",
            },
            {
                "kind": "revised",
                "conditions": "after feedback",
                "text_location": "evidence/grammar/day-01/revised.md",
                "what_changed": "earlier verb to past perfect",
                "why": "the order of events was unclear",
            },
            {
                "kind": "independent_redo",
                "conditions": "material closed",
                "closed_material": True,
                "text_location": "evidence/grammar/day-01/redo.md",
                "what_changed": "kept past perfect without looking",
                "why": "the rule held in a new sentence",
            },
        ],
        "skill_use": [
            {
                "skill": "reading",
                "small_task": "mark the time order in two sentences",
                "result": "found both orders",
                "evidence": "evidence/grammar/day-01/reading.md",
            },
            {
                "skill": "writing",
                "small_task": "write two new sentences with the structure",
                "result": "both correct",
                "evidence": "evidence/grammar/day-01/writing.md",
            },
        ],
        "retests": [
            {
                "date": "2026-11-09",
                "prompts_removed": ["rule card", "first version"],
                "changed_conditions": ["topic"],
                "output": "new email with the structure used once",
                "evidence_location": "evidence/grammar/day-07/retest.md",
            }
        ],
        "scores": {
            "day_1": {
                row: {"score": 1, "evidence": "day-1 attempt"}
                for row in GRAMMAR_SCORE_ROWS
            },
            "day_7": {
                row: {"score": 2, "evidence": "day-7 retest"}
                for row in GRAMMAR_SCORE_ROWS
            },
        },
        "decision": "continue_same_structure",
        "next_smallest_task": "use the structure in one new sentence",
        "next_review_date": "2026-11-16",
        "cannot_conclude": "one card cannot prove the structure is stable",
    }


def verify_listening_card(card: object) -> dict:
    """Gate one listening evidence card (G6): material conditions, a
    first listen without subtitles, a six-layer error map, the subtitle
    scaffold ladder, and delayed retests. Play counts are never evidence;
    every listen must leave a new judgement."""
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "l1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "card must be an object",
                }
            ],
            stages=0,
            errors=0,
        )
    _check_task_header(
        card,
        issues,
        "l1",
        "",
        frozenset(
            {
                "gist",
                "details",
                "track_relations",
                "take_action",
                "enter_interaction",
                "transfer",
            }
        ),
    )
    material = card.get("material_detail")
    if not isinstance(material, Mapping):
        _issue(
            issues,
            "l1",
            "material_detail",
            "missing_material_detail",
            "main material title, source, length and transcript quality are required",
        )
    else:
        for key in ("title", "source", "accessed_date"):
            if not _non_empty_str(material.get(key)):
                _issue(
                    issues,
                    "l1",
                    f"material_detail.{key}",
                    "missing_material_field",
                    f"material needs {key}",
                )
        minutes = material.get("duration_minutes")
        if not _is_num(minutes) or minutes <= 0:
            _issue(
                issues,
                "l1",
                "material_detail.duration_minutes",
                "bad_duration",
                "material length in minutes is required",
            )
        if material.get("transcript_quality") not in (
            "human",
            "auto_unchecked",
            "none",
        ):
            _issue(
                issues,
                "l1",
                "material_detail.transcript_quality",
                "bad_transcript_quality",
                "transcript quality must be human, auto_unchecked or none",
            )

    first = card.get("first_listen")
    if not isinstance(first, Mapping):
        _issue(
            issues,
            "l2",
            "first_listen",
            "missing_first_listen",
            "the first listen without subtitles must be saved",
        )
    else:
        if first.get("subtitles_used") is not False:
            _issue(
                issues,
                "l2",
                "first_listen.subtitles_used",
                "subtitles_on_first_listen",
                "the first listen is without subtitles",
            )
        if not _non_empty_str(first.get("main_idea")):
            _issue(
                issues,
                "l2",
                "first_listen.main_idea",
                "missing_main_idea",
                "first listen needs its main idea",
            )
        details = first.get("details")
        if not isinstance(details, list) or len(details) < 3:
            _issue(
                issues,
                "l2",
                "first_listen.details",
                "too_few_details",
                "first listen needs at least 3 certain details",
            )
        if not isinstance(first.get("uncertain_segments"), list) or not first.get(
            "uncertain_segments"
        ):
            _issue(
                issues,
                "l2",
                "first_listen.uncertain_segments",
                "missing_uncertain_segments",
                "first listen needs its uncertain segments",
            )
        if not _non_empty_str(first.get("action_after")):
            _issue(
                issues,
                "l2",
                "first_listen.action_after",
                "missing_action_after",
                "first listen needs the action it leads to",
            )
        if not _non_empty_str(first.get("answer_location")):
            _issue(
                issues,
                "l2",
                "first_listen.answer_location",
                "missing_answer_location",
                "first-listen answers must be kept, not overwritten later",
            )

    errors = card.get("error_map")
    error_count = 0
    if not isinstance(errors, list):
        _issue(
            issues,
            "l3",
            "error_map",
            "missing_error_map",
            "error map must be a list (empty only with a no-error statement)",
        )
    elif errors:
        for index, error in enumerate(errors):
            where = f"error_map[{index}]"
            if not isinstance(error, Mapping):
                _issue(issues, "l3", where, "not_an_object", "error must be an object")
                continue
            error_count += 1
            for key in ("segment", "heard_as", "reliable_content", "action"):
                if not _non_empty_str(error.get(key)):
                    _issue(
                        issues,
                        "l3",
                        f"{where}.{key}",
                        "missing_error_field",
                        f"error needs {key}",
                    )
            if error.get("layer") not in LISTENING_ERROR_LAYERS:
                _issue(
                    issues,
                    "l3",
                    f"{where}.layer",
                    "bad_error_layer",
                    f"error layer must be one of {sorted(LISTENING_ERROR_LAYERS)}",
                )
            if error.get("impact") not in IMPACT_TYPES:
                _issue(
                    issues,
                    "l3",
                    f"{where}.impact",
                    "bad_impact",
                    f"impact must be one of {sorted(IMPACT_TYPES)}",
                )
    elif not _non_empty_str(card.get("no_error_statement")):
        _issue(
            issues,
            "l3",
            "no_error_statement",
            "missing_no_error_statement",
            "a card with no errors must say so explicitly",
        )

    stages = card.get("scaffold_ladder")
    stage_count = 0
    if not isinstance(stages, list) or len(stages) != 6:
        _issue(
            issues,
            "l4",
            "scaffold_ladder",
            "bad_scaffold_ladder",
            "the subtitle scaffold ladder has six stages in order",
        )
    else:
        for index, stage in enumerate(stages):
            where = f"scaffold_ladder[{index}]"
            if not isinstance(stage, Mapping):
                _issue(
                    issues,
                    "l4",
                    where,
                    "not_an_object",
                    "ladder stage must be an object",
                )
                continue
            stage_count += 1
            if stage.get("stage") != index + 1:
                _issue(
                    issues,
                    "l4",
                    f"{where}.stage",
                    "ladder_out_of_order",
                    "ladder stages run 1 to 6 in order",
                )
            if not _non_empty_str(stage.get("action")):
                _issue(
                    issues,
                    "l4",
                    f"{where}.action",
                    "missing_action",
                    "each ladder stage needs its action",
                )
            if not _non_empty_str(stage.get("new_evidence")):
                _issue(
                    issues,
                    "l4",
                    f"{where}.new_evidence",
                    "missing_new_evidence",
                    "each listen must leave new evidence",
                )
            if not _non_empty_str(stage.get("still_cannot_prove")):
                _issue(
                    issues,
                    "l4",
                    f"{where}.still_cannot_prove",
                    "missing_still_cannot_prove",
                    "each stage must say what it still cannot prove",
                )
        last = stages[5]
        if isinstance(last, Mapping):
            days = last.get("days_later")
            if not _is_int(days) or days < 3 or days > 7:
                _issue(
                    issues,
                    "l4",
                    "scaffold_ladder[5].days_later",
                    "bad_delayed_stage",
                    "stage 6 is a parallel-material retest 3-7 days later",
                )
            if last.get("parallel_material") is not True:
                _issue(
                    issues,
                    "l4",
                    "scaffold_ladder[5].parallel_material",
                    "not_parallel_material",
                    "stage 6 retests with parallel material",
                )

    baseline_date = _parse_date(card.get("date"))
    _check_retests(card.get("retests"), issues, "l5", "retests", baseline_date)
    _check_scores(
        card.get("scores"),
        issues,
        "l5",
        "scores",
        LISTENING_SCORE_ROWS,
        ("day_1", "day_7", "day_14"),
    )
    _check_next_step(card, issues, "l6", "", LISTENING_DECISIONS)
    return _result(issues, stages=stage_count, errors=error_count)


def example_listening_card() -> dict:
    """A synthetic listening card that passes every G6 listening gate."""
    return {
        "scenario": "work meeting",
        "task": "gist",
        "material": "weekly sync recording",
        "material_detail": {
            "title": "weekly sync, 2026-11-02",
            "source": "team recording",
            "accessed_date": "2026-11-02",
            "duration_minutes": 3,
            "transcript_quality": "human",
        },
        "completion_standard": "the listener can repeat the decision and next step",
        "allowed_aids": ["replay of short segments after the first listen"],
        "boundaries": "no recording shared outside the team",
        "date": "2026-11-02",
        "first_listen": {
            "subtitles_used": False,
            "main_idea": "the launch moves to Friday",
            "details": ["new date", "owner", "next check-in"],
            "attitude_or_purpose": "inform and assign",
            "uncertain_segments": ["01:12-01:20"],
            "action_after": "update the launch note",
            "answer_location": "evidence/listening/day-01/first.md",
        },
        "error_map": [
            {
                "segment": "01:12-01:20",
                "heard_as": "we will ship it",
                "reliable_content": "we will hold it",
                "layer": "known_not_heard",
                "impact": "meaning_change",
                "action": "replay the 8-second segment once",
            }
        ],
        "scaffold_ladder": [
            {
                "stage": 1,
                "action": "first listen without subtitles",
                "new_evidence": "main idea and 3 details",
                "still_cannot_prove": "the uncertain segment",
            },
            {
                "stage": 2,
                "action": "replay the 8-second problem segment",
                "new_evidence": "heard the verb clearly",
                "still_cannot_prove": "whether it transfers",
            },
            {
                "stage": 3,
                "action": "check the transcript for word boundaries",
                "new_evidence": "word boundary confirmed",
                "still_cannot_prove": "understanding without text",
            },
            {
                "stage": 4,
                "action": "check one definition",
                "new_evidence": "confirmed the key term",
                "still_cannot_prove": "fast speech without text",
            },
            {
                "stage": 5,
                "action": "listen again at normal speed without text",
                "new_evidence": "meaning triggered by sound alone",
                "still_cannot_prove": "a new speaker",
            },
            {
                "stage": 6,
                "action": "parallel material retest",
                "days_later": 5,
                "parallel_material": True,
                "new_evidence": "main idea kept on new material",
                "still_cannot_prove": "a noisy room",
            },
        ],
        "retests": [
            {
                "date": "2026-11-09",
                "prompts_removed": ["transcript", "old notes"],
                "changed_conditions": ["material"],
                "output": "main idea and details on parallel material",
                "evidence_location": "evidence/listening/day-07/retest.md",
            }
        ],
        "scores": {
            "day_1": {
                row: {"score": 1, "evidence": "day-1 attempt"}
                for row in LISTENING_SCORE_ROWS
            },
            "day_7": {
                row: {"score": 2, "evidence": "day-7 retest"}
                for row in LISTENING_SCORE_ROWS
            },
        },
        "decision": "continue_main_material",
        "next_smallest_task": "first-listen one new 3-minute recording",
        "next_review_date": "2026-11-16",
        "cannot_conclude": "one card cannot prove listening in a noisy room",
    }


def verify_reading_card(card: object) -> dict:
    """Gate one reading evidence card (G6): source and version, an
    unpolished first read, a six-layer obstacle map, a claim map, a
    technical-fact card when the material is technical, and delayed
    retests. Pages read are never evidence; the retest is."""
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "r1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "card must be an object",
                }
            ],
            claims=0,
            technical=False,
        )
    _check_task_header(
        card,
        issues,
        "r1",
        "",
        frozenset(
            {
                "locate_information",
                "understand_argument",
                "read_technical_doc",
                "build_stamina",
                "synthesise_sources",
                "support_decision",
            }
        ),
    )
    source = card.get("source_detail")
    if not isinstance(source, Mapping):
        _issue(
            issues,
            "r1",
            "source_detail",
            "missing_source_detail",
            "source, version and access date are required",
        )
    else:
        for key in (
            "author_or_maintainer",
            "title",
            "version_or_date",
            "accessed_date",
            "text_length",
        ):
            if not _non_empty_str(source.get(key)):
                _issue(
                    issues,
                    "r1",
                    f"source_detail.{key}",
                    "missing_source_field",
                    f"source needs {key}",
                )

    first = card.get("first_read")
    if not isinstance(first, Mapping):
        _issue(
            issues,
            "r2",
            "first_read",
            "missing_first_read",
            "the unpolished first read must be saved",
        )
    else:
        for key in (
            "conditions",
            "main_idea",
            "progression",
            "what_author_wants",
            "one_uncertain",
            "action_after",
        ):
            if not _non_empty_str(first.get(key)):
                _issue(
                    issues,
                    "r2",
                    f"first_read.{key}",
                    "missing_first_read_field",
                    f"first read needs {key}",
                )
        minutes = first.get("minutes_used")
        if not _is_num(minutes) or minutes <= 0:
            _issue(
                issues,
                "r2",
                "first_read.minutes_used",
                "bad_minutes_used",
                "first-read time in minutes is required",
            )
        details = first.get("details")
        if not isinstance(details, list) or len(details) < 3:
            _issue(
                issues,
                "r2",
                "first_read.details",
                "too_few_details",
                "first read needs at least 3 certain details",
            )

    obstacles = card.get("obstacle_map")
    if not isinstance(obstacles, list) or not obstacles:
        _issue(
            issues,
            "r3",
            "obstacle_map",
            "missing_obstacle_map",
            "at least one obstacle row is required",
        )
    else:
        for index, row in enumerate(obstacles):
            where = f"obstacle_map[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues,
                    "r3",
                    where,
                    "not_an_object",
                    "obstacle row must be an object",
                )
                continue
            for key in ("paragraph_or_page", "stuck_at", "action"):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "r3",
                        f"{where}.{key}",
                        "missing_obstacle_field",
                        f"obstacle row needs {key}",
                    )
            if row.get("layer") not in READING_OBSTACLE_LAYERS:
                _issue(
                    issues,
                    "r3",
                    f"{where}.layer",
                    "bad_obstacle_layer",
                    f"layer must be one of {sorted(READING_OBSTACLE_LAYERS)}",
                )
            if row.get("impact") not in IMPACT_TYPES:
                _issue(
                    issues,
                    "r3",
                    f"{where}.impact",
                    "bad_impact",
                    f"impact must be one of {sorted(IMPACT_TYPES)}",
                )

    claims = card.get("claim_map")
    claim_count = 0
    if not isinstance(claims, list) or not claims:
        _issue(
            issues,
            "r4",
            "claim_map",
            "missing_claim_map",
            "at least one claim row is required",
        )
    else:
        for index, row in enumerate(claims):
            where = f"claim_map[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues, "r4", where, "not_an_object", "claim row must be an object"
                )
                continue
            claim_count += 1
            for key in ("paragraph_or_page", "function", "claim", "evidence", "limits"):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "r4",
                        f"{where}.{key}",
                        "missing_claim_field",
                        f"claim row needs {key}",
                    )
    judgement = card.get("judgement")
    if not isinstance(judgement, Mapping):
        _issue(
            issues,
            "r4",
            "judgement",
            "missing_judgement",
            "facts, inferences and own judgements must be separated",
        )
    else:
        for key in (
            "direct_facts",
            "supported_inferences",
            "own_judgements",
            "missing_evidence",
            "what_would_change_judgement",
        ):
            if not _non_empty_str(judgement.get(key)):
                _issue(
                    issues,
                    "r4",
                    f"judgement.{key}",
                    "missing_judgement_field",
                    f"judgement needs {key}",
                )

    is_technical = card.get("is_technical")
    if not isinstance(is_technical, bool):
        _issue(
            issues,
            "r5",
            "is_technical",
            "missing_is_technical",
            "is_technical must be true or false",
        )
    elif is_technical:
        fact_card = card.get("technical_fact_card")
        if not isinstance(fact_card, Mapping):
            _issue(
                issues,
                "r5",
                "technical_fact_card",
                "missing_technical_fact_card",
                "technical material needs its fact card",
            )
        else:
            for key in (
                "goal_and_version",
                "prerequisites",
                "minimal_input",
                "expected_output",
                "actual_output",
                "defaults_or_side_effects",
                "failure_conditions",
                "documented_limits",
                "still_guessed",
                "next_smallest_test",
            ):
                if not _non_empty_str(fact_card.get(key)):
                    _issue(
                        issues,
                        "r5",
                        f"technical_fact_card.{key}",
                        "missing_fact_field",
                        f"technical fact card needs {key}",
                    )

    baseline_date = _parse_date(card.get("date"))
    _check_retests(card.get("retests"), issues, "r6", "retests", baseline_date)
    _check_scores(
        card.get("scores"),
        issues,
        "r6",
        "scores",
        READING_SCORE_ROWS,
        ("day_1", "day_7", "day_14"),
    )
    _check_next_step(card, issues, "r7", "", READING_DECISIONS)
    return _result(issues, claims=claim_count, technical=bool(is_technical))


def example_reading_card() -> dict:
    """A synthetic reading card that passes every G6 reading gate."""
    return {
        "scenario": "work handover",
        "task": "read_technical_doc",
        "material": "supplier API guide, v2.3",
        "source_detail": {
            "author_or_maintainer": "supplier docs team",
            "title": "delivery status API guide",
            "version_or_date": "v2.3, 2026-10-20",
            "accessed_date": "2026-11-02",
            "text_length": "900 words",
        },
        "completion_standard": "run the smallest example against the current version",
        "allowed_aids": ["dictionary after the first read"],
        "boundaries": "no credentials in notes",
        "date": "2026-11-02",
        "first_read": {
            "conditions": "no dictionary, timed",
            "minutes_used": 18,
            "main_idea": "how to query a delivery status",
            "progression": "auth, then query, then errors",
            "details": ["endpoint", "auth header", "error code"],
            "what_author_wants": "the reader to run one query",
            "one_uncertain": "what the rate limit is",
            "action_after": "run the smallest example",
        },
        "obstacle_map": [
            {
                "paragraph_or_page": "page 2",
                "stuck_at": "one error code table",
                "layer": "argument_evidence",
                "impact": "effortful",
                "action": "run the example and compare",
            }
        ],
        "claim_map": [
            {
                "paragraph_or_page": "page 1",
                "function": "states the endpoint",
                "claim": "status queries use GET",
                "evidence": "code block on page 1",
                "limits": "no rate limit stated",
            }
        ],
        "judgement": {
            "direct_facts": "the guide shows a GET endpoint",
            "supported_inferences": "auth is a header, not a query string",
            "own_judgements": "the guide is thin on limits",
            "missing_evidence": "the rate limit value",
            "what_would_change_judgement": "a newer version stating the limit",
        },
        "is_technical": True,
        "technical_fact_card": {
            "goal_and_version": "query one delivery, guide v2.3",
            "prerequisites": "an API key with read scope",
            "minimal_input": "one tracking number",
            "expected_output": "a status object",
            "actual_output": "a status object with delivered false",
            "defaults_or_side_effects": "default page size 20, read-only",
            "failure_conditions": "unknown tracking number returns 404",
            "documented_limits": "no rate limit documented",
            "still_guessed": "the rate limit",
            "next_smallest_test": "query a second tracking number",
        },
        "retests": [
            {
                "date": "2026-11-09",
                "prompts_removed": ["old notes", "dictionary"],
                "changed_conditions": ["material"],
                "output": "main idea and evidence on a parallel guide",
                "evidence_location": "evidence/reading/day-07/retest.md",
            }
        ],
        "scores": {
            "day_1": {
                row: {"score": 1, "evidence": "day-1 attempt"}
                for row in READING_SCORE_ROWS
            },
            "day_7": {
                row: {"score": 2, "evidence": "day-7 retest"}
                for row in READING_SCORE_ROWS
            },
        },
        "decision": "continue_main_material",
        "next_smallest_task": "read one new page and map its claims",
        "next_review_date": "2026-11-16",
        "cannot_conclude": "one card cannot prove technical reading in general",
    }


def verify_speaking_card(card: object) -> dict:
    """Gate one speaking evidence card (G6): three unscripted baselines,
    what the listener actually heard, the understanding cost, interaction
    repairs, and delayed retests. Accent likeness and recognition scores
    are never the evidence; the listener's repeat-back is."""
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "s1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "card must be an object",
                }
            ],
            listeners=0,
            repairs=0,
        )
    _check_task_header(
        card,
        issues,
        "s1",
        "",
        frozenset({"explain", "qa", "repair", "collaborate", "transfer"}),
    )
    if not _non_empty_str(card.get("audience")):
        _issue(
            issues,
            "s1",
            "audience",
            "missing_audience",
            "audience and relationship must be named",
        )

    baselines = card.get("baselines")
    if not isinstance(baselines, Mapping):
        _issue(
            issues,
            "s2",
            "baselines",
            "missing_baselines",
            "three unscripted baselines are required",
        )
    else:
        for key in ("monologue_90_120s", "qa_five_rounds", "interaction_repair"):
            entry = baselines.get(key)
            where = f"baselines.{key}"
            if not isinstance(entry, Mapping):
                _issue(
                    issues,
                    "s2",
                    where,
                    "missing_baseline",
                    f"{key} baseline is required",
                )
                continue
            if not _non_empty_str(entry.get("conditions")):
                _issue(
                    issues,
                    "s2",
                    f"{where}.conditions",
                    "missing_conditions",
                    "baseline needs its conditions",
                )
            if not _non_empty_str(entry.get("recording_location")):
                _issue(
                    issues,
                    "s2",
                    f"{where}.recording_location",
                    "missing_recording_location",
                    "baseline needs its recording location",
                )
            if not _non_empty_str(entry.get("first_break")):
                _issue(
                    issues,
                    "s2",
                    f"{where}.first_break",
                    "missing_first_break",
                    "baseline needs its first break point",
                )
            if not isinstance(entry.get("task_completed"), bool):
                _issue(
                    issues,
                    "s2",
                    f"{where}.task_completed",
                    "bad_task_completed",
                    "baseline task completion must be true or false",
                )
        qa = baselines.get("qa_five_rounds")
        if isinstance(qa, Mapping):
            count = qa.get("unrehearsed_follow_up_count")
            if not _is_int(count) or count < 1:
                _issue(
                    issues,
                    "s2",
                    "baselines.qa_five_rounds.unrehearsed_follow_up_count",
                    "no_unrehearsed_follow_up",
                    "the Q&A needs at least one unrehearsed follow-up question",
                )

    listeners = card.get("listeners")
    listener_count = 0
    if not isinstance(listeners, list) or not listeners:
        _issue(
            issues,
            "s3",
            "listeners",
            "missing_listeners",
            "at least one listener repeat-back is required",
        )
    else:
        for index, listener in enumerate(listeners):
            where = f"listeners[{index}]"
            if not isinstance(listener, Mapping):
                _issue(
                    issues,
                    "s3",
                    where,
                    "not_an_object",
                    "listener entry must be an object",
                )
                continue
            listener_count += 1
            for key in (
                "listener",
                "rephrased_main",
                "rephrased_details",
                "guessed_or_relisten_spots",
                "next_response",
            ):
                if not _non_empty_str(listener.get(key)):
                    _issue(
                        issues,
                        "s3",
                        f"{where}.{key}",
                        "missing_listener_field",
                        f"listener entry needs {key}",
                    )
            cost = listener.get("understanding_cost")
            if cost not in UNDERSTANDING_COSTS:
                _issue(
                    issues,
                    "s3",
                    f"{where}.understanding_cost",
                    "bad_understanding_cost",
                    f"cost must be one of {sorted(UNDERSTANDING_COSTS)}",
                )
            if cost == "meaning_lost" and listener.get("repair_recorded") is not True:
                _issue(
                    issues,
                    "s3",
                    f"{where}.repair_recorded",
                    "meaning_lost_without_repair",
                    "meaning lost needs a recorded repair",
                )

    problems = card.get("top_problems")
    if not isinstance(problems, list) or not 1 <= len(problems) <= 3:
        _issue(
            issues,
            "s4",
            "top_problems",
            "bad_top_problems",
            "one to three top problems are tracked per round",
        )
    else:
        for index, problem in enumerate(problems):
            where = f"top_problems[{index}]"
            if not isinstance(problem, Mapping):
                _issue(
                    issues, "s4", where, "not_an_object", "problem must be an object"
                )
                continue
            for key in ("segment", "listener_may_hear", "intended", "action"):
                if not _non_empty_str(problem.get(key)):
                    _issue(
                        issues,
                        "s4",
                        f"{where}.{key}",
                        "missing_problem_field",
                        f"problem needs {key}",
                    )
            if problem.get("type") not in SPEAKING_PROBLEM_TYPES:
                _issue(
                    issues,
                    "s4",
                    f"{where}.type",
                    "bad_problem_type",
                    f"type must be one of {sorted(SPEAKING_PROBLEM_TYPES)}",
                )
            if problem.get("impact") not in IMPACT_TYPES:
                _issue(
                    issues,
                    "s4",
                    f"{where}.impact",
                    "bad_impact",
                    f"impact must be one of {sorted(IMPACT_TYPES)}",
                )

    repairs = card.get("repairs")
    repair_count = 0
    if not isinstance(repairs, list):
        _issue(
            issues,
            "s5",
            "repairs",
            "missing_repairs",
            "repairs must be a list (empty only with a no-breakpoint statement)",
        )
    elif repairs:
        for index, repair in enumerate(repairs):
            where = f"repairs[{index}]"
            if not isinstance(repair, Mapping):
                _issue(issues, "s5", where, "not_an_object", "repair must be an object")
                continue
            repair_count += 1
            if repair.get("breakpoint") not in (
                "not_heard",
                "unclear_scope",
                "needs_thinking",
                "expression_failed",
                "unstable_consensus",
            ):
                _issue(
                    issues,
                    "s5",
                    f"{where}.breakpoint",
                    "bad_breakpoint",
                    "breakpoint must be a known breakpoint kind",
                )
            for key in (
                "how_noticed",
                "repair_action",
                "listener_response",
                "how_common_ground_confirmed",
            ):
                if not _non_empty_str(repair.get(key)):
                    _issue(
                        issues,
                        "s5",
                        f"{where}.{key}",
                        "missing_repair_field",
                        f"repair needs {key}",
                    )
    elif not _non_empty_str(card.get("no_breakpoint_statement")):
        _issue(
            issues,
            "s5",
            "no_breakpoint_statement",
            "missing_no_breakpoint_statement",
            "a card with no breakpoint must say so explicitly",
        )

    baseline_date = _parse_date(card.get("date"))
    _check_retests(card.get("retests"), issues, "s6", "retests", baseline_date)
    _check_scores(
        card.get("scores"),
        issues,
        "s6",
        "scores",
        SPEAKING_SCORE_ROWS,
        ("day_1", "day_7", "day_14"),
    )
    _check_next_step(card, issues, "s7", "", SPEAKING_DECISIONS)
    return _result(issues, listeners=listener_count, repairs=repair_count)


def example_speaking_card() -> dict:
    """A synthetic speaking card that passes every G6 speaking gate."""
    return {
        "scenario": "work stand-up",
        "task": "explain",
        "material": "launch status, one page of notes",
        "audience": "team lead, familiar with the launch",
        "completion_standard": "the listener can repeat the risk and next step",
        "allowed_aids": ["one outline page", "one re-record"],
        "boundaries": "no customer names in recordings",
        "date": "2026-11-02",
        "baselines": {
            "monologue_90_120s": {
                "conditions": "unscripted, one take",
                "recording_location": "evidence/speaking/day-01/monologue.mp3",
                "first_break": "00:40, looking for a phrase",
                "task_completed": True,
            },
            "qa_five_rounds": {
                "conditions": "unscripted, five rounds",
                "recording_location": "evidence/speaking/day-01/qa.mp3",
                "first_break": "round 2, unrehearsed follow-up",
                "task_completed": True,
                "unrehearsed_follow_up_count": 2,
            },
            "interaction_repair": {
                "conditions": "unscripted, one repair",
                "recording_location": "evidence/speaking/day-01/repair.mp3",
                "first_break": "listener asked for the date again",
                "task_completed": True,
            },
        },
        "listeners": [
            {
                "listener": "team lead",
                "rephrased_main": "launch moves to Friday",
                "rephrased_details": "customs hold, new date Friday",
                "guessed_or_relisten_spots": "one date at 00:40",
                "next_response": "update the launch note",
                "understanding_cost": "effortful_but_understood",
                "repair_recorded": True,
            }
        ],
        "top_problems": [
            {
                "segment": "00:40",
                "listener_may_hear": "we ship it Friday",
                "intended": "we hold it until Friday",
                "type": "chunk",
                "impact": "meaning_change",
                "action": "practise the hold-until chunk",
            }
        ],
        "repairs": [
            {
                "breakpoint": "not_heard",
                "how_noticed": "listener asked for the date again",
                "repair_action": "repeated the date slowly",
                "listener_response": "confirmed Friday",
                "how_common_ground_confirmed": "listener repeated the date back",
            }
        ],
        "retests": [
            {
                "date": "2026-11-09",
                "prompts_removed": ["outline page", "demo audio"],
                "changed_conditions": ["audience"],
                "output": "90-second update to a new listener",
                "evidence_location": "evidence/speaking/day-07/retest.mp3",
            }
        ],
        "scores": {
            "day_1": {
                row: {"score": 1, "evidence": "day-1 attempt"}
                for row in SPEAKING_SCORE_ROWS
            },
            "day_7": {
                row: {"score": 2, "evidence": "day-7 retest"}
                for row in SPEAKING_SCORE_ROWS
            },
        },
        "decision": "continue_same_problem",
        "next_smallest_task": "record one 90-second update for a new listener",
        "next_review_date": "2026-11-16",
        "cannot_conclude": "one card cannot prove speaking under time pressure",
    }


def verify_writing_card(card: object) -> dict:
    """Gate one writing evidence card (G6): an unassisted first draft, a
    fact-and-responsibility ledger, five revisions, reader feedback, an
    async-delivery checklist when the text is handed over async, and
    delayed retests. A polished draft is not evidence; the first draft,
    the ledger and the parallel text are."""
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "w1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "card must be an object",
                }
            ],
            ledger_rows=0,
            revisions=0,
        )
    _check_task_header(
        card,
        issues,
        "w1",
        "",
        frozenset(
            {
                "explain",
                "request",
                "status_update",
                "decide",
                "narrate",
                "reflect",
                "handover",
            }
        ),
    )
    if not _non_empty_str(card.get("audience")):
        _issue(
            issues,
            "w1",
            "audience",
            "missing_audience",
            "audience and relationship must be named",
        )
    if not _non_empty_str(card.get("final_responsible_person")):
        _issue(
            issues,
            "w1",
            "final_responsible_person",
            "missing_final_responsible_person",
            "one person owns the delivered text",
        )

    draft = card.get("first_draft")
    if not isinstance(draft, Mapping):
        _issue(
            issues,
            "w2",
            "first_draft",
            "missing_first_draft",
            "the unassisted first draft must be saved",
        )
    else:
        if not _non_empty_str(draft.get("draft_location")):
            _issue(
                issues,
                "w2",
                "first_draft.draft_location",
                "missing_draft_location",
                "first draft needs its location",
            )
        if draft.get("ai_generated_main_text") is True:
            _issue(
                issues,
                "w2",
                "first_draft.ai_generated_main_text",
                "first_draft_not_independent",
                "the first draft must be the learner's own, not AI-generated",
            )
        for key in (
            "one_sentence_to_remember",
            "least_certain_fact",
            "likely_gap",
            "expected_reader_action",
        ):
            if not _non_empty_str(draft.get(key)):
                _issue(
                    issues,
                    "w2",
                    f"first_draft.{key}",
                    "missing_draft_field",
                    f"first draft needs {key}",
                )
        words = draft.get("word_count")
        if not _is_int(words) or words <= 0:
            _issue(
                issues,
                "w2",
                "first_draft.word_count",
                "bad_word_count",
                "first-draft word count is required",
            )

    ledger = card.get("fact_ledger")
    ledger_rows = 0
    if not isinstance(ledger, list) or not ledger:
        _issue(
            issues,
            "w3",
            "fact_ledger",
            "missing_fact_ledger",
            "the fact-and-responsibility ledger is required",
        )
    else:
        for index, row in enumerate(ledger):
            where = f"fact_ledger[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues, "w3", where, "not_an_object", "ledger row must be an object"
                )
                continue
            ledger_rows += 1
            if not _non_empty_str(row.get("claim")):
                _issue(
                    issues,
                    "w3",
                    f"{where}.claim",
                    "missing_claim",
                    "ledger row needs its claim",
                )
            claim_type = row.get("claim_type")
            if claim_type not in WRITING_CLAIM_TYPES:
                _issue(
                    issues,
                    "w3",
                    f"{where}.claim_type",
                    "bad_claim_type",
                    f"claim type must be one of {sorted(WRITING_CLAIM_TYPES)}",
                )
            if claim_type in ("fact", "number", "quote"):
                if not _non_empty_str(row.get("source")):
                    _issue(
                        issues,
                        "w3",
                        f"{where}.source",
                        "fact_without_source",
                        "a fact, number or quote needs its source",
                    )
                if _parse_date(row.get("check_date")) is None:
                    _issue(
                        issues,
                        "w3",
                        f"{where}.check_date",
                        "bad_check_date",
                        "a fact, number or quote needs its check date",
                    )
            confidence = row.get("confidence")
            if not _is_int(confidence) or confidence < 0 or confidence > 2:
                _issue(
                    issues,
                    "w3",
                    f"{where}.confidence",
                    "bad_confidence",
                    "confidence must be an integer from 0 to 2",
                )
            if not isinstance(row.get("can_publish"), bool):
                _issue(
                    issues,
                    "w3",
                    f"{where}.can_publish",
                    "bad_can_publish",
                    "can_publish must be true or false",
                )
            if not _non_empty_str(row.get("what_would_change_it")):
                _issue(
                    issues,
                    "w3",
                    f"{where}.what_would_change_it",
                    "missing_what_would_change_it",
                    "each claim needs what would change it",
                )
    if not isinstance(card.get("unverifiable_parts"), list):
        _issue(
            issues,
            "w3",
            "unverifiable_parts",
            "missing_unverifiable_parts",
            "unverifiable parts must be listed (empty when none)",
        )
    if not isinstance(card.get("needs_permission_third_party"), list):
        _issue(
            issues,
            "w3",
            "needs_permission_third_party",
            "missing_needs_permission",
            "third-party content needing permission must be listed",
        )

    skeleton = card.get("skeleton")
    if not isinstance(skeleton, Mapping):
        _issue(
            issues,
            "w4",
            "skeleton",
            "missing_skeleton",
            "the document skeleton is required",
        )
    else:
        for key in (
            "reader_problem",
            "direct_answer",
            "basis_1",
            "basis_2",
            "example_or_minimal_fact",
            "limits_or_unknown",
            "reader_next_step",
        ):
            if not _non_empty_str(skeleton.get(key)):
                _issue(
                    issues,
                    "w4",
                    f"skeleton.{key}",
                    "missing_skeleton_field",
                    f"skeleton needs {key}",
                )

    translation = card.get("translation_checks")
    if card.get("no_translation_used") is not True:
        if not isinstance(translation, list):
            _issue(
                issues,
                "w5",
                "translation_checks",
                "missing_translation_checks",
                "translation checks must be a list",
            )
        elif translation:
            for index, row in enumerate(translation):
                where = f"translation_checks[{index}]"
                if not isinstance(row, Mapping):
                    _issue(
                        issues,
                        "w5",
                        where,
                        "not_an_object",
                        "translation row must be an object",
                    )
                    continue
                for key in (
                    "intended",
                    "first_draft_en",
                    "tool_candidate",
                    "final_decision",
                    "reason",
                ):
                    if not _non_empty_str(row.get(key)):
                        _issue(
                            issues,
                            "w5",
                            f"{where}.{key}",
                            "missing_translation_field",
                            f"translation row needs {key}",
                        )

    revisions = card.get("revisions")
    revision_count = 0
    if not isinstance(revisions, list):
        _issue(
            issues, "w6", "revisions", "missing_revisions", "revisions must be a list"
        )
    else:
        rounds = [r.get("round") for r in revisions if isinstance(r, Mapping)]
        for kind in (
            "task_and_fact",
            "structure_and_evidence",
            "sentence_and_meaning",
            "register_and_voice",
            "delivery_and_boundary",
        ):
            if kind not in rounds:
                _issue(
                    issues,
                    "w6",
                    "revisions",
                    "missing_revision_round",
                    f"revision round {kind} is required",
                )
        for index, revision in enumerate(revisions):
            where = f"revisions[{index}]"
            if not isinstance(revision, Mapping):
                _issue(
                    issues, "w6", where, "not_an_object", "revision must be an object"
                )
                continue
            revision_count += 1
            for key in ("main_problem", "before", "after", "why_it_changes_result"):
                if not _non_empty_str(revision.get(key)):
                    _issue(
                        issues,
                        "w6",
                        f"{where}.{key}",
                        "missing_revision_field",
                        f"revision needs {key}",
                    )

    feedback = card.get("feedback")
    if not isinstance(feedback, Mapping):
        _issue(
            issues, "w7", "feedback", "missing_feedback", "reader feedback is required"
        )
    else:
        rephrase = feedback.get("reader_rephrase")
        if not isinstance(rephrase, Mapping):
            _issue(
                issues,
                "w7",
                "feedback.reader_rephrase",
                "missing_reader_rephrase",
                "the reader must repeat back first, before notes",
            )
        else:
            for key in ("main", "basis_and_limits", "next_step", "guessed_spots"):
                if not _non_empty_str(rephrase.get(key)):
                    _issue(
                        issues,
                        "w7",
                        f"feedback.reader_rephrase.{key}",
                        "missing_rephrase_field",
                        f"reader rephrase needs {key}",
                    )
        rows = feedback.get("rows")
        if not isinstance(rows, list):
            _issue(
                issues,
                "w7",
                "feedback.rows",
                "missing_feedback_rows",
                "feedback rows must be a list",
            )
        elif rows:
            for index, row in enumerate(rows):
                where = f"feedback.rows[{index}]"
                if not isinstance(row, Mapping):
                    _issue(
                        issues,
                        "w7",
                        where,
                        "not_an_object",
                        "feedback row must be an object",
                    )
                    continue
                if not _non_empty_str(row.get("feedback")):
                    _issue(
                        issues,
                        "w7",
                        f"{where}.feedback",
                        "missing_feedback_text",
                        "feedback row needs its text",
                    )
                if row.get("decision") not in ("adopt", "partial", "reject", "defer"):
                    _issue(
                        issues,
                        "w7",
                        f"{where}.decision",
                        "bad_feedback_decision",
                        "feedback decision must be adopt, partial, reject or defer",
                    )
                if not isinstance(row.get("enters_parallel_text"), bool):
                    _issue(
                        issues,
                        "w7",
                        f"{where}.enters_parallel_text",
                        "bad_enters_parallel_text",
                        "each feedback row must say whether it enters a parallel text",
                    )

    if card.get("async_delivery") is True:
        checklist = card.get("async_checklist")
        if not isinstance(checklist, Mapping):
            _issue(
                issues,
                "w9",
                "async_checklist",
                "missing_async_checklist",
                "async delivery needs its checklist",
            )
        else:
            for item in ASYNC_CHECKLIST_ITEMS:
                if not _non_empty_str(checklist.get(item)):
                    _issue(
                        issues,
                        "w9",
                        f"async_checklist.{item}",
                        "missing_async_item",
                        f"async checklist needs {item}",
                    )
    elif card.get("async_delivery") is not False:
        _issue(
            issues,
            "w9",
            "async_delivery",
            "missing_async_delivery",
            "async_delivery must be true or false",
        )

    baseline_date = _parse_date(card.get("date"))
    _check_retests(card.get("retests"), issues, "w10", "retests", baseline_date)
    _check_scores(
        card.get("scores"),
        issues,
        "w10",
        "scores",
        WRITING_SCORE_ROWS,
        ("day_1", "day_7", "day_14"),
    )
    authorship = card.get("authorship_decision")
    if authorship not in AUTHORSHIP_DECISIONS:
        _issue(
            issues,
            "w11",
            "authorship_decision",
            "bad_authorship_decision",
            f"authorship decision must be one of {sorted(AUTHORSHIP_DECISIONS)}",
        )
    elif authorship == "willing_to_sign" and isinstance(ledger, list):
        for index, row in enumerate(ledger):
            if not isinstance(row, Mapping):
                continue
            if row.get("claim_type") in ("fact", "number", "quote"):
                if not _non_empty_str(row.get("source")):
                    _issue(
                        issues,
                        "w11",
                        f"fact_ledger[{index}].source",
                        "signed_with_unverified_fact",
                        "a signed text may not carry a fact without a source",
                    )
                confidence = row.get("confidence")
                if not _is_int(confidence) or confidence < 1:
                    _issue(
                        issues,
                        "w11",
                        f"fact_ledger[{index}].confidence",
                        "signed_with_unverified_fact",
                        "a signed text needs confidence of at least 1 per fact",
                    )
    _check_next_step(card, issues, "w12", "", WRITING_DECISIONS)
    return _result(issues, ledger_rows=ledger_rows, revisions=revision_count)


def example_writing_card() -> dict:
    """A synthetic writing card that passes every G6 writing gate."""
    return {
        "scenario": "work handover",
        "task": "status_update",
        "material": "launch status notes",
        "audience": "team lead, reads async",
        "completion_standard": "the reader can continue without a meeting",
        "allowed_aids": ["dictionary after the first draft"],
        "boundaries": "no customer data",
        "final_responsible_person": "the learner",
        "date": "2026-11-02",
        "first_draft": {
            "draft_location": "evidence/writing/day-01/first.md",
            "ai_generated_main_text": False,
            "minutes_used": 20,
            "word_count": 210,
            "one_sentence_to_remember": "launch moves to Friday",
            "least_certain_fact": "the customs release time",
            "likely_gap": "the rollback plan is thin",
            "expected_reader_action": "update the launch note",
        },
        "fact_ledger": [
            {
                "claim": "launch moves to Friday",
                "claim_type": "fact",
                "source": "supplier notice, 2026-11-02",
                "check_date": "2026-11-02",
                "confidence": 2,
                "can_publish": True,
                "what_would_change_it": "a new supplier notice",
            },
            {
                "claim": "the delay costs one day",
                "claim_type": "inference",
                "source": "",
                "check_date": "",
                "confidence": 1,
                "can_publish": True,
                "what_would_change_it": "a confirmed new date",
            },
        ],
        "unverifiable_parts": ["the customs release time"],
        "needs_permission_third_party": [],
        "skeleton": {
            "reader_problem": "the launch date is unclear",
            "direct_answer": "launch moves to Friday",
            "basis_1": "supplier notice",
            "basis_2": "customs hold confirmed",
            "example_or_minimal_fact": "new date Friday",
            "limits_or_unknown": "release time unknown",
            "reader_next_step": "update the launch note",
        },
        "no_translation_used": True,
        "translation_checks": [],
        "revisions": [
            {
                "round": "task_and_fact",
                "main_problem": "date was unclear",
                "before": "launch soon",
                "after": "launch Friday",
                "why_it_changes_result": "the reader can plan",
            },
            {
                "round": "structure_and_evidence",
                "main_problem": "request buried",
                "before": "request in paragraph 3",
                "after": "request up front",
                "why_it_changes_result": "the reader acts faster",
            },
            {
                "round": "sentence_and_meaning",
                "main_problem": "one ambiguous sentence",
                "before": "we will ship it",
                "after": "we will hold it until Friday",
                "why_it_changes_result": "no wrong shipment",
            },
            {
                "round": "register_and_voice",
                "main_problem": "too casual for a customer",
                "before": "hey, quick note",
                "after": "status update",
                "why_it_changes_result": "fits the relationship",
            },
            {
                "round": "delivery_and_boundary",
                "main_problem": "no rollback stated",
                "before": "no rollback",
                "after": "rollback: keep the old version live",
                "why_it_changes_result": "the reader can recover",
            },
        ],
        "feedback": {
            "reader_rephrase": {
                "main": "launch moves to Friday",
                "basis_and_limits": "supplier notice; release time unknown",
                "next_step": "update the launch note",
                "guessed_spots": "none",
            },
            "rows": [
                {
                    "feedback": "move the request up front",
                    "source": "team lead",
                    "category": "structure",
                    "decision": "adopt",
                    "reason": "the reader acts faster",
                    "enters_parallel_text": True,
                }
            ],
        },
        "async_delivery": True,
        "async_checklist": {
            "one_line_conclusion": "launch moves to Friday",
            "done_with_evidence": "notice linked",
            "risks_blockers_unknowns": "release time unknown",
            "who_decides_what_by_when": "lead confirms by Thursday",
            "next_step_owner_checkpoint": "learner updates note by Thursday",
            "no_response_handling": "ping once, then call",
            "failure_stop_rollback": "keep the old version live",
            "links_attachments_permissions": "notice link, read access",
        },
        "retests": [
            {
                "date": "2026-11-09",
                "prompts_removed": ["old draft", "feedback notes"],
                "changed_conditions": ["topic"],
                "output": "parallel status update on a new topic",
                "evidence_location": "evidence/writing/day-07/retest.md",
            }
        ],
        "scores": {
            "day_1": {
                row: {"score": 1, "evidence": "day-1 attempt"}
                for row in WRITING_SCORE_ROWS
            },
            "day_7": {
                row: {"score": 2, "evidence": "day-7 retest"}
                for row in WRITING_SCORE_ROWS
            },
        },
        "authorship_decision": "willing_to_sign",
        "decision": "parallel_text",
        "next_smallest_task": "write one parallel status update",
        "next_review_date": "2026-11-16",
        "cannot_conclude": "one card cannot prove writing under a deadline",
    }


# ── G7 · 90-day cycle + rhythm ledger ─────────────────────────────────────


def verify_ninety_day_cycle(cycle: object) -> dict:
    """Gate one 90-day cycle (G7). Fail-closed.

    Three phases with entry-evidence gates, one main question per week,
    and an interruption-recovery protocol that shrinks the task instead of
    repaying missed work late at night. This is an adult self-study cycle
    in student wording, aligned to FSRS / BKT scheduling; it is not a K12
    syllabus cycle and a record claiming to be one fails.
    """
    issues: list = []
    if not isinstance(cycle, Mapping):
        return _result(
            [
                {
                    "gate": "c1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "cycle must be an object",
                }
            ],
            current_phase=None,
            weeks_completed=0,
        )
    kind = cycle.get("cycle_kind")
    if kind == "k12_syllabus":
        _issue(
            issues,
            "c1",
            "cycle_kind",
            "not_a_syllabus_cycle",
            "this is an adult self-study cycle, not a K12 syllabus cycle",
        )
    elif kind not in CYCLE_KINDS:
        _issue(
            issues,
            "c1",
            "cycle_kind",
            "bad_cycle_kind",
            f"cycle kind must be one of {list(CYCLE_KINDS)}",
        )
    start = _parse_date(cycle.get("start_date"))
    end = _parse_date(cycle.get("end_date"))
    if start is None or end is None:
        _issue(
            issues,
            "c1",
            "start_date",
            "bad_dates",
            "start and end dates must be YYYY-MM-DD",
        )
    elif (end - start).days != CYCLE_LENGTH_DAYS:
        _issue(
            issues,
            "c1",
            "end_date",
            "bad_cycle_length",
            "a 90-day cycle runs day 1 to day 90, an 89-day span",
        )
    if not _non_empty_str(cycle.get("scenario")):
        _issue(
            issues,
            "c1",
            "scenario",
            "missing_scenario",
            "scenario must be a non-empty string",
        )
    if not _non_empty_str(cycle.get("delivery")):
        _issue(
            issues,
            "c1",
            "delivery",
            "missing_delivery",
            "the 90-day delivery must be named",
        )
    if not _non_empty_str(cycle.get("completion_standard")):
        _issue(
            issues,
            "c1",
            "completion_standard",
            "missing_completion_standard",
            "completion standard must be a non-empty string",
        )
    evidences = cycle.get("three_core_evidences")
    if (
        not isinstance(evidences, list)
        or len(evidences) != 3
        or not all(_non_empty_str(x) for x in evidences)
    ):
        _issue(
            issues,
            "c1",
            "three_core_evidences",
            "bad_three_core_evidences",
            "exactly three core evidences judge the cycle",
        )
    if not _non_empty_str(cycle.get("weekly_time_and_boundaries")):
        _issue(
            issues,
            "c1",
            "weekly_time_and_boundaries",
            "missing_weekly_time_and_boundaries",
            "weekly time and boundaries must be stated",
        )
    if not _non_empty_str(cycle.get("must_reduce_or_pause")):
        _issue(
            issues,
            "c1",
            "must_reduce_or_pause",
            "missing_must_reduce_or_pause",
            "a plan without a cost is a wish list: name what is reduced",
        )

    baseline = cycle.get("day_1_baseline")
    if not isinstance(baseline, Mapping):
        _issue(
            issues,
            "c2",
            "day_1_baseline",
            "missing_day_1_baseline",
            "the day-1 baseline is required",
        )
    else:
        for key in (
            "can_do_independently",
            "where_used",
            "materials_tools_companions",
            "sleep_energy_boundaries",
            "unaided_sample_location",
        ):
            if not _non_empty_str(baseline.get(key)):
                _issue(
                    issues,
                    "c2",
                    f"day_1_baseline.{key}",
                    "missing_baseline_field",
                    f"day-1 baseline needs {key}",
                )

    phases = cycle.get("phases")
    current_phase = cycle.get("current_phase")
    if current_phase not in CYCLE_PHASE_RANGES:
        _issue(
            issues,
            "c3",
            "current_phase",
            "bad_current_phase",
            f"current phase must be one of {sorted(CYCLE_PHASE_RANGES)}",
        )
    if not isinstance(phases, Mapping):
        _issue(
            issues,
            "c3",
            "phases",
            "missing_phases",
            "phases must hold calibration, stacking and delivery",
        )
        phases = {}
    for name, (low, high) in CYCLE_PHASE_RANGES.items():
        entry = phases.get(name)
        if not isinstance(entry, Mapping):
            _issue(
                issues,
                "c3",
                f"phases.{name}",
                "missing_phase",
                f"{name} phase is required",
            )
            continue
        if entry.get("start_day") != low or entry.get("end_day") != high:
            _issue(
                issues,
                "c3",
                f"phases.{name}",
                "bad_phase_range",
                f"{name} runs days {low}-{high}",
            )
        evidence = entry.get("entry_evidence")
        if not isinstance(evidence, Mapping):
            _issue(
                issues,
                "c3",
                f"phases.{name}.entry_evidence",
                "missing_entry_evidence",
                f"{name} needs its entry evidence",
            )
            continue
        if name == "calibration":
            if not _non_empty_str(evidence.get("baseline_location")):
                _issue(
                    issues,
                    "c3",
                    "phases.calibration.entry_evidence.baseline_location",
                    "missing_baseline_location",
                    "calibration needs one baseline sample",
                )
            categories = evidence.get("error_categories")
            if (
                not isinstance(categories, list)
                or len(categories) < 3
                or not all(_non_empty_str(x) for x in categories)
            ):
                _issue(
                    issues,
                    "c3",
                    "phases.calibration.entry_evidence.error_categories",
                    "too_few_error_categories",
                    "calibration needs three error categories",
                )
            if not _non_empty_str(evidence.get("stable_slot")):
                _issue(
                    issues,
                    "c3",
                    "phases.calibration.entry_evidence.stable_slot",
                    "missing_stable_slot",
                    "calibration needs one stable time slot",
                )
        elif name == "stacking":
            if current_phase in ("stacking", "delivery"):
                outputs = evidence.get("comparable_outputs")
                if (
                    not isinstance(outputs, list)
                    or len(outputs) < 4
                    or not all(_non_empty_str(x) for x in outputs)
                ):
                    _issue(
                        issues,
                        "c3",
                        "phases.stacking.entry_evidence.comparable_outputs",
                        "too_few_comparable_outputs",
                        "stacking needs at least four comparable outputs",
                    )
                if not _non_empty_str(evidence.get("external_feedback")):
                    _issue(
                        issues,
                        "c3",
                        "phases.stacking.entry_evidence.external_feedback",
                        "missing_external_feedback",
                        "stacking needs one external feedback",
                    )
        elif name == "delivery":
            if current_phase == "delivery":
                locations = [
                    evidence.get("independent_version_location"),
                    evidence.get("revised_version_location"),
                    evidence.get("real_delivery_version_location"),
                ]
                if not all(_non_empty_str(x) for x in locations):
                    _issue(
                        issues,
                        "c3",
                        "phases.delivery.entry_evidence",
                        "missing_delivery_versions",
                        "delivery needs independent, revised and real-delivery versions",
                    )
                elif len(set(locations)) != 3:
                    _issue(
                        issues,
                        "c3",
                        "phases.delivery.entry_evidence",
                        "delivery_versions_not_distinct",
                        "the three delivery versions must be three different records",
                    )

    weeks = cycle.get("weeks")
    weeks_completed = 0
    if not isinstance(weeks, list) or len(weeks) != 12:
        _issue(
            issues,
            "c4",
            "weeks",
            "bad_weeks",
            "the cycle holds twelve weeks, one main question each",
        )
    else:
        seen = set()
        for index, week in enumerate(weeks):
            where = f"weeks[{index}]"
            if not isinstance(week, Mapping):
                _issue(issues, "c4", where, "not_an_object", "week must be an object")
                continue
            number = week.get("week")
            if not _is_int(number) or number < 1 or number > 12:
                _issue(
                    issues,
                    "c4",
                    f"{where}.week",
                    "bad_week_number",
                    "week number must be 1 to 12",
                )
            elif number in seen:
                _issue(
                    issues,
                    "c4",
                    f"{where}.week",
                    "duplicate_week",
                    "each week appears once",
                )
            else:
                seen.add(number)
            question = week.get("main_question")
            if not _non_empty_str(question):
                _issue(
                    issues,
                    "c4",
                    f"{where}.main_question",
                    "missing_main_question",
                    "each week answers exactly one main question",
                )
            elif isinstance(question, list):
                _issue(
                    issues,
                    "c4",
                    f"{where}.main_question",
                    "too_many_main_questions",
                    "one week holds one main question, not a list",
                )
            if week.get("completed") is True:
                weeks_completed += 1
                for key in ("input_evidence", "output_evidence"):
                    if not _non_empty_str(week.get(key)):
                        _issue(
                            issues,
                            "c4",
                            f"{where}.{key}",
                            "missing_week_evidence",
                            f"a completed week needs its {key}",
                        )
                if not _non_empty_str(week.get("feedback_or_transfer")):
                    _issue(
                        issues,
                        "c4",
                        f"{where}.feedback_or_transfer",
                        "missing_feedback_or_transfer",
                        "a completed week needs its feedback or transfer",
                    )

    interruptions = cycle.get("interruptions")
    if interruptions is not None:
        if not isinstance(interruptions, list):
            _issue(
                issues,
                "c5",
                "interruptions",
                "bad_interruptions",
                "interruptions must be a list",
            )
        else:
            for index, entry in enumerate(interruptions):
                _check_interruption(entry, issues, "c5", f"interruptions[{index}]")

    schedule = cycle.get("review_schedule")
    if schedule not in REVIEW_SCHEDULES:
        _issue(
            issues,
            "c6",
            "review_schedule",
            "bad_review_schedule",
            f"review schedule must be one of {list(REVIEW_SCHEDULES)}",
        )
    elif schedule == "fsrs" and not _non_empty_str(cycle.get("fsrs_deck")):
        _issue(
            issues,
            "c6",
            "fsrs_deck",
            "missing_fsrs_deck",
            "an FSRS schedule needs its deck",
        )
    elif schedule == "bkt" and not _non_empty_str(cycle.get("bkt_skill_id")):
        _issue(
            issues,
            "c6",
            "bkt_skill_id",
            "missing_bkt_skill_id",
            "a BKT schedule needs the skill it tracks",
        )

    if cycle.get("completed") is True:
        review = cycle.get("day_90_review")
        if not isinstance(review, Mapping):
            _issue(
                issues,
                "c7",
                "day_90_review",
                "missing_day_90_review",
                "a completed cycle needs its day-90 review",
            )
        else:
            for key in (
                "final_delivery",
                "changed_vs_baseline",
                "recurring_errors",
                "real_reader_or_user_feedback",
                "unsustainable_cost",
                "keep_one_habit",
                "stop_one_entry",
            ):
                if not _non_empty_str(review.get(key)):
                    _issue(
                        issues,
                        "c7",
                        f"day_90_review.{key}",
                        "missing_review_field",
                        f"day-90 review needs {key}",
                    )

    return _result(
        issues,
        current_phase=current_phase,
        weeks_completed=weeks_completed,
        cycle_scope_note=CYCLE_SCOPE_NOTE,
    )


def example_ninety_day_cycle() -> dict:
    """A synthetic 90-day cycle that passes every G7 cycle gate."""
    weeks = []
    for number in range(1, 13):
        week = {
            "week": number,
            "main_question": f"Can I explain the launch delay unscripted in week {number}?",
            "input_evidence": "",
            "output_evidence": "",
            "feedback_or_transfer": "",
            "completed": False,
        }
        if number == 1:
            week.update(
                {
                    "input_evidence": "evidence/cycle/week-01/input.md",
                    "output_evidence": "evidence/cycle/week-01/output.mp3",
                    "feedback_or_transfer": "team lead: date was clear",
                    "completed": True,
                }
            )
        weeks.append(week)
    return {
        "cycle_kind": "student_self_study",
        "scenario": "work English for launch updates",
        "delivery": "a 10-minute launch demo in English",
        "completion_standard": "the audience can repeat the risk and next step",
        "three_core_evidences": [
            "week-1 baseline recording",
            "week-8 revised demo",
            "week-12 real delivery recording",
        ],
        "weekly_time_and_boundaries": "four 45-minute slots, no work after 23:00",
        "must_reduce_or_pause": "pause the second course for 90 days",
        "start_date": "2026-11-02",
        "end_date": "2027-01-30",
        "day_1_baseline": {
            "can_do_independently": "a 2-minute unscripted update",
            "where_used": "weekly team stand-up",
            "materials_tools_companions": "one textbook, one practice partner",
            "sleep_energy_boundaries": "sleep before 23:00, no practice when ill",
            "unaided_sample_location": "evidence/cycle/day-01/baseline.mp3",
        },
        "current_phase": "calibration",
        "phases": {
            "calibration": {
                "start_day": 1,
                "end_day": 14,
                "entry_evidence": {
                    "baseline_location": "evidence/cycle/day-01/baseline.mp3",
                    "error_categories": ["chunks", "sound", "organisation"],
                    "stable_slot": "Mon/Wed/Fri/Sun 20:00",
                },
            },
            "stacking": {
                "start_day": 15,
                "end_day": 56,
                "entry_evidence": {},
            },
            "delivery": {
                "start_day": 57,
                "end_day": 90,
                "entry_evidence": {},
            },
        },
        "weeks": weeks,
        "interruptions": [
            {
                "facts": "no practice for 3 days",
                "resistance": "time",
                "shrunk_fraction": 1 / 3,
                "tiny_output_within_24h": "one 90-second recording",
                "no_late_night_makeup": True,
                "recheck_date": "2026-11-10",
            }
        ],
        "review_schedule": "fsrs",
        "fsrs_deck": "launch-english",
        "completed": False,
    }


def verify_weekly_scorecard(card: object) -> dict:
    """Gate one weekly five-item binary scorecard (G7).

    Five yes/no items, no vague "feels fine": two active outputs, one
    specific feedback, one error turned into practice, one showable
    result, and protected space for sleep, exercise and relationships.
    """
    issues: list = []
    if not isinstance(card, Mapping):
        return _result(
            [
                {
                    "gate": "w1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "scorecard must be an object",
                }
            ],
            score=0,
            items={},
        )
    week = card.get("week")
    if not _is_int(week) or week < 1 or week > 12:
        _issue(issues, "w1", "week", "bad_week", "week must be 1 to 12")
    if not _non_empty_str(card.get("main_question")):
        _issue(
            issues,
            "w1",
            "main_question",
            "missing_main_question",
            "the week answers exactly one main question",
        )
    items: dict = {}
    score = 0
    for item in WEEKLY_SCORECARD_ITEMS:
        value = card.get(item)
        if not isinstance(value, bool):
            _issue(
                issues,
                "w2",
                item,
                "scorecard_item_missing",
                f"{item} must be true or false, not a feeling",
            )
        else:
            items[item] = value
            if value:
                score += 1
    return _result(issues, score=score, items=items)


def example_weekly_scorecard() -> dict:
    """A synthetic weekly scorecard that passes every G7 scorecard gate."""
    return {
        "week": 3,
        "main_question": "Can I explain the launch risk without notes?",
        "two_active_outputs": True,
        "one_specific_feedback": True,
        "one_error_turned_practice": True,
        "one_showable_result": False,
        "space_for_sleep_exercise_relationships": True,
    }


def verify_rhythm_ledger(week: object) -> dict:
    """Gate one weekly rhythm-ledger page (G7): one main question, three
    capacity versions of the same direction (full, compressed, recovery),
    repetition with an echo, one effective feedback, and one weekly
    decision. A recovery day is not a failure; skipping the ledger's
    stop conditions is."""
    issues: list = []
    if not isinstance(week, Mapping):
        return _result(
            [
                {
                    "gate": "r1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "ledger page must be an object",
                }
            ],
            week=None,
        )
    number = week.get("week")
    if not _is_int(number) or number < 1 or number > 12:
        _issue(issues, "r1", "week", "bad_week", "week must be 1 to 12")
    if not _non_empty_str(week.get("date_range")):
        _issue(
            issues,
            "r1",
            "date_range",
            "missing_date_range",
            "date range must be a non-empty string",
        )
    if not _non_empty_str(week.get("main_question")):
        _issue(
            issues,
            "r1",
            "main_question",
            "missing_main_question",
            "the week answers exactly one main question",
        )
    if not _non_empty_str(week.get("completion_standard")):
        _issue(
            issues,
            "r1",
            "completion_standard",
            "missing_completion_standard",
            "completion standard must be a non-empty string",
        )

    capacities = week.get("capacity_versions")
    if not isinstance(capacities, Mapping):
        _issue(
            issues,
            "r2",
            "capacity_versions",
            "missing_capacity_versions",
            "three capacity versions are required",
        )
    else:
        for name in ("full_day", "compressed_day", "recovery_day"):
            version = capacities.get(name)
            if not isinstance(version, Mapping):
                _issue(
                    issues,
                    "r2",
                    f"capacity_versions.{name}",
                    "missing_capacity_version",
                    f"{name} version is required",
                )
                continue
            for key in (
                "when",
                "minimal_action",
                "evidence_to_leave",
                "stop_or_downgrade_condition",
            ):
                if not _non_empty_str(version.get(key)):
                    _issue(
                        issues,
                        "r2",
                        f"capacity_versions.{name}.{key}",
                        "missing_capacity_field",
                        f"{name} version needs {key}",
                    )

    repetitions = week.get("repetitions")
    if not isinstance(repetitions, list) or not repetitions:
        _issue(
            issues,
            "r3",
            "repetitions",
            "missing_repetitions",
            "at least one repetition row is required",
        )
    else:
        for index, row in enumerate(repetitions):
            where = f"repetitions[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues, "r3", where, "not_an_object", "repetition must be an object"
                )
                continue
            for key in (
                "date",
                "action",
                "recall_or_variant_or_output_or_feedback",
                "new_information",
                "next_variable_to_change",
            ):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "r3",
                        f"{where}.{key}",
                        "missing_repetition_field",
                        f"repetition needs {key}",
                    )
            if _parse_date(row.get("date")) is None:
                _issue(
                    issues,
                    "r3",
                    f"{where}.date",
                    "bad_date",
                    "repetition date must be YYYY-MM-DD",
                )
        stale = week.get("consecutive_repeats_without_new_info")
        if stale is not None:
            if not _is_int(stale) or stale < 0:
                _issue(
                    issues,
                    "r3",
                    "consecutive_repeats_without_new_info",
                    "bad_stale_count",
                    "stale repetition count must be a non-negative integer",
                )
            elif stale >= 4 and week.get("variable_changed") is not True:
                _issue(
                    issues,
                    "r3",
                    "variable_changed",
                    "repetition_without_new_information",
                    "four repeats without new information need a changed variable",
                )

    feedback = week.get("effective_feedback")
    if not isinstance(feedback, Mapping):
        _issue(
            issues,
            "r4",
            "effective_feedback",
            "missing_effective_feedback",
            "one effective feedback is required",
        )
    else:
        for key in (
            "from_whom_or_what_result",
            "observation",
            "impact",
            "next_adjustment_one_variable",
            "evidence_location",
        ):
            if not _non_empty_str(feedback.get(key)):
                _issue(
                    issues,
                    "r4",
                    f"effective_feedback.{key}",
                    "missing_feedback_field",
                    f"effective feedback needs {key}",
                )

    if week.get("interrupted") is True:
        _check_interruption(week.get("interruption"), issues, "r5", "interruption")

    decision = week.get("weekly_decision")
    if not isinstance(decision, Mapping):
        _issue(
            issues,
            "r6",
            "weekly_decision",
            "missing_weekly_decision",
            "the week ends with one decision",
        )
    else:
        for key in (
            "keep_one_design",
            "delete_one_requirement_or_entry",
            "change_one_condition_next_week",
            "stop_tracking_one_number",
            "next_review_date",
            "first_step_on_reopen",
        ):
            if not _non_empty_str(decision.get(key)):
                _issue(
                    issues,
                    "r6",
                    f"weekly_decision.{key}",
                    "missing_decision_field",
                    f"weekly decision needs {key}",
                )
        if _parse_date(decision.get("next_review_date")) is None:
            _issue(
                issues,
                "r6",
                "weekly_decision.next_review_date",
                "bad_next_review_date",
                "next review date must be YYYY-MM-DD",
            )

    handover = week.get("evidence_locations")
    if not isinstance(handover, Mapping):
        _issue(
            issues,
            "r7",
            "evidence_locations",
            "missing_evidence_locations",
            "evidence locations are required",
        )
    else:
        for key in (
            "first_version_location",
            "revised_version_location",
            "feedback_or_retest_location",
            "next_task_owner_and_when",
        ):
            if not _non_empty_str(handover.get(key)):
                _issue(
                    issues,
                    "r7",
                    f"evidence_locations.{key}",
                    "missing_evidence_location",
                    f"evidence locations need {key}",
                )

    return _result(issues, week=number)


def example_rhythm_ledger() -> dict:
    """A synthetic rhythm-ledger page that passes every G7 ledger gate."""
    return {
        "week": 3,
        "date_range": "2026-11-16 to 2026-11-22",
        "main_question": "Can I explain the launch risk without notes?",
        "completion_standard": "a new listener can repeat the risk and next step",
        "capacity_versions": {
            "full_day": {
                "when": "time and energy stable",
                "minimal_action": "45-minute input, output and feedback loop",
                "evidence_to_leave": "recording and notes",
                "stop_or_downgrade_condition": "illness or a late work night",
            },
            "compressed_day": {
                "when": "time cut short",
                "minimal_action": "10-minute recall, output and note",
                "evidence_to_leave": "one short recording",
                "stop_or_downgrade_condition": "less than 10 minutes free",
            },
            "recovery_day": {
                "when": "ill, sleepless or overloaded",
                "minimal_action": "rest and one tiny review",
                "evidence_to_leave": "one note on what changed",
                "stop_or_downgrade_condition": "health or safety at risk",
            },
        },
        "repetitions": [
            {
                "date": "2026-11-16",
                "action": "recorded a 90-second update",
                "recall_or_variant_or_output_or_feedback": "output",
                "new_information": "the risk sentence still stalls",
                "next_variable_to_change": "audience",
            }
        ],
        "effective_feedback": {
            "from_whom_or_what_result": "team lead",
            "observation": "the date was clear, the risk was not",
            "impact": "the listener could not repeat the risk",
            "next_adjustment_one_variable": "lead with the risk sentence",
            "evidence_location": "evidence/cycle/week-03/feedback.md",
        },
        "interrupted": False,
        "weekly_decision": {
            "keep_one_design": "one main question per week",
            "delete_one_requirement_or_entry": "the second course",
            "change_one_condition_next_week": "new listener",
            "stop_tracking_one_number": "total minutes",
            "next_review_date": "2026-11-23",
            "first_step_on_reopen": "replay the week-3 recording",
        },
        "evidence_locations": {
            "first_version_location": "evidence/cycle/week-03/first.mp3",
            "revised_version_location": "evidence/cycle/week-03/revised.mp3",
            "feedback_or_retest_location": "evidence/cycle/week-03/feedback.md",
            "next_task_owner_and_when": "learner, Monday 20:00",
        },
    }


# ── G8 · learning-state file ──────────────────────────────────────────────


def _parse_version(value: object) -> Optional[int]:
    if not isinstance(value, str):
        return None
    if not value.startswith("v"):
        return None
    rest = value[1:]
    if not rest.isdigit():
        return None
    return int(rest)


def verify_learning_state(state: object) -> dict:
    """Gate one versioned learning-state file (G8). Fail-closed.

    One page: goal, constraint boundaries, a baseline sample table, done
    items, an error-risk table, verified methods, hypotheses to verify, the
    last handover and the next step. The file is the fact source across
    sessions; anything it does not hold must stay unconfirmed, never be
    written in as if known. Versions count up by one; the update date
    never moves backwards.
    """
    issues: list = []
    if not isinstance(state, Mapping):
        return _result(
            [
                {
                    "gate": "h1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "state file must be an object",
                }
            ],
            version=None,
            sections_present=0,
        )
    version = _parse_version(state.get("version"))
    if version is None:
        _issue(
            issues,
            "h1",
            "version",
            "bad_version",
            "version must look like v1, v2, v3",
        )
    updated = _parse_date(state.get("updated"))
    if updated is None:
        _issue(
            issues, "h1", "updated", "bad_updated", "updated date must be YYYY-MM-DD"
        )
    if not _non_empty_str(state.get("maintainer")):
        _issue(
            issues,
            "h1",
            "maintainer",
            "missing_maintainer",
            "maintainer must be a non-empty string",
        )
    if not _non_empty_str(state.get("main_file_location")):
        _issue(
            issues,
            "h1",
            "main_file_location",
            "missing_main_file_location",
            "the main file location must be named",
        )
    previous_version = _parse_version(state.get("previous_version"))
    if state.get("previous_version") is not None:
        if previous_version is None:
            _issue(
                issues,
                "h1",
                "previous_version",
                "bad_previous_version",
                "previous version must look like v1, v2, v3",
            )
        elif version is not None and version != previous_version + 1:
            _issue(
                issues,
                "h1",
                "version",
                "version_not_incremented",
                "the version counts up by exactly one",
            )
        previous_updated = _parse_date(state.get("previous_updated"))
        if previous_updated is None:
            _issue(
                issues,
                "h1",
                "previous_updated",
                "bad_previous_updated",
                "previous update date must be YYYY-MM-DD",
            )
        elif updated is not None and updated < previous_updated:
            _issue(
                issues,
                "h1",
                "updated",
                "updated_moved_backwards",
                "the update date never moves backwards",
            )
    unsupported = state.get("unsupported_claims")
    if isinstance(unsupported, list) and unsupported:
        _issue(
            issues,
            "h1",
            "unsupported_claims",
            "unsupported_claim",
            "a claim without evidence does not belong in the state file",
        )

    sections_present = 0
    goal = state.get("goal")
    if not isinstance(goal, Mapping):
        _issue(issues, "h2", "goal", "missing_goal", "the goal is required")
    else:
        sections_present += 1
        for key in (
            "scenario",
            "current_main_task",
            "twelve_week_result",
            "weekly_focus",
            "completion_standard",
            "deadline",
        ):
            if not _non_empty_str(goal.get(key)):
                _issue(
                    issues,
                    "h2",
                    f"goal.{key}",
                    "missing_goal_field",
                    f"goal needs {key}",
                )

    boundaries = state.get("boundaries")
    if not isinstance(boundaries, Mapping):
        _issue(
            issues,
            "h3",
            "boundaries",
            "missing_boundaries",
            "constraint boundaries are required",
        )
    else:
        sections_present += 1
        for key in (
            "weekly_time_or_energy",
            "allowed_materials_and_tools",
            "do_not_upload_or_publish",
            "ai_may_help",
            "must_be_human_confirmed",
        ):
            if not _non_empty_str(boundaries.get(key)):
                _issue(
                    issues,
                    "h3",
                    f"boundaries.{key}",
                    "missing_boundary_field",
                    f"boundaries need {key}",
                )

    baseline = state.get("baseline_samples")
    if not isinstance(baseline, list) or not baseline:
        _issue(
            issues,
            "h4",
            "baseline_samples",
            "missing_baseline_samples",
            "at least one baseline sample row is required",
        )
    else:
        sections_present += 1
        for index, row in enumerate(baseline):
            where = f"baseline_samples[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues,
                    "h4",
                    where,
                    "not_an_object",
                    "baseline row must be an object",
                )
                continue
            for key in ("sample", "conditions", "location", "still_cannot_show"):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "h4",
                        f"{where}.{key}",
                        "missing_baseline_field",
                        f"baseline row needs {key}",
                    )
            if _parse_date(row.get("date")) is None:
                _issue(
                    issues,
                    "h4",
                    f"{where}.date",
                    "bad_date",
                    "baseline row date must be YYYY-MM-DD",
                )

    done = state.get("done")
    if not isinstance(done, list):
        _issue(
            issues,
            "h5",
            "done",
            "missing_done",
            "done must be a list (empty when nothing is done yet)",
        )
    else:
        sections_present += 1
        for index, row in enumerate(done):
            where = f"done[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues, "h5", where, "not_an_object", "done row must be an object"
                )
                continue
            for key in (
                "date",
                "task",
                "output_or_evidence_location",
                "result_or_next",
            ):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "h5",
                        f"{where}.{key}",
                        "missing_done_field",
                        f"done row needs {key}",
                    )
            if _parse_date(row.get("date")) is None:
                _issue(
                    issues,
                    "h5",
                    f"{where}.date",
                    "bad_date",
                    "done row date must be YYYY-MM-DD",
                )

    errors = state.get("error_risk")
    if not isinstance(errors, list):
        _issue(
            issues,
            "h6",
            "error_risk",
            "missing_error_risk",
            "error-risk table must be a list",
        )
    elif errors:
        sections_present += 1
        for index, row in enumerate(errors):
            where = f"error_risk[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues,
                    "h6",
                    where,
                    "not_an_object",
                    "error-risk row must be an object",
                )
                continue
            for key in (
                "error_or_risk",
                "evidence",
                "possible_cause_or_confidence",
                "next_handling_and_stop_condition",
            ):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "h6",
                        f"{where}.{key}",
                        "missing_error_field",
                        f"error-risk row needs {key}",
                    )
    elif state.get("no_known_errors") is not True:
        _issue(
            issues,
            "h6",
            "no_known_errors",
            "missing_no_known_errors",
            "an empty error table must say there are no known errors yet",
        )
    else:
        sections_present += 1

    methods = state.get("verified_methods")
    if not isinstance(methods, list):
        _issue(
            issues,
            "h7",
            "verified_methods",
            "missing_verified_methods",
            "verified methods must be a list (empty when none are verified yet)",
        )
    else:
        sections_present += 1
        for index, row in enumerate(methods):
            where = f"verified_methods[{index}]"
            if not isinstance(row, Mapping):
                _issue(issues, "h7", where, "not_an_object", "method must be an object")
                continue
            for key in ("method", "conditions_where_it_worked", "evidence"):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "h7",
                        f"{where}.{key}",
                        "missing_method_field",
                        f"verified method needs {key}",
                    )

    hypotheses = state.get("hypotheses")
    if not isinstance(hypotheses, list):
        _issue(
            issues,
            "h8",
            "hypotheses",
            "missing_hypotheses",
            "hypotheses must be a list (empty when none are open)",
        )
    else:
        sections_present += 1
        for index, row in enumerate(hypotheses):
            where = f"hypotheses[{index}]"
            if not isinstance(row, Mapping):
                _issue(
                    issues, "h8", where, "not_an_object", "hypothesis must be an object"
                )
                continue
            for key in ("hypothesis", "counterexample", "how_to_test_next", "deadline"):
                if not _non_empty_str(row.get(key)):
                    _issue(
                        issues,
                        "h8",
                        f"{where}.{key}",
                        "missing_hypothesis_field",
                        f"hypothesis needs {key}",
                    )
            if _parse_date(row.get("deadline")) is None:
                _issue(
                    issues,
                    "h8",
                    f"{where}.deadline",
                    "bad_deadline",
                    "hypothesis deadline must be YYYY-MM-DD",
                )

    handover = state.get("last_handover")
    if not isinstance(handover, Mapping):
        _issue(
            issues,
            "h9",
            "last_handover",
            "missing_last_handover",
            "the last handover is required",
        )
    else:
        sections_present += 1
        if not _non_empty_str(handover.get("done_with_evidence")):
            _issue(
                issues,
                "h9",
                "last_handover.done_with_evidence",
                "missing_done_with_evidence",
                "handover needs what is done, with evidence",
            )
        for key in ("unconfirmed_facts", "pending_choices"):
            value = handover.get(key)
            if not isinstance(value, list):
                _issue(
                    issues,
                    "h9",
                    f"last_handover.{key}",
                    "missing_handover_list",
                    f"handover {key} must be a list (empty when none)",
                )
        for key in (
            "costs_or_rework",
            "first_thing_on_reopen",
            "who_to_notify_or_ask",
        ):
            if not _non_empty_str(handover.get(key)):
                _issue(
                    issues,
                    "h9",
                    f"last_handover.{key}",
                    "missing_handover_field",
                    f"handover needs {key}",
                )

    next_step = state.get("next_step")
    if not isinstance(next_step, Mapping):
        _issue(
            issues, "h10", "next_step", "missing_next_step", "the next step is required"
        )
    else:
        sections_present += 1
        if not _non_empty_str(next_step.get("smallest_task")):
            _issue(
                issues,
                "h10",
                "next_step.smallest_task",
                "missing_smallest_task",
                "the next step is one smallest task",
            )
        minutes = next_step.get("expected_minutes")
        if not _is_int(minutes) or minutes <= 0:
            _issue(
                issues,
                "h10",
                "next_step.expected_minutes",
                "bad_expected_minutes",
                "expected minutes must be a positive integer",
            )
        if not _non_empty_str(next_step.get("materials_needed")):
            _issue(
                issues,
                "h10",
                "next_step.materials_needed",
                "missing_materials_needed",
                "the next step needs its materials",
            )
        if not _non_empty_str(next_step.get("evidence_to_save")):
            _issue(
                issues,
                "h10",
                "next_step.evidence_to_save",
                "missing_evidence_to_save",
                "the next step needs the evidence it leaves behind",
            )
        if _parse_date(next_step.get("next_review_date")) is None:
            _issue(
                issues,
                "h10",
                "next_step.next_review_date",
                "bad_next_review_date",
                "next review date must be YYYY-MM-DD",
            )

    return _result(
        issues,
        version=state.get("version"),
        sections_present=sections_present,
    )


def example_learning_state() -> dict:
    """A synthetic learning-state file that passes every G8 state gate."""
    return {
        "version": "v2",
        "updated": "2026-11-09",
        "previous_version": "v1",
        "previous_updated": "2026-11-02",
        "maintainer": "learner",
        "main_file_location": "notes/learning-state.md",
        "goal": {
            "scenario": "work English for launch updates",
            "current_main_task": "explain the launch delay unscripted",
            "twelve_week_result": "a 10-minute launch demo in English",
            "weekly_focus": "the risk sentence first",
            "completion_standard": "a new listener can repeat the risk and next step",
            "deadline": "2027-01-30",
        },
        "boundaries": {
            "weekly_time_or_energy": "four 45-minute slots",
            "allowed_materials_and_tools": "one textbook, team recordings",
            "do_not_upload_or_publish": "customer data, team recordings",
            "ai_may_help": "diagnosis, questions, counterexamples",
            "must_be_human_confirmed": "facts, dates and the final text",
        },
        "baseline_samples": [
            {
                "sample": "2-minute unscripted update",
                "conditions": "no notes, one take",
                "location": "evidence/state/day-01/baseline.mp3",
                "date": "2026-11-02",
                "still_cannot_show": "whether the risk survives a new listener",
            }
        ],
        "done": [
            {
                "date": "2026-11-02",
                "task": "record the baseline",
                "output_or_evidence_location": "evidence/state/day-01/baseline.mp3",
                "result_or_next": "risk sentence stalls; practise the chunk",
            }
        ],
        "error_risk": [
            {
                "error_or_risk": "reading the answer before trying",
                "evidence": "day-01 notes show the answer first",
                "possible_cause_or_confidence": "habit, high confidence",
                "next_handling_and_stop_condition": "try first, then check; stop after 45 minutes",
            }
        ],
        "verified_methods": [
            {
                "method": "one main question per week",
                "conditions_where_it_worked": "week 1, stable slot",
                "evidence": "evidence/cycle/week-01/output.mp3",
            }
        ],
        "hypotheses": [
            {
                "hypothesis": "leading with the risk sentence helps the listener",
                "counterexample": "the listener may need the date first",
                "how_to_test_next": "two recordings, one each way, one listener",
                "deadline": "2026-11-16",
            }
        ],
        "last_handover": {
            "done_with_evidence": "baseline recorded, evidence/state/day-01/baseline.mp3",
            "unconfirmed_facts": ["the customs release time"],
            "pending_choices": ["which listener for week 2"],
            "costs_or_rework": "none",
            "first_thing_on_reopen": "replay the baseline recording",
            "who_to_notify_or_ask": "team lead for one feedback",
        },
        "next_step": {
            "smallest_task": "record one 90-second update leading with the risk",
            "expected_minutes": 25,
            "materials_needed": "one outline page",
            "evidence_to_save": "the recording and one listener repeat-back",
            "next_review_date": "2026-11-16",
        },
    }


def verify_recovery_prompt(record: object, *, state: Optional[Mapping] = None) -> dict:
    """Gate one cross-session AI recovery (G8).

    The AI restates the state first (at most six points), points out
    conflicts or gaps, NEVER invents a fact that is not in the file, and
    designs practice only for the next smallest task. A full answer is
    given only when the learner asked for one. When the state file is
    passed in, the restated version and the practice task are checked
    against it; without it, the record must still name its state version
    and its practice target.
    """
    issues: list = []
    if not isinstance(record, Mapping):
        return _result(
            [
                {
                    "gate": "p1",
                    "field": "",
                    "code": "not_an_object",
                    "message": "recovery record must be an object",
                }
            ],
            points_restated=0,
        )
    points = record.get("restated_points")
    points_restated = 0
    if not isinstance(points, list) or not 1 <= len(points) <= 6:
        _issue(
            issues,
            "p1",
            "restated_points",
            "bad_restated_points",
            "the state is restated first in one to six points",
        )
    elif not all(_non_empty_str(x) for x in points):
        _issue(
            issues,
            "p1",
            "restated_points",
            "empty_restated_point",
            "each restated point must be a non-empty string",
        )
    else:
        points_restated = len(points)
    if state is not None:
        if record.get("state_version") != state.get("version"):
            _issue(
                issues,
                "p1",
                "state_version",
                "state_version_mismatch",
                "the recovery restates the state version it was given",
            )
    elif not _non_empty_str(record.get("state_version")):
        _issue(
            issues,
            "p1",
            "state_version",
            "missing_state_version",
            "the recovery must name the state version it restates",
        )

    gaps = record.get("conflicts_or_gaps")
    if not isinstance(gaps, list):
        _issue(
            issues,
            "p2",
            "conflicts_or_gaps",
            "missing_conflicts_or_gaps",
            "conflicts or gaps must be listed",
        )
    elif not gaps and record.get("no_conflicts_found") is not True:
        _issue(
            issues,
            "p2",
            "no_conflicts_found",
            "missing_no_conflicts_found",
            "an empty conflict list must say none were found",
        )

    invented = record.get("invented_facts")
    if not isinstance(invented, list):
        _issue(
            issues,
            "p3",
            "invented_facts",
            "missing_invented_facts",
            "invented facts must be listed (empty when none)",
        )
    elif invented:
        _issue(
            issues,
            "p3",
            "invented_facts",
            "invented_fact",
            "never invent a fact that is not in the state file",
        )
    facts = record.get("facts_used")
    if not isinstance(facts, list):
        _issue(
            issues,
            "p3",
            "facts_used",
            "missing_facts_used",
            "facts used must be a list",
        )
    else:
        for index, fact in enumerate(facts):
            where = f"facts_used[{index}]"
            if not isinstance(fact, Mapping):
                _issue(
                    issues,
                    "p3",
                    where,
                    "not_an_object",
                    "a used fact must be an object",
                )
                continue
            if not _non_empty_str(fact.get("fact")):
                _issue(
                    issues,
                    "p3",
                    f"{where}.fact",
                    "missing_fact",
                    "a used fact needs its text",
                )
            if fact.get("state_section") not in STATE_SECTIONS:
                _issue(
                    issues,
                    "p3",
                    f"{where}.state_section",
                    "fact_not_in_state_file",
                    "every used fact must cite a section of the state file",
                )

    if record.get("practice_for") != "next_smallest_task":
        _issue(
            issues,
            "p4",
            "practice_for",
            "practice_not_next_smallest",
            "practice is designed only for the next smallest task",
        )
    if not _non_empty_str(record.get("practice_task")):
        _issue(
            issues,
            "p4",
            "practice_task",
            "missing_practice_task",
            "the practice task must be a non-empty string",
        )
    elif state is not None:
        next_step = state.get("next_step")
        expected = (
            next_step.get("smallest_task") if isinstance(next_step, Mapping) else None
        )
        if expected is not None and record.get("practice_task") != expected:
            _issue(
                issues,
                "p4",
                "practice_task",
                "practice_task_mismatch",
                "practice is for the next smallest task in the state file",
            )
    if (
        record.get("gave_full_answer") is True
        and record.get("learner_requested_full_answer") is not True
    ):
        _issue(
            issues,
            "p4",
            "gave_full_answer",
            "full_answer_without_request",
            "a full answer is given only when the learner asked for one",
        )

    closing = record.get("closing_updates")
    if not isinstance(closing, Mapping):
        _issue(
            issues,
            "p5",
            "closing_updates",
            "missing_closing_updates",
            "closing updates are required",
        )
    else:
        for key in ("done", "evidence", "errors_or_risks", "handover", "next_step"):
            if not _non_empty_str(closing.get(key)):
                _issue(
                    issues,
                    "p5",
                    f"closing_updates.{key}",
                    "missing_closing_update",
                    f"closing updates need {key}",
                )

    return _result(issues, points_restated=points_restated)


def example_recovery_prompt() -> dict:
    """A synthetic recovery record that passes every G8 recovery gate."""
    return {
        "state_version": "v2",
        "restated_points": [
            "state v2, updated 2026-11-09",
            "goal: explain the launch delay unscripted",
            "evidence: baseline recording, day-01",
            "main error: reading the answer before trying",
            "boundary: facts and dates need human confirmation",
            "next step: record one 90-second update leading with the risk",
        ],
        "conflicts_or_gaps": ["the customs release time is still unconfirmed"],
        "invented_facts": [],
        "facts_used": [
            {"fact": "baseline recorded day-01", "state_section": "baseline"},
            {"fact": "next step is a 90-second update", "state_section": "next_step"},
        ],
        "practice_for": "next_smallest_task",
        "practice_task": "record one 90-second update leading with the risk",
        "gave_full_answer": False,
        "learner_requested_full_answer": False,
        "closing_updates": {
            "done": "recorded the 90-second update",
            "evidence": "evidence/state/day-09/update.mp3",
            "errors_or_risks": "risk sentence still stalls once",
            "handover": "listener repeat-back pending",
            "next_step": "one more recording with a new listener",
        },
    }
