"""Tests for services/learner_cycle.py (byoungd/up G5-G8, pure functions).

No DB, no network, no LLM. Examples are synthetic; nothing from the
book's prose or English content is asserted here.
"""

from __future__ import annotations

from services.learner_cycle import (
    CEFR_NOTE,
    example_cefr_diagnostic,
    example_grammar_card,
    example_learning_state,
    example_listening_card,
    example_ninety_day_cycle,
    example_reading_card,
    example_recovery_prompt,
    example_rhythm_ledger,
    example_speaking_card,
    example_vocabulary_card,
    example_weekly_scorecard,
    example_writing_card,
    verify_cefr_diagnostic,
    verify_grammar_card,
    verify_learning_state,
    verify_listening_card,
    verify_ninety_day_cycle,
    verify_reading_card,
    verify_recovery_prompt,
    verify_rhythm_ledger,
    verify_speaking_card,
    verify_vocabulary_card,
    verify_weekly_scorecard,
    verify_writing_card,
)


def _codes(result):
    return {i["code"] for i in result["issues"]}


def _gates(result):
    return {i["gate"] for i in result["issues"]}


# ── G5 · CEFR diagnostic ──────────────────────────────────────────────────


def test_g5_example_passes():
    result = verify_cefr_diagnostic(example_cefr_diagnostic())
    assert result["passed"], result["issues"]
    assert result["per_skill_totals"] == {
        "listening": 6,
        "reading": 8,
        "speaking": 4,
        "writing": 8,
    }
    assert result["skills_graded"] == ["listening", "reading", "speaking", "writing"]
    assert result["collaboration_measured"] == ["paraphrase_mediation"]
    assert result["cefr_note"] == CEFR_NOTE
    assert "averaged_grade" not in _codes(result)


def test_g5_overall_level_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["overall_level"] = "B1"
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "averaged_grade" in _codes(result)


def test_g5_average_score_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["average_score"] = 1.5
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "averaged_grade" in _codes(result)


def test_g5_listening_too_short_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["listening"]["audio_minutes"] = 1
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "bad_listening_length" in _codes(result)


def test_g5_listening_subtitles_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["listening"]["subtitles_used_first_listen"] = True
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "subtitles_on_first_listen" in _codes(result)


def test_g5_reading_word_count_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["reading"]["word_count"] = 300
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "bad_reading_length" in _codes(result)


def test_g5_speaking_scripted_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["speaking"]["scripted"] = True
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "speaking_scripted" in _codes(result)


def test_g5_writing_covers_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["writing"]["covers"] = ["conclusion", "basis"]
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "writing_not_covered" in _codes(result)


def test_g5_first_version_ai_written_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["writing"]["ai_wrote_or_answered"] = True
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "first_version_not_independent" in _codes(result)


def test_g5_cefr_without_note_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["listening"]["cefr_note_acknowledged"] = False
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "cefr_note_not_acknowledged" in _codes(result)


def test_g5_obstacle_without_evidence_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["speaking"]["obstacle_evidence"] = ""
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "missing_obstacle_evidence" in _codes(result)


def test_g5_high_risk_collaboration_without_sample_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["collaboration"]["paraphrase_mediation"]["high_risk"] = True
    diagnostic["collaboration"]["paraphrase_mediation"]["sample"] = ""
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "high_risk_unmeasured" in _codes(result)


def test_g5_bad_score_fails():
    diagnostic = example_cefr_diagnostic()
    diagnostic["samples"]["reading"]["scores"]["accuracy_range"]["score"] = 3
    result = verify_cefr_diagnostic(diagnostic)
    assert not result["passed"]
    assert "bad_score" in _codes(result)


# ── G6 · vocabulary card ──────────────────────────────────────────────────


def test_g6_vocab_example_passes():
    result = verify_vocabulary_card(example_vocabulary_card())
    assert result["passed"], result["issues"]
    assert result["active_items"] == 1
    assert result["audited_items"] == 1


def test_g6_vocab_blocking_skipped_fails():
    card = example_vocabulary_card()
    card["unknown_queue"][1]["decision"] = "skip"
    result = verify_vocabulary_card(card)
    assert not result["passed"]
    assert "blocking_skipped" in _codes(result)


