"""Visualize G1–G5 嫁接测试（纯函数，无 DB、无网络、无 LLM）。

G1 叙事声明审计、G2 真实世界接地、G3 双验证器＋SHA-256 评审封印、
G4 tryOut 微挑战、G5 故障植入线束。
"""

from __future__ import annotations

import copy

import pytest

from services.fault_planting import (
    check_look_metrics,
    example_look_spec,
    run_fault_planting,
    run_standard_catalog,
    standard_fault_catalog,
)
from services.learner_evidence import verify_evidence_chain
from services.narration_audit import (
    MAX_REVIEW_ROUNDS,
    build_review_brief,
    check_arithmetic,
    example_derailleur_failure_page,
    example_narration_page,
    example_real_world_grounding,
    example_review_brief_and_seal,
    example_tryout,
    numbers_in,
    reevaluate_tryout,
    stamp_of,
    tryout_check_passes,
    tryout_to_evidence_sample,
    verify_narration_claims,
    verify_real_world_grounding,
    verify_review_seal,
    verify_tryout,
    _matches_number,
)


def _codes(result):
    return {i["code"] for i in result["issues"]}


def _page(**overrides):
    page = example_narration_page()
    page.update(overrides)
    return page


# ── G1 · numbers in text ────────────────────────────────────────────────────


def test_numbers_digits_and_words_and_chinese():
    assert [n["value"] for n in numbers_in("Cage angle 37°")] == [37.0]
    assert [n["value"] for n in numbers_in("The gear has seventy-five teeth.")] == [
        75.0
    ]
    assert [n["value"] for n in numbers_in("限位螺丝长七十五毫米。")] == [75.0]
    # A digit glued to CJK text still counts ("长73毫米" must not slip past).
    assert [n["value"] for n in numbers_in("限位螺丝长73毫米。")] == [73.0]
    # "千万不要" is not ten million: the numeral run is not followed by a
    # measure word or punctuation, so it is not a quantity.
    assert numbers_in("千万不要这样做。") == []
    # "one" / "two" in ordinary prose are not quantities (upstream rule).
    assert numbers_in("one of the two cages") == []


def test_numbers_hedges():
    assert numbers_in("about 73 mm")[0]["hedge"] == "approx"
    assert numbers_in("at least 70 mm")[0]["hedge"] == "atleast"
    assert numbers_in("at most 80 mm")[0]["hedge"] == "atmost"
    assert numbers_in("37 度左右")[0]["hedge"] == "approx"
    assert numbers_in("73 mm")[0]["hedge"] is None


def test_hedge_direction_rules():
    approx = {"value": 73.0, "step": 1.0, "hedge": "approx"}
    assert _matches_number(approx, 73.0)
    assert not _matches_number({**approx, "value": 80.0}, 73.0)
    atleast = {"value": 70.0, "step": 1.0, "hedge": "atleast"}
    assert _matches_number(atleast, 73.0)  # 70 is a valid lower bound for 73
    assert not _matches_number({**atleast, "value": 80.0}, 73.0)
    atmost = {"value": 80.0, "step": 1.0, "hedge": "atmost"}
    assert _matches_number(atmost, 73.0)  # 80 is a valid upper bound for 73
    assert not _matches_number({**atmost, "value": 60.0}, 73.0)


