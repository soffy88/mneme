"""zx-study G1-G3 contract tests: every gate's pass case + failure codes."""

from services.zx_study_contracts import (
    STARTER_AGE_WORDLIST,
    compute_question_fingerprint,
    verify_age_scan,
    verify_deficit_topup,
    verify_generated_batch,
    verify_generator_registration,
    verify_grade_type_coverage,
    verify_ledger_append,
    verify_mastery_isolation,
    verify_seed_reproducibility,
)

GENERATOR = {
    "generator_id": "oral-arith",
    "version": "1.0.0",
    "rng": {"algorithm": "mulberry32", "seed_required": True, "deterministic": True},
    "subjects": ["math"],
    "grades": [1, 2, 3],
    "types": ["calculation"],
    "solver": "arith-solver",
}

QUESTION = {
    "subject": "math",
    "grade": 2,
    "type": "calculation",
    "stem": "计算 37 + 48 = ?",
    "answer": "85",
    "options": [],
    "ku_id": "ku-add-2digit",
    "source": "generator:oral-arith@1.0.0",
    "status": "draft",
}

CANONICAL = {"ku-add-2digit", "ku-sub-2digit"}


def codes(result):
    return {issue["code"] for issue in result["issues"]}


def batch(**overrides):
    question = dict(QUESTION)
    question.update(overrides)
    return [question]


def admit(questions, **kwargs):
    kwargs.setdefault("existing_fingerprints", set())
    kwargs.setdefault("canonical_ku_ids", CANONICAL)
    if "recomputed_answers" not in kwargs and "human_answer_reviewer" not in kwargs:
        kwargs["recomputed_answers"] = {
            compute_question_fingerprint(q): q["answer"] for q in questions
        }
    return verify_generated_batch(GENERATOR, questions, **kwargs)


# ── G1 q1 registration ────────────────────────────────────────────────────


def test_registration_passes():
    assert verify_generator_registration(GENERATOR)["passed"]


def test_registration_requires_rng_discipline():
    gen = {k: v for k, v in GENERATOR.items() if k != "rng"}
    assert "missing_rng_discipline" in codes(verify_generator_registration(gen))
    gen = dict(
        GENERATOR,
        rng={"algorithm": "mulberry32", "seed_required": False, "deterministic": True},
    )
    assert "seed_not_required" in codes(verify_generator_registration(gen))
    gen = dict(
        GENERATOR,
        rng={"algorithm": "mulberry32", "seed_required": True, "deterministic": False},
    )
    assert "not_deterministic" in codes(verify_generator_registration(gen))


def test_registration_requires_coverage_and_solver_declaration():
    gen = dict(GENERATOR, grades=[])
    assert "missing_coverage" in codes(verify_generator_registration(gen))
    gen = {k: v for k, v in GENERATOR.items() if k != "solver"}
    assert "solver_undeclared" in codes(verify_generator_registration(gen))
    gen = dict(GENERATOR, solver=None)
    assert verify_generator_registration(gen)["passed"]


# ── G1 q2 seed reproducibility ────────────────────────────────────────────


def run(seed=42, questions=None):
    return {
        "generator_id": "oral-arith",
        "seed": seed,
        "params": {"grade": 2},
        "questions": questions if questions is not None else [dict(QUESTION)],
    }


def test_same_seed_same_output_passes():
    assert verify_seed_reproducibility([run(), run()])["passed"]


def test_same_seed_different_output_fails():
    other = [dict(QUESTION, stem="计算 37 + 49 = ?", answer="86")]
    result = verify_seed_reproducibility([run(), run(questions=other)])
    assert "nondeterministic_output" in codes(result)


def test_reproducibility_proof_shape():
    assert "need_two_runs" in codes(verify_seed_reproducibility([run()]))
    assert "seed_mismatch" in codes(verify_seed_reproducibility([run(1), run(2)]))


# ── G1 q3-q4, q6-q7 batch admission ───────────────────────────────────────


def test_batch_admission_passes():
    assert admit(batch())["passed"]


def test_fingerprint_normalization_and_option_order():
    a = dict(QUESTION, options=["85", "86"], stem="计算  37 + 48 = ?")
    b = dict(QUESTION, options=["86", "85"], stem="计算 37 + 48 = ?")
    assert compute_question_fingerprint(a) == compute_question_fingerprint(b)


def test_duplicate_in_batch_and_bank_collision():
    result = admit([dict(QUESTION), dict(QUESTION)])
    assert "duplicate_in_batch" in codes(result)
    existing = {compute_question_fingerprint(QUESTION)}
    result = admit(batch(), existing_fingerprints=existing)
    assert "fingerprint_collision" in codes(result)
    result = admit(batch(), existing_fingerprints=None)
    assert "bank_state_unknown" in codes(result)