def test_g6_vocab_expert_verify_without_verifier_fails():
    card = example_vocabulary_card()
    card["unknown_queue"][3]["verifier"] = ""
    result = verify_vocabulary_card(card)
    assert not result["passed"]
    assert "missing_verifier" in _codes(result)


def test_g6_vocab_too_many_active_items_fails():
    card = example_vocabulary_card()
    for n in range(9):
        card["unknown_queue"].append(
            {
                "item": f"word-{n}",
                "impact": "minor",
                "decision": "actively_learn",
                "basis": "synthetic",
                "next_check": "day 7",
            }
        )
    result = verify_vocabulary_card(card)
    assert not result["passed"]
    assert "too_many_active_items" in _codes(result)


def test_g6_vocab_missing_audit_dimension_fails():
    card = example_vocabulary_card()
    del card["audit_items"][0]["register"]
    result = verify_vocabulary_card(card)
    assert not result["passed"]
    assert "missing_audit_dimension" in _codes(result)


def test_g6_vocab_bad_score_fails():
    card = example_vocabulary_card()
    card["scores"]["day_1"]["recognise"]["score"] = 5
    result = verify_vocabulary_card(card)
    assert not result["passed"]
    assert "bad_score" in _codes(result)


# ── G6 · grammar card ─────────────────────────────────────────────────────


def test_g6_grammar_example_passes():
    result = verify_grammar_card(example_grammar_card())
    assert result["passed"], result["issues"]
    assert result["structure"] == "past perfect vs simple past for the delay reason"


def test_g6_grammar_missing_independent_redo_fails():
    card = example_grammar_card()
    card["revisions"] = [
        r for r in card["revisions"] if r["kind"] != "independent_redo"
    ]
    result = verify_grammar_card(card)
    assert not result["passed"]
    assert "missing_revision_kind" in _codes(result)


def test_g6_grammar_redo_not_closed_fails():
    card = example_grammar_card()
    card["revisions"][2]["closed_material"] = False
    result = verify_grammar_card(card)
    assert not result["passed"]
    assert "independent_redo_not_closed" in _codes(result)


def test_g6_grammar_missing_output_fails():
    card = example_grammar_card()
    card["skill_use"] = [s for s in card["skill_use"] if s["skill"] != "writing"]
    result = verify_grammar_card(card)
    assert not result["passed"]
    assert "missing_active_output" in _codes(result)


# ── G6 · listening card ───────────────────────────────────────────────────


def test_g6_listening_example_passes():
    result = verify_listening_card(example_listening_card())
    assert result["passed"], result["issues"]
    assert result["stages"] == 6
    assert result["errors"] == 1


def test_g6_listening_subtitles_first_fails():
    card = example_listening_card()
    card["first_listen"]["subtitles_used"] = True
    result = verify_listening_card(card)
    assert not result["passed"]
    assert "subtitles_on_first_listen" in _codes(result)


def test_g6_listening_ladder_short_fails():
    card = example_listening_card()
    card["scaffold_ladder"] = card["scaffold_ladder"][:5]
    result = verify_listening_card(card)
    assert not result["passed"]
    assert "bad_scaffold_ladder" in _codes(result)


def test_g6_listening_stage6_not_parallel_fails():
    card = example_listening_card()
    card["scaffold_ladder"][5]["parallel_material"] = False
    result = verify_listening_card(card)
    assert not result["passed"]
    assert "not_parallel_material" in _codes(result)


def test_g6_listening_bad_error_layer_fails():
    card = example_listening_card()
    card["error_map"][0]["layer"] = "vocabulary"
    result = verify_listening_card(card)
    assert not result["passed"]
    assert "bad_error_layer" in _codes(result)


# ── G6 · reading card ─────────────────────────────────────────────────────


def test_g6_reading_example_passes():
    result = verify_reading_card(example_reading_card())
    assert result["passed"], result["issues"]
    assert result["claims"] == 1
    assert result["technical"] is True