def test_arithmetic_sums_exact_products_may_round():
    good = [{"where": "step:3", "text": "29 + 12 − 5 − 10 = 26 mm."}]
    assert check_arithmetic(good)["checked"] == 1
    assert check_arithmetic(good)["problems"] == []
    bad = [{"where": "step:3", "text": "29 + 12 − 5 − 10 = 27 mm."}]
    assert len(check_arithmetic(bad)["problems"]) == 1
    assert "27" in check_arithmetic(bad)["problems"][0]
    product = [{"where": "step:1", "text": "3 × 4 = 12 teeth."}]
    assert check_arithmetic(product)["problems"] == []
    # Products use interval arithmetic on the printed precision: 3 × 4
    # spans 8.75–15.75, so 11 is inside the tolerance and 20 is outside it.
    assert (
        check_arithmetic([{"where": "step:1", "text": "3 × 4 = 11 teeth."}])["problems"]
        == []
    )
    assert (
        len(
            check_arithmetic([{"where": "step:1", "text": "3 × 4 = 20 teeth."}])[
                "problems"
            ]
        )
        == 1
    )
    mod = [{"where": "step:1", "text": "17 mod 5 = 2."}]
    assert check_arithmetic(mod)["problems"] == []
    assert (
        len(
            check_arithmetic([{"where": "step:1", "text": "17 mod 5 = 3."}])["problems"]
        )
        == 1
    )


# ── G1 · the gate ───────────────────────────────────────────────────────────


def test_clean_narration_page_passes():
    result = verify_narration_claims(example_narration_page())
    assert result["passed"] is True
    assert result["issues"] == []
    assert result["review"] == "current"
    assert all(v in ("pass", "not_applicable") for v in result["gates"].values())


def test_derailleur_failure_page_locks_each_failure_code():
    result = verify_narration_claims(example_derailleur_failure_page())
    assert result["passed"] is False
    codes = _codes(result)
    # Heading 60° vs readout 37°; intro 75 mm vs Details 73 mm.
    assert "number_not_in_model" in codes
    # The narration says the spring swings the cage forward; the model says back.
    assert "claim_failed" in codes
    # The shares do not add up: 29 + 12 − 5 − 10 is 26, not 27.
    assert "arithmetic_mismatch" in codes
    # Limit screws deferred with no reason, and Details never says so.
    assert "coverage_deferred_without_reason" in codes
    assert "coverage_deferred_unstated" in codes
    # The text was edited after the independent review.
    assert "review_stale" in codes
    assert result["gates"]["numbers"] == "fail"
    assert result["gates"]["arithmetic"] == "fail"
    assert result["gates"]["claims"] == "fail"
    assert result["gates"]["coverage"] == "fail"
    assert result["gates"]["review"] == "fail"


def test_claim_not_on_page():
    page = _page()
    page["claims"] = [
        dict(page["claims"][0], text="The cage spring pulls the cage sideways.")
    ]
    result = verify_narration_claims(page)
    assert "claim_not_on_page" in _codes(result)


def test_coverage_too_little_taught():
    page = _page()
    topics = copy.deepcopy(page["coverage"]["topics"])
    for t in topics[1:]:
        t["where"] = "deferred"
        t["why"] = "covered in the advanced page"
    page["coverage"]["topics"] = topics
    page["details"] = (
        "This page covers the cage angle. Limit screws, chain tension and "
        "spring direction are deferred to the advanced page."
    )
    page["review"] = dict(page["review"], stamp=stamp_of(page["texts"], page["claims"]))
    result = verify_narration_claims(page)
    assert "coverage_too_little_taught" in _codes(result)
    assert "coverage_deferred_without_reason" not in _codes(result)


def test_review_self_and_missing():
    page = _page()
    page["review"] = dict(page["review"], reviewer="builder")
    assert "review_not_independent" in _codes(verify_narration_claims(page))
    page = _page()
    del page["review"]
    assert "missing_review" in _codes(verify_narration_claims(page))


def test_review_open_finding_blocks():
    page = _page()
    page["review"] = dict(
        page["review"],
        findings=[{"severity": "blocker", "finding": "60° in the heading is wrong"}],
    )
    assert "review_open_finding" in _codes(verify_narration_claims(page))
    page["review"] = dict(
        page["review"],
        findings=[
            {
                "severity": "blocker",
                "finding": "60° in the heading is wrong",
                "fixed": True,
            }
        ],
    )
    assert verify_narration_claims(page)["passed"] is True