def test_asserted_fingerprint_mismatch():
    result = admit(batch(fingerprint="deadbeef"))
    assert "fingerprint_mismatch" in codes(result)


def test_source_masquerade_rejected():
    assert "source_masquerade" in codes(admit(batch(source="curated")))
    assert "source_masquerade" in codes(admit(batch(source="generator:other")))
    assert "missing_source" in codes(admit(batch(source="")))


def test_health_ku_coverage_and_empty_fields():
    assert "ku_not_in_canonical_set" in codes(admit(batch(ku_id="ku-nope")))
    assert "missing_curriculum_mapping" in codes(admit(batch(ku_id="")))
    assert "outside_declared_coverage" in codes(admit(batch(grade=6)))
    assert "empty_stem" in codes(admit(batch(stem="  ")))
    result = admit(batch(), canonical_ku_ids=None)
    assert "canonical_set_unknown" in codes(result)


def test_answer_recomputation_gate():
    fingerprint = compute_question_fingerprint(QUESTION)
    result = admit(batch(), recomputed_answers={fingerprint: "84"})
    assert "answer_recomputation_mismatch" in codes(result)
    result = admit(batch(), recomputed_answers={})
    assert "answer_not_recomputed" in codes(result)
    result = verify_generated_batch(
        GENERATOR, batch(), existing_fingerprints=set(), canonical_ku_ids=CANONICAL
    )
    assert "recomputation_missing" in codes(result)
    # numeric tolerance: 85.0 recomputed vs "85" declared passes
    assert admit(batch(), recomputed_answers={fingerprint: "85.0"})["passed"]


def test_no_solver_needs_named_human_answer_reviewer():
    gen = dict(GENERATOR, solver=None)
    result = verify_generated_batch(
        gen, batch(), existing_fingerprints=set(), canonical_ku_ids=CANONICAL
    )
    assert "answer_check_missing" in codes(result)
    result = verify_generated_batch(
        gen,
        batch(),
        existing_fingerprints=set(),
        canonical_ku_ids=CANONICAL,
        human_answer_reviewer="teacher-zhang",
    )
    assert result["passed"]


def test_generated_cannot_self_approve():
    assert "generated_not_draft" in codes(admit(batch(status="approved")))
    assert "self_approval" in codes(admit(batch(reviewer="oral-arith")))
    assert admit(batch(status="pending_review", reviewer="teacher-zhang"))["passed"]


# ── G1 q5 deficit-only top-up ─────────────────────────────────────────────


def test_deficit_topup_passes_at_deficit():
    request = {
        "ku_id": "ku-add-2digit",
        "type": "calculation",
        "target_count": 20,
        "current_count": 13,
        "requested_count": 7,
    }
    assert verify_deficit_topup(request)["passed"]


def test_deficit_topup_rejects_overgeneration_and_unbounded():
    request = {
        "ku_id": "ku-add-2digit",
        "type": "calculation",
        "target_count": 20,
        "current_count": 13,
        "requested_count": 8,
    }
    assert "exceeds_deficit" in codes(verify_deficit_topup(request))
    request = {
        "ku_id": "ku-add-2digit",
        "type": "calculation",
        "current_count": 13,
        "requested_count": 7,
    }
    assert "invalid_count" in codes(verify_deficit_topup(request))
    request = {
        "ku_id": "ku-add-2digit",
        "type": "calculation",
        "target_count": 20,
        "current_count": 20,
        "requested_count": 1,
    }
    assert "exceeds_deficit" in codes(verify_deficit_topup(request))


# ── G2 incentive ledger isolation ─────────────────────────────────────────

ENTRY = {
    "entry_id": "e1",
    "user_id": "u1",
    "reason": "daily_done",
    "ref": "2026-12-14",
    "amount": 10,
}


def test_ledger_append_passes():
    assert verify_ledger_append([], [dict(ENTRY)])["passed"]
    assert verify_ledger_append(
        [dict(ENTRY)], [dict(ENTRY, entry_id="e2", ref="2026-12-15")]
    )["passed"]


def test_ledger_double_pay_rejected():
    result = verify_ledger_append([dict(ENTRY)], [dict(ENTRY, entry_id="e2")])
    assert "duplicate_settlement" in codes(result)
    result = verify_ledger_append([], [dict(ENTRY), dict(ENTRY, entry_id="e2")])
    assert "duplicate_settlement" in codes(result)
    result = verify_ledger_append([dict(ENTRY)], [dict(ENTRY)])
    assert "duplicate_entry" in codes(result)


def test_ledger_is_append_only():
    result = verify_ledger_append([dict(ENTRY)], [dict(ENTRY, amount=99)])
    assert "ledger_mutation" in codes(result)
    result = verify_ledger_append(
        [dict(ENTRY)],
        [dict(ENTRY, entry_id="e2", ref="x", deleted=True)],
    )
    assert "ledger_mutation" in codes(result)