def test_g6_reading_technical_without_fact_card_fails():
    card = example_reading_card()
    del card["technical_fact_card"]
    result = verify_reading_card(card)
    assert not result["passed"]
    assert "missing_technical_fact_card" in _codes(result)


def test_g6_reading_claim_map_missing_fails():
    card = example_reading_card()
    card["claim_map"] = []
    result = verify_reading_card(card)
    assert not result["passed"]
    assert "missing_claim_map" in _codes(result)


def test_g6_reading_not_technical_skips_fact_card():
    card = example_reading_card()
    card["is_technical"] = False
    del card["technical_fact_card"]
    result = verify_reading_card(card)
    assert result["passed"], result["issues"]
    assert result["technical"] is False


# ── G6 · speaking card ────────────────────────────────────────────────────


def test_g6_speaking_example_passes():
    result = verify_speaking_card(example_speaking_card())
    assert result["passed"], result["issues"]
    assert result["listeners"] == 1
    assert result["repairs"] == 1


def test_g6_speaking_no_follow_up_fails():
    card = example_speaking_card()
    card["baselines"]["qa_five_rounds"]["unrehearsed_follow_up_count"] = 0
    result = verify_speaking_card(card)
    assert not result["passed"]
    assert "no_unrehearsed_follow_up" in _codes(result)


def test_g6_speaking_meaning_lost_without_repair_fails():
    card = example_speaking_card()
    card["listeners"][0]["understanding_cost"] = "meaning_lost"
    card["listeners"][0]["repair_recorded"] = False
    result = verify_speaking_card(card)
    assert not result["passed"]
    assert "meaning_lost_without_repair" in _codes(result)


def test_g6_speaking_too_many_problems_fails():
    card = example_speaking_card()
    card["top_problems"] = card["top_problems"] * 4
    result = verify_speaking_card(card)
    assert not result["passed"]
    assert "bad_top_problems" in _codes(result)


# ── G6 · writing card ─────────────────────────────────────────────────────


def test_g6_writing_example_passes():
    result = verify_writing_card(example_writing_card())
    assert result["passed"], result["issues"]
    assert result["ledger_rows"] == 2
    assert result["revisions"] == 5


def test_g6_writing_fact_without_source_fails():
    card = example_writing_card()
    card["fact_ledger"][0]["source"] = ""
    result = verify_writing_card(card)
    assert not result["passed"]
    assert "fact_without_source" in _codes(result)


def test_g6_writing_signed_with_unverified_fact_fails():
    card = example_writing_card()
    card["fact_ledger"][0]["confidence"] = 0
    result = verify_writing_card(card)
    assert not result["passed"]
    assert "signed_with_unverified_fact" in _codes(result)


def test_g6_writing_missing_revision_round_fails():
    card = example_writing_card()
    card["revisions"] = [
        r for r in card["revisions"] if r["round"] != "register_and_voice"
    ]
    result = verify_writing_card(card)
    assert not result["passed"]
    assert "missing_revision_round" in _codes(result)


def test_g6_writing_async_checklist_missing_item_fails():
    card = example_writing_card()
    del card["async_checklist"]["failure_stop_rollback"]
    result = verify_writing_card(card)
    assert not result["passed"]
    assert "missing_async_item" in _codes(result)


def test_g6_writing_first_draft_ai_fails():
    card = example_writing_card()
    card["first_draft"]["ai_generated_main_text"] = True
    result = verify_writing_card(card)
    assert not result["passed"]
    assert "first_draft_not_independent" in _codes(result)


# ── G7 · 90-day cycle ─────────────────────────────────────────────────────


def test_g7_cycle_example_passes():
    result = verify_ninety_day_cycle(example_ninety_day_cycle())
    assert result["passed"], result["issues"]
    assert result["current_phase"] == "calibration"
    assert result["weeks_completed"] == 1


def test_g7_cycle_k12_syllabus_fails():
    cycle = example_ninety_day_cycle()
    cycle["cycle_kind"] = "k12_syllabus"
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "not_a_syllabus_cycle" in _codes(result)


def test_g7_cycle_bad_length_fails():
    cycle = example_ninety_day_cycle()
    cycle["end_date"] = "2027-01-29"
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "bad_cycle_length" in _codes(result)