def test_ledger_gate_fail_closed():
    page = _page()
    page["source_ledger"] = {"rows": []}
    # No ledger_check injected: a ledger-carrying page fails, never passes silently.
    assert "ledger_gate_unavailable" in _codes(verify_narration_claims(page))
    # A ledger_check returning plain False must still fail the gate.
    assert "ledger_failed" in _codes(
        verify_narration_claims(page, ledger_check=lambda _l: False)
    )
    # A dict-shaped failure also fails, with the message carried through.
    failed = {"passed": False, "issues": [{"message": "row L01 has no source"}]}
    result = verify_narration_claims(page, ledger_check=lambda _l: failed)
    assert "ledger_failed" in _codes(result)
    assert any("no source" in i["message"] for i in result["issues"])
    # A passing ledger passes the gate.
    assert (
        verify_narration_claims(
            page, ledger_check=lambda _l: {"passed": True, "issues": []}
        )["passed"]
        is True
    )


def test_citations_go_through_the_single_source():
    page = _page()
    page["refs"] = [{"kind": "ku", "id": "ku-projectile"}]
    result = verify_narration_claims(
        page,
        known_ku_ids={"ku-projectile"},
        known_textbook_ids={"tb-renjiao-physics-bx1"},
    )
    assert result["gates"]["citations"] == "pass"
    page["refs"] = [{"kind": "ku", "id": "ku-nope"}]
    result = verify_narration_claims(
        page,
        known_ku_ids={"ku-projectile"},
        known_textbook_ids={"tb-renjiao-physics-bx1"},
    )
    assert "citation_failed" in _codes(result)


# ── G2 · real-world grounding ───────────────────────────────────────────────


def _grounding(**overrides):
    spec = example_real_world_grounding()
    spec.update(overrides)
    return spec


def test_grounding_clean_passes():
    result = verify_real_world_grounding(example_real_world_grounding())
    assert result["passed"] is True
    assert result["issues"] == []
    assert all(result["gates"].values())


def test_grounding_subject_kind_and_name():
    spec = _grounding(subject={"kind": "diagram", "name": "demo derailleur"})
    assert "bad_subject_kind" in _codes(verify_real_world_grounding(spec))
    spec = _grounding(subject={"kind": "machine", "name": "  "})
    assert "bad_subject_name" in _codes(verify_real_world_grounding(spec))


def test_grounding_placement_and_symmetry():
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["placement"] = []
    assert "placement_missing" in _codes(verify_real_world_grounding(spec))
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    del spec["verified_architecture"]["asymmetry"]
    assert "asymmetry_missing" in _codes(verify_real_world_grounding(spec))
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["symmetric"] = True
    assert "symmetry_unverified" in _codes(verify_real_world_grounding(spec))
    spec["verified_architecture"]["symmetry_source"] = "Shimano dealer manual"
    assert verify_real_world_grounding(spec)["passed"] is True


def test_grounding_paths():
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["flow_paths"] = []
    spec["verified_architecture"]["load_paths"] = []
    assert "paths_missing" in _codes(verify_real_world_grounding(spec))
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["flow_paths"] = [
        {"name": "chain path", "steps": ["only one step"]}
    ]
    assert "path_too_short" in _codes(verify_real_world_grounding(spec))


def test_grounding_canonical_numbers():
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["canonical_numbers"] = spec["verified_architecture"][
        "canonical_numbers"
    ][:2]
    assert "bad_canonical_count" in _codes(verify_real_world_grounding(spec))
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["canonical_numbers"][0]["value"] = 999
    assert "canonical_number_not_in_model" in _codes(verify_real_world_grounding(spec))