def test_compensating_entry_must_reverse_exactly():
    fix = dict(
        ENTRY,
        entry_id="e2",
        reason="correction",
        ref="fix-e1",
        amount=-10,
        compensates="e1",
    )
    assert verify_ledger_append([dict(ENTRY)], [fix])["passed"]
    bad = dict(fix, amount=-5)
    assert "compensation_not_opposite" in codes(
        verify_ledger_append([dict(ENTRY)], [bad])
    )
    unknown = dict(fix, compensates="nope")
    assert "compensates_unknown" in codes(
        verify_ledger_append([dict(ENTRY)], [unknown])
    )


def test_mastery_isolation_passes_on_evidence_basis():
    for basis in ("direct_accuracy", "bkt", "fsrs"):
        assert verify_mastery_isolation({"basis": basis})["passed"]


def test_incentive_never_backs_mastery():
    assert "incentive_as_mastery_basis" in codes(
        verify_mastery_isolation({"basis": "points"})
    )
    assert "basis_not_allowed" in codes(
        verify_mastery_isolation({"basis": "ai_assisted"})
    )
    assert "missing_basis" in codes(verify_mastery_isolation({}))
    result = verify_mastery_isolation({"basis": "bkt", "evidence": {"badge": "star"}})
    assert "incentive_in_evidence" in codes(result)
    result = verify_mastery_isolation({"basis": "bkt", "streak": 7})
    assert "incentive_in_mastery_record" in codes(result)


def test_incentive_not_phrased_as_mastery():
    result = verify_mastery_isolation(
        {"basis": "bkt", "claim": "badge unlocked, addition mastered"}
    )
    assert "incentive_phrased_as_mastery" in codes(result)
    result = verify_mastery_isolation(
        {"basis": "bkt", "claim_type": "mastery", "incentive_ref": "badge-3"}
    )
    assert "incentive_typed_as_mastery" in codes(result)
    assert verify_mastery_isolation(
        {"basis": "bkt", "claim": "addition mastered on delayed retest"}
    )["passed"]


# ── G3 age scan ───────────────────────────────────────────────────────────

PROVENANCE = {
    "source": "mneme-internal",
    "version": "1",
    "reviewed_by": "teacher-zhang",
}
ITEM = {"item_id": "q1", "stem": "小明有 3 个苹果", "answer": "3"}


def test_age_scan_passes_clean_content():
    result = verify_age_scan([ITEM], wordlist=["赌博"], wordlist_provenance=PROVENANCE)
    assert result["passed"]


def test_age_scan_hit_blocks_pending_review():
    item = dict(ITEM, stem="下面哪个词和赌博有关")
    result = verify_age_scan([item], wordlist=["赌博"], wordlist_provenance=PROVENANCE)
    assert "age_scan_hit" in codes(result)
    item = dict(ITEM, answer="赌博")
    result = verify_age_scan([item], wordlist=["赌博"], wordlist_provenance=PROVENANCE)
    assert "age_scan_hit" in codes(result)


def test_age_scan_override_needs_named_reviewer():
    item = dict(ITEM, stem="下面哪个词和赌博有关")
    result = verify_age_scan(
        [item],
        wordlist=["赌博"],
        wordlist_provenance=PROVENANCE,
        overrides={
            "q1": {
                "reviewer": "teacher-zhang",
                "reason": "anti-gambling education context, grade 6",
            }
        },
    )
    assert result["passed"]
    result = verify_age_scan(
        [item],
        wordlist=["赌博"],
        wordlist_provenance=PROVENANCE,
        overrides={"q1": {"reason": "looks fine"}},
    )
    assert "override_unnamed" in codes(result)
    assert "age_scan_hit" in codes(result)


def test_age_scan_wordlist_discipline():
    assert "wordlist_missing" in codes(verify_age_scan([ITEM]))
    assert "wordlist_empty" in codes(
        verify_age_scan([ITEM], wordlist=[], wordlist_provenance=PROVENANCE)
    )
    assert "wordlist_provenance_missing" in codes(
        verify_age_scan([ITEM], wordlist=["赌博"])
    )
    assert verify_age_scan([ITEM], wordlist="starter")["passed"]
    assert len(STARTER_AGE_WORDLIST) < 33  # starter set, not the upstream list


def test_grade_type_coverage():
    assert verify_grade_type_coverage({"1:calculation": 10, "2:calculation": 5})[
        "passed"
    ]
    result = verify_grade_type_coverage({"1:calculation": 10, "2:calculation": 0})
    assert "coverage_cell_empty" in codes(result)
    result = verify_grade_type_coverage(
        {"2:calculation": 0},
        waivers={
            "2:calculation": {
                "reviewer": "teacher-zhang",
                "reason": "no column arithmetic in grade 2 term 1",
            }
        },
    )
    assert result["passed"]
    assert "coverage_missing" in codes(verify_grade_type_coverage({}))