def test_g7_cycle_too_few_error_categories_fails():
    cycle = example_ninety_day_cycle()
    cycle["phases"]["calibration"]["entry_evidence"]["error_categories"] = ["chunks"]
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "too_few_error_categories" in _codes(result)


def test_g7_cycle_stacking_without_outputs_fails():
    cycle = example_ninety_day_cycle()
    cycle["current_phase"] = "stacking"
    cycle["phases"]["stacking"]["entry_evidence"] = {
        "comparable_outputs": ["one"],
        "external_feedback": "",
    }
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "too_few_comparable_outputs" in _codes(result)


def test_g7_cycle_delivery_versions_not_distinct_fails():
    cycle = example_ninety_day_cycle()
    cycle["current_phase"] = "delivery"
    cycle["phases"]["delivery"]["entry_evidence"] = {
        "independent_version_location": "same.md",
        "revised_version_location": "same.md",
        "real_delivery_version_location": "same.md",
    }
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "delivery_versions_not_distinct" in _codes(result)


def test_g7_cycle_interruption_not_shrunk_fails():
    cycle = example_ninety_day_cycle()
    cycle["interruptions"][0]["shrunk_fraction"] = 1.0
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "task_not_shrunk" in _codes(result)


def test_g7_cycle_late_night_makeup_fails():
    cycle = example_ninety_day_cycle()
    cycle["interruptions"][0]["no_late_night_makeup"] = False
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "late_night_makeup" in _codes(result)


def test_g7_cycle_fsrs_without_deck_fails():
    cycle = example_ninety_day_cycle()
    cycle["fsrs_deck"] = ""
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "missing_fsrs_deck" in _codes(result)


def test_g7_cycle_two_main_questions_fails():
    cycle = example_ninety_day_cycle()
    cycle["weeks"][0]["main_question"] = ["q1", "q2"]
    result = verify_ninety_day_cycle(cycle)
    assert not result["passed"]
    assert "missing_main_question" in _codes(result)


# ── G7 · weekly scorecard ─────────────────────────────────────────────────


def test_g7_scorecard_example_passes():
    result = verify_weekly_scorecard(example_weekly_scorecard())
    assert result["passed"], result["issues"]
    assert result["score"] == 4


def test_g7_scorecard_missing_item_fails():
    card = example_weekly_scorecard()
    del card["one_specific_feedback"]
    result = verify_weekly_scorecard(card)
    assert not result["passed"]
    assert "scorecard_item_missing" in _codes(result)


def test_g7_scorecard_week_out_of_range_fails():
    card = example_weekly_scorecard()
    card["week"] = 13
    result = verify_weekly_scorecard(card)
    assert not result["passed"]
    assert "bad_week" in _codes(result)


# ── G7 · rhythm ledger ────────────────────────────────────────────────────


def test_g7_ledger_example_passes():
    result = verify_rhythm_ledger(example_rhythm_ledger())
    assert result["passed"], result["issues"]
    assert result["week"] == 3


def test_g7_ledger_missing_capacity_fails():
    week = example_rhythm_ledger()
    del week["capacity_versions"]["recovery_day"]
    result = verify_rhythm_ledger(week)
    assert not result["passed"]
    assert "missing_capacity_version" in _codes(result)


def test_g7_ledger_stale_repetitions_fails():
    week = example_rhythm_ledger()
    week["consecutive_repeats_without_new_info"] = 4
    week["variable_changed"] = False
    result = verify_rhythm_ledger(week)
    assert not result["passed"]
    assert "repetition_without_new_information" in _codes(result)


def test_g7_ledger_stale_repetitions_fixed_by_change_passes():
    week = example_rhythm_ledger()
    week["consecutive_repeats_without_new_info"] = 4
    week["variable_changed"] = True
    result = verify_rhythm_ledger(week)
    assert result["passed"], result["issues"]


# ── G8 · learning-state file ──────────────────────────────────────────────


def test_g8_state_example_passes():
    result = verify_learning_state(example_learning_state())
    assert result["passed"], result["issues"]
    assert result["version"] == "v2"
    assert result["sections_present"] == 9