def test_grounding_canonical_refs_resolve():
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["canonical_numbers"][0]["refs"] = [
        {"kind": "ku", "id": "ku-projectile"}
    ]
    result = verify_real_world_grounding(
        spec,
        known_ku_ids={"ku-projectile"},
        known_textbook_ids={"tb-renjiao-physics-bx1"},
    )
    assert result["passed"] is True
    spec["verified_architecture"]["canonical_numbers"][0]["refs"] = [
        {"kind": "ku", "id": "ku-nope"}
    ]
    result = verify_real_world_grounding(
        spec,
        known_ku_ids={"ku-projectile"},
        known_textbook_ids={"tb-renjiao-physics-bx1"},
    )
    assert "citation_failed" in _codes(result)


def test_grounding_header_note_and_memory():
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    del spec["verified_architecture"]["note"]
    assert "architecture_note_missing" in _codes(verify_real_world_grounding(spec))
    spec = _grounding(guessed_from_memory=True)
    assert "guessed_from_memory" in _codes(verify_real_world_grounding(spec))
    spec = _grounding()
    spec["verified_architecture"] = copy.deepcopy(spec["verified_architecture"])
    spec["verified_architecture"]["note"] = (
        "VERIFIED_ARCHITECTURE: some other device — cage angle 37 deg."
    )
    assert "architecture_note_missing_subject" in _codes(
        verify_real_world_grounding(spec)
    )


# ── G3 · review brief + seal ────────────────────────────────────────────────


def _seal(**overrides):
    _brief, review, html, model, shots = example_review_brief_and_seal()
    review.update(overrides)
    return review, html, model, shots


def test_brief_names_two_independent_verifiers_and_caps_rounds():
    brief, _review, _html, _model, _shots = example_review_brief_and_seal()
    assert brief["reviewer_required"] == "independent"
    assert set(brief["verifier_briefs"]) == {"concept_physics", "visual_design"}
    assert brief["expected_shots"] == [
        "step0-light.png",
        "step0-dark.png",
        "mid-focus.png",
        "final-step.png",
    ]
    assert brief["max_rounds"] == MAX_REVIEW_ROUNDS == 2
    assert build_review_brief("x", html="<p/>", round_no=5)["round"] == 2


def test_seal_clean_passes():
    review, html, model, shots = _seal()
    result = verify_review_seal(review, html=html, model=model, shots=shots)
    assert result["passed"] is True
    assert result["review"] == "current"
    assert all(result["gates"].values())


def test_seal_stale_hash():
    review, html, model, shots = _seal()
    result = verify_review_seal(
        review, html="<html><body>edited</body></html>", model=model, shots=shots
    )
    assert "hash_mismatch" in _codes(result)
    assert result["review"] == "stale"
    review, html, model, shots = _seal()
    review["model_sha256"] = "0" * 64
    assert "hash_mismatch" in _codes(
        verify_review_seal(review, html=html, model=model, shots=shots)
    )
    review, html, model, shots = _seal()
    del review["html_sha256"]
    assert "missing_hash" in _codes(
        verify_review_seal(review, html=html, model=model, shots=shots)
    )


def test_seal_self_review_does_not_count():
    review, html, model, shots = _seal(reviewer="builder")
    result = verify_review_seal(review, html=html, model=model, shots=shots)
    assert "review_not_independent" in _codes(result)
    assert result["review"] == "invalid"


def test_seal_open_blocker_blocks_nit_does_not():
    review, html, model, shots = _seal(
        findings=[{"severity": "blocker", "finding": "the 60° heading is wrong"}]
    )
    assert "open_blocker" in _codes(
        verify_review_seal(review, html=html, model=model, shots=shots)
    )
    review, html, model, shots = _seal(
        findings=[{"severity": "nit", "finding": "a label could be bolder"}]
    )
    assert (
        verify_review_seal(review, html=html, model=model, shots=shots)["passed"]
        is True
    )
    review, html, model, shots = _seal(
        findings=[
            {
                "severity": "blocker",
                "finding": "the 60° heading is wrong",
                "resolved": True,
                "response": "heading fixed to 37° in round 2",
            }
        ]
    )
    assert (
        verify_review_seal(review, html=html, model=model, shots=shots)["passed"]
        is True
    )