def test_g8_state_version_not_incremented_fails():
    state = example_learning_state()
    state["version"] = "v4"
    result = verify_learning_state(state)
    assert not result["passed"]
    assert "version_not_incremented" in _codes(result)


def test_g8_state_updated_backwards_fails():
    state = example_learning_state()
    state["updated"] = "2026-11-01"
    result = verify_learning_state(state)
    assert not result["passed"]
    assert "updated_moved_backwards" in _codes(result)


def test_g8_state_unsupported_claim_fails():
    state = example_learning_state()
    state["unsupported_claims"] = ["I am fluent now"]
    result = verify_learning_state(state)
    assert not result["passed"]
    assert "unsupported_claim" in _codes(result)


def test_g8_state_missing_next_step_fails():
    state = example_learning_state()
    del state["next_step"]
    result = verify_learning_state(state)
    assert not result["passed"]
    assert "missing_next_step" in _codes(result)


def test_g8_state_empty_errors_needs_statement():
    state = example_learning_state()
    state["error_risk"] = []
    result = verify_learning_state(state)
    assert not result["passed"]
    assert "missing_no_known_errors" in _codes(result)


# ── G8 · recovery prompt ──────────────────────────────────────────────────


def test_g8_recovery_example_passes():
    state = example_learning_state()
    result = verify_recovery_prompt(example_recovery_prompt(), state=state)
    assert result["passed"], result["issues"]
    assert result["points_restated"] == 6


def test_g8_recovery_without_state_passes():
    result = verify_recovery_prompt(example_recovery_prompt())
    assert result["passed"], result["issues"]


def test_g8_recovery_invented_fact_fails():
    record = example_recovery_prompt()
    record["invented_facts"] = ["finished the demo"]
    result = verify_recovery_prompt(record)
    assert not result["passed"]
    assert "invented_fact" in _codes(result)


def test_g8_recovery_seven_points_fails():
    record = example_recovery_prompt()
    record["restated_points"] = record["restated_points"] + ["one more point"]
    result = verify_recovery_prompt(record)
    assert not result["passed"]
    assert "bad_restated_points" in _codes(result)


def test_g8_recovery_practice_mismatch_fails():
    state = example_learning_state()
    record = example_recovery_prompt()
    record["practice_task"] = "a different task"
    result = verify_recovery_prompt(record, state=state)
    assert not result["passed"]
    assert "practice_task_mismatch" in _codes(result)


def test_g8_recovery_full_answer_without_request_fails():
    record = example_recovery_prompt()
    record["gave_full_answer"] = True
    result = verify_recovery_prompt(record)
    assert not result["passed"]
    assert "full_answer_without_request" in _codes(result)


def test_g8_recovery_fact_outside_state_file_fails():
    record = example_recovery_prompt()
    record["facts_used"] = [{"fact": "something else", "state_section": "chat_history"}]
    result = verify_recovery_prompt(record)
    assert not result["passed"]
    assert "fact_not_in_state_file" in _codes(result)


def test_g8_recovery_version_mismatch_fails():
    state = example_learning_state()
    record = example_recovery_prompt()
    record["state_version"] = "v9"
    result = verify_recovery_prompt(record, state=state)
    assert not result["passed"]
    assert "state_version_mismatch" in _codes(result)


# ── not-an-object guards ──────────────────────────────────────────────────


def test_non_object_inputs_fail_closed():
    assert verify_cefr_diagnostic(None)["passed"] is False
    assert verify_vocabulary_card([])["passed"] is False
    assert verify_grammar_card("x")["passed"] is False
    assert verify_listening_card(None)["passed"] is False
    assert verify_reading_card(None)["passed"] is False
    assert verify_speaking_card(None)["passed"] is False
    assert verify_writing_card(None)["passed"] is False
    assert verify_ninety_day_cycle(None)["passed"] is False
    assert verify_weekly_scorecard(None)["passed"] is False
    assert verify_rhythm_ledger(None)["passed"] is False
    assert verify_learning_state(None)["passed"] is False
    assert verify_recovery_prompt(None)["passed"] is False
    assert "not_an_object" in _codes(verify_cefr_diagnostic(None))