def test_seal_round_cap_and_failed_check():
    review, html, model, shots = _seal(round=3)
    assert "review_rounds_exceeded" in _codes(
        verify_review_seal(review, html=html, model=model, shots=shots)
    )
    review, html, model, shots = _seal(checks={"conceptual": "fail", "visual": "pass"})
    assert "review_check_failed" in _codes(
        verify_review_seal(review, html=html, model=model, shots=shots)
    )


# ── G4 · tryOut ─────────────────────────────────────────────────────────────


def test_tryout_clean_passes():
    spec, sim = example_tryout()
    result = verify_tryout(spec, sim=sim)
    assert result["passed"] is True
    assert result["issues"] == []
    assert all(result["gates"].values())


def test_tryout_unknown_sim_key_and_dom_reference():
    spec, sim = example_tryout()
    spec = copy.deepcopy(spec)
    spec["check"] = {"kind": "gte", "path": "thrust_n", "value": 100}
    assert "check_references_unknown_sim_key" in _codes(verify_tryout(spec, sim=sim))
    spec = copy.deepcopy(spec)
    spec["check"] = {"kind": "equals", "path": "document.title", "value": "x"}
    assert "check_references_dom_state" in _codes(verify_tryout(spec, sim=sim))


def test_tryout_verified_mark_needs_a_pass():
    spec, sim = example_tryout()
    failing_sim = {"bypass_ratio": 1, "throttle_pct": 50, "core_push_pct": 20}
    assert "verified_without_pass" in _codes(verify_tryout(spec, sim=failing_sim))


def test_tryout_auto_pause_and_reevaluate_flags():
    spec, sim = example_tryout()
    spec = copy.deepcopy(spec)
    spec["auto_pause"] = False
    assert "auto_pause_missing" in _codes(verify_tryout(spec, sim=sim))
    spec = copy.deepcopy(spec)
    spec["reevaluate_on_change"] = False
    assert "reevaluate_missing" in _codes(verify_tryout(spec, sim=sim))


def test_reevaluate_recomputes_the_verdict():
    spec, sim = example_tryout()
    assert tryout_check_passes(spec, sim) == (True, None)
    assert reevaluate_tryout(spec, sim)["verified"] is True
    dragged = {"bypass_ratio": 1, "throttle_pct": 50, "core_push_pct": 20}
    assert tryout_check_passes(spec, dragged)[0] is False
    assert reevaluate_tryout(spec, dragged)["verified"] is False
    # A variant change re-runs the same check against the new sim.
    assert reevaluate_tryout(spec, sim, variant="fighter")["verified"] is True


def test_tryout_to_evidence_sample_shape():
    spec, sim = example_tryout()
    sample = tryout_to_evidence_sample(
        spec, sim, phase="immediate", evidence_location="demo/page/tryout"
    )
    assert sample["phase"] == "immediate"
    assert sample["outcome"] == "pass"
    assert set(sample) == {
        "phase",
        "task",
        "independent_result",
        "outcome",
        "evidence_location",
    }
    failing = {"bypass_ratio": 1, "throttle_pct": 50, "core_push_pct": 20}
    assert (
        tryout_to_evidence_sample(
            spec, failing, phase="baseline", evidence_location="demo/page/tryout"
        )["outcome"]
        == "fail"
    )
    with pytest.raises(ValueError):
        tryout_to_evidence_sample(spec, sim, phase="nope", evidence_location="x")


def test_tryout_samples_form_a_valid_evidence_chain():
    """A tryOut is a baseline/immediate sample under byoungd G1's four time
    points — the same samples must pass the evidence-chain gate."""
    spec, sim = example_tryout()
    samples = {}
    for phase in ("baseline", "immediate", "delayed", "transfer"):
        samples[phase] = tryout_to_evidence_sample(
            spec, sim, phase=phase, evidence_location="demo/page/tryout"
        )
    samples["baseline"]["tools_used"] = []
    samples["immediate"]["conditions"] = "fighter variant, throttle slider"
    samples["delayed"]["delay_days"] = 2
    samples["delayed"]["prompts_removed"] = ["success hint"]
    samples["transfer"]["changed_condition"] = "material"
    samples["transfer"]["changed"] = ["material"]
    chain = {
        "question": "At 1:1 bypass and 90% throttle, does the core jet take over thrust?",
        "completion_standard": "tryOut check passes against the sim",
        "samples": samples,
        "statements": {
            "fact": ["At bypass 1 and throttle 95 the check passes."],
            "explanation": ["The core jet delivers the thrust at high throttle."],
            "hypothesis": ["Lower bypass always raises core share."],
            "cannot_conclude": "One sim run cannot conclude real-engine behaviour.",
        },
        "decision": {
            "verdict": "continue",
            "next_minimal_task": "Try the same check at bypass 2.",
            "next_review_date": "2026-12-07",
            "one_changed_condition": "material",
        },
    }
    result = verify_evidence_chain(chain)
    assert result["passed"] is True, result["issues"]


# ── G5 · fault planting ─────────────────────────────────────────────────────


def test_standard_catalog_catches_every_fault():
    report = run_standard_catalog()
    assert report["passed"] is True
    assert report["faults_total"] == 31
    assert report["faults_caught"] == 31
    for name, plan_report in report["gates"].items():
        assert plan_report["clean_passed"] is True, name
        assert plan_report["faults_caught"] == plan_report["faults_total"], name


def test_fault_planting_plan_is_invalid_when_clean_fails():
    def bad_gate(_spec):
        return {"passed": False, "issues": [{"code": "always_fails"}]}

    report = run_fault_planting(
        {
            "gate_name": "bad-gate",
            "gate_fn": bad_gate,
            "clean_spec": {"x": 1},
            "faults": [
                {
                    "id": "f1",
                    "mutate": lambda s: s.update({"x": 2}),
                    "expect_codes": ["always_fails"],
                }
            ],
        }
    )
    assert report["clean_passed"] is False
    assert report["passed"] is False


def test_fault_planting_missed_code_is_not_caught():
    report = run_fault_planting(
        {
            "gate_name": "narration",
            "gate_fn": verify_narration_claims,
            "clean_spec": example_narration_page,
            "faults": [
                {
                    "id": "wrong-code",
                    "mutate": lambda s: s["texts"].append(
                        {"where": "step:4", "text": "The gear has 99 teeth."}
                    ),
                    "expect_codes": ["some_code_that_never_appears"],
                }
            ],
        }
    )
    assert report["faults_caught"] == 0
    assert report["results"][0]["missing_codes"] == ["some_code_that_never_appears"]


def test_look_reference_thresholds():
    assert check_look_metrics(example_look_spec())["passed"] is True
    clean = example_look_spec()
    # Boundary values: 1.0 px turn error passes, 1.1 fails; 12% span passes.
    spec = copy.deepcopy(clean)
    spec["parts"][0]["turn_error_px"] = 1.0
    assert check_look_metrics(spec)["passed"] is True
    spec["parts"][0]["turn_error_px"] = 1.1
    assert "look_turn_error" in {i["code"] for i in check_look_metrics(spec)["issues"]}
    spec = copy.deepcopy(clean)
    spec["parts"][0]["span_pct"] = 12
    assert check_look_metrics(spec)["passed"] is True
    spec["parts"][0]["span_pct"] = 11
    assert "look_small_subject" in {
        i["code"] for i in check_look_metrics(spec)["issues"]
    }
    # Each of the nine upstream look faults has its own code in the catalog.
    assert {f["id"] for f in standard_fault_catalog()["look"]["faults"]} == {
        "turn",
        "turn-error",
        "flat",
        "pale",
        "still",
        "small",
        "leader-long",
        "leader-cross",
        "cover",
    }
