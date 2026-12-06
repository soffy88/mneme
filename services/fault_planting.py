"""故障植入验证法（Visualize 方法的 Mneme 干净重做）。

方法来源：Aaryan1524/Visualize v3.2.0（MIT，Copyright (c) 2026 Aaryan）：
- references/verify.md：`pnpm verify:controls` 植入 34 个故障，要求每个都被
  抓到、两个干净夹具通过；改了 kit 或检查后必跑。
- scripts/plant-look.mjs：植入 9 类外观故障（turn、turn-error、flat、pale、
  still、small、leader-long、leader-cross、cover），要求对应失败行出现且
  干净页不误报。

本模块不是一道新门禁，而是一套变异/故障植入测试线束：它拿已有的 Mneme
门禁（叙事声明审计、物理 G1、铜匠事实表、动态图）做被测对象，往干净的
spec 里植入故障，要求每个故障都被抓到（门禁不过、且出现预期的 issue
code），干净夹具通过且无误报。

外观故障对照的是本模块内的 check_look_metrics——它复现上游 look.mjs
的阈值（校准表见上游 references/verify.md），是参考实现，不是生产门禁；
把 look 检查升格进 verify_interactive_page 是后续工作，本次不做，报告
里如实写明。

本模块是纯函数，无 DB、无网络、无 LLM。零迁移。
"""

from __future__ import annotations

import copy
from typing import Any, Mapping

from services.dynamic_figure import example_dynamic_figure, verify_dynamic_figure
from services.fact_table import example_fact_table, verify_fact_table
from services.narration_audit import (
    example_narration_page,
    verify_narration_claims,
)
from services.physics_contracts import verify_physics_content_admission

# ── look metrics: reference implementation of upstream look thresholds ─────
# Thresholds sit below the worst value on the pages that look right
# (upstream calibration table). This is a reference evaluator for the
# fault-planting harness, NOT a production Mneme gate.

LOOK_FAULTS = [
    "turn",
    "turn-error",
    "flat",
    "pale",
    "still",
    "small",
    "leader-long",
    "leader-cross",
    "cover",
]


def check_look_metrics(look: object) -> dict[str, Any]:
    """Reference evaluator for the upstream look checks.

    ``look`` is {"parts": [...], "leaders": [...], "camera": {...}}:
    - part: id, lit, subject, turn_deg, turn_budgeted, turn_error_px,
      top_lightness, side_lightness, stage_lightness, span_pct, covered_pct
    - leader: id, length_pct, crosses_pct
    - camera: same_framing_run
    Thresholds (upstream): turn error > 1.0 px; top/side lightness gap
    < 0.04 (flat); top vs stage < 0.02 (pale); same-framing run > 4;
    subject span < 12% of the stage's shorter side; leader > 80% of the
    stage's shorter side; leader crossing > 25%; a lit part covered >= 95%
    (first-hit under 5%) is a covered focus.
    """
    issues: list[dict[str, str]] = []

    def fail(field: str, code: str, message: str) -> None:
        issues.append(
            {"gate": "look", "field": field, "code": code, "message": message}
        )

    if not isinstance(look, Mapping):
        return {
            "passed": False,
            "issues": [
                {
                    "gate": "look",
                    "field": "",
                    "code": "not_an_object",
                    "message": "look spec must be an object",
                }
            ],
        }
    for part in look.get("parts") or []:
        if not isinstance(part, Mapping):
            continue
        pid = str(part.get("id", "?"))
        if part.get("turn_deg", 0) and not part.get("turn_budgeted"):
            fail(
                f"parts.{pid}",
                "look_unbudgeted_turn",
                f'part "{pid}" turns a thick solid without its error budget',
            )
        if (
            isinstance(part.get("turn_error_px"), (int, float))
            and part["turn_error_px"] > 1.0
        ):
            fail(
                f"parts.{pid}",
                "look_turn_error",
                f'part "{pid}" is drawn with a turn error of '
                f"{part['turn_error_px']} px, over 1 px",
            )
        if part.get("lit"):
            top = part.get("top_lightness")
            side = part.get("side_lightness")
            stage = part.get("stage_lightness")
            if isinstance(top, (int, float)) and isinstance(side, (int, float)):
                if abs(float(top) - float(side)) < 0.04:
                    fail(
                        f"parts.{pid}",
                        "look_flat",
                        f'"{pid}" shows its top and sides '
                        f"{abs(float(top) - float(side)):.3f} apart in lightness, under 0.04",
                    )
            if isinstance(top, (int, float)) and isinstance(stage, (int, float)):
                if abs(float(top) - float(stage)) < 0.02:
                    fail(
                        f"parts.{pid}",
                        "look_pale",
                        f'"{pid}" is lit but its top is '
                        f"{abs(float(top) - float(stage)):.3f} in lightness from "
                        "the stage, under 0.02",
                    )
            if part.get("subject") and isinstance(part.get("span_pct"), (int, float)):
                if float(part["span_pct"]) < 12:
                    fail(
                        f"parts.{pid}",
                        "look_small_subject",
                        f'the step is about "{pid}", which spans '
                        f"{part['span_pct']}% of the stage's shorter side, under 12%",
                    )
            if (
                isinstance(part.get("covered_pct"), (int, float))
                and float(part["covered_pct"]) >= 95
            ):
                fail(
                    f"parts.{pid}",
                    "look_covered_focus",
                    f'"{pid}" is lit but {part["covered_pct"]}% of it is covered',
                )
    for leader in look.get("leaders") or []:
        if not isinstance(leader, Mapping):
            continue
        lid = str(leader.get("id", "?"))
        if (
            isinstance(leader.get("length_pct"), (int, float))
            and float(leader["length_pct"]) > 80
        ):
            fail(
                f"leaders.{lid}",
                "look_leader_long",
                f'the leader of "{lid}" is {leader["length_pct"]}% of the '
                "stage's shorter side, over 80%",
            )
        if (
            isinstance(leader.get("crosses_pct"), (int, float))
            and float(leader["crosses_pct"]) > 25
        ):
            fail(
                f"leaders.{lid}",
                "look_leader_cross",
                f'the leader of "{lid}" crosses a lit part for '
                f"{leader['crosses_pct']}%, over 25%",
            )
    camera = look.get("camera") or {}
    if isinstance(camera, Mapping) and isinstance(camera.get("same_framing_run"), int):
        if camera["same_framing_run"] > 4:
            fail(
                "camera",
                "look_same_framing",
                f"steps show the same framing {camera['same_framing_run']} in a row, over 4",
            )
    return {"passed": not issues, "issues": issues}


def example_look_spec() -> dict[str, Any]:
    """A clean look spec: every metric sits on the passing side of the
    upstream calibration table (worst passing values of the derailleur /
    bloom pages)."""
    return {
        "parts": [
            {
                "id": "guide-pulley",
                "lit": True,
                "subject": True,
                "turn_deg": 0,
                "turn_budgeted": False,
                "turn_error_px": 0.0,
                "top_lightness": 0.90,
                "side_lightness": 0.80,
                "stage_lightness": 0.70,
                "span_pct": 35,
                "covered_pct": 7,
            }
        ],
        "leaders": [{"id": "guide-pulley", "length_pct": 22, "crosses_pct": 0}],
        "camera": {"same_framing_run": 1, "frozen": False},
    }


# ── the harness ─────────────────────────────────────────────────────────────


def _normalize_gate_result(result: object) -> tuple[bool, set[str]]:
    """Read (passed, issue codes) from any Mneme gate result shape:
    a dict, a ValidationResult, or a PageCheck (gates dict)."""
    if isinstance(result, Mapping):
        passed = bool(result.get("passed"))
        codes = set()
        for item in result.get("issues") or []:
            if isinstance(item, Mapping):
                codes.add(str(item.get("code")))
            else:
                codes.add(str(getattr(item, "code", "")))
        return passed, codes
    if hasattr(result, "passed"):
        passed = bool(result.passed)
        codes = {
            str(getattr(item, "code", ""))
            for item in (getattr(result, "issues", None) or [])
        }
        return passed, codes
    if hasattr(result, "gates"):
        gates = getattr(result, "gates") or {}
        codes = {
            str(getattr(item, "code", ""))
            for item in (getattr(result, "issues", None) or [])
        }
        return bool(all(gates.values())), codes
    return False, set()


def run_fault_planting(plan: Mapping[str, Any]) -> dict[str, Any]:
    """Run one fault-planting plan against one gate.

    plan: {"gate_name", "gate_fn", "clean_spec" (value or zero-arg callable),
    "gate_kwargs", "faults": [{"id", "description", "mutate", "expect_codes"}]}.
    ``mutate`` takes the deep-copied clean spec and either mutates it in
    place or returns a new spec. A fault counts as caught only when the gate
    fails AND every expected code appears. The clean fixture must pass, or
    the whole plan is invalid.
    """
    gate_name = str(plan.get("gate_name", "?"))
    gate_fn = plan["gate_fn"]
    gate_kwargs = dict(plan.get("gate_kwargs") or {})
    clean = plan["clean_spec"]
    clean_spec = clean() if callable(clean) else copy.deepcopy(clean)
    clean_passed, clean_codes = _normalize_gate_result(
        gate_fn(clean_spec, **gate_kwargs)
    )
    results: list[dict[str, Any]] = []
    caught = 0
    for fault in plan.get("faults") or []:
        mutated = copy.deepcopy(clean_spec)
        returned = fault["mutate"](mutated)
        if isinstance(returned, Mapping):
            # A mutate may return a brand-new spec; a scalar/tuple return
            # (e.g. dict.pop's old value) is not a spec — keep the mutation.
            mutated = returned
        passed, codes = _normalize_gate_result(gate_fn(mutated, **gate_kwargs))
        expect = list(fault.get("expect_codes") or [])
        missing = [c for c in expect if c not in codes]
        is_caught = (not passed) and not missing
        if is_caught:
            caught += 1
        results.append(
            {
                "fault_id": fault.get("id"),
                "description": fault.get("description", ""),
                "caught": is_caught,
                "expected_codes": expect,
                "actual_codes": sorted(codes),
                "missing_codes": missing,
                "gate_passed": passed,
            }
        )
    faults = plan.get("faults") or []
    return {
        "passed": bool(clean_passed) and caught == len(faults),
        "gate_name": gate_name,
        "clean_passed": bool(clean_passed),
        "clean_codes": sorted(clean_codes),
        "faults_total": len(faults),
        "faults_caught": caught,
        "results": results,
    }


# ── standard fault catalog ──────────────────────────────────────────────────


def _physics_clean_spec() -> dict[str, Any]:
    """A passing physics admission spec (Mneme-written toy values, same
    shape as tests/test_physics_contracts.py)."""
    return {
        "ku_id": "ku-projectile",
        "stem": "A ball is thrown horizontally. Which statement is true?",
        "question_type": "single_choice",
        "options": {"A": "It speeds up horizontally.", "B": "It moves uniformly."},
        "refs": [
            {"kind": "ku", "id": "ku-projectile"},
            {"kind": "textbook", "id": "tb-renjiao-physics-bx1"},
        ],
        "formulas": [{"text": "x = v0 * t"}],
        "images": [{"role": "stem_figure", "status": "ok"}],
        "answer": {"value": "B"},
        "source_ledger": {
            "rows": [
                {
                    "id": "L01",
                    "claim": "Projectile horizontal motion is uniform.",
                    "shot": 0,
                    "label": "material",
                    "evidence": [
                        {
                            "source": "Renjiao physics textbook, chapter 5",
                            "tier": "T1",
                            "quote": "Horizontal motion is uniform linear motion.",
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
        },
        "curriculum_mapping": {
            "textbook_id": "tb-renjiao-physics-bx1",
            "chapter": "5",
            "standard_id": "std-phy-5",
            "reviewed_by": "reviewer",
        },
        "knowledge_label": {"ku_id": "ku-projectile", "reviewed_by": "reviewer"},
    }


def _set_text(spec: dict, where: str, new_text: str) -> None:
    for item in spec["texts"]:
        if item.get("where") == where:
            item["text"] = new_text


def standard_fault_catalog() -> dict[str, dict[str, Any]]:
    """Fault plans over the existing Mneme gates.

    Narration audit (9 faults, incl. the four documented derailleur
    failure modes), physics G1 (5), fact table (4), dynamic figure (4),
    look reference metrics (9, upstream plant-look.mjs)."""
    return {
        "narration_claims": {
            "gate_fn": verify_narration_claims,
            "clean_spec": example_narration_page,
            "gate_kwargs": {},
            "faults": [
                {
                    "id": "number_not_in_model",
                    "description": "a number with no model fact behind it",
                    "mutate": lambda s: s["texts"].append(
                        {"where": "step:4", "text": "The gear has 99 teeth."}
                    ),
                    "expect_codes": ["number_not_in_model"],
                },
                {
                    "id": "heading_readout_mismatch",
                    "description": "heading says 60 deg where the readout says 37",
                    "mutate": lambda s: _set_text(s, "heading", "Cage angle 60°"),
                    "expect_codes": ["number_not_in_model"],
                },
                {
                    "id": "intro_details_mismatch",
                    "description": "intro says 75 mm where Details says 73",
                    "mutate": lambda s: _set_text(
                        s, "intro", "The limit screw is 75 mm long."
                    ),
                    "expect_codes": ["number_not_in_model"],
                },
                {
                    "id": "reversed_direction_claim",
                    "description": "model direction flipped; the narration claim is false",
                    "mutate": lambda s: s["models"][0]["model"].__setitem__(
                        "spring_direction", "forward"
                    ),
                    "expect_codes": ["claim_failed"],
                },
                {
                    "id": "arithmetic_sum_wrong",
                    "description": "printed shares do not add up",
                    "mutate": lambda s: _set_text(
                        s, "step:3", "The shares add up: 29 + 12 − 5 − 10 = 27 mm."
                    ),
                    "expect_codes": ["arithmetic_mismatch"],
                },
                {
                    "id": "coverage_deferred_without_reason",
                    "description": "a core topic deferred with no reason",
                    "mutate": lambda s: s["coverage"]["topics"][1].update(
                        {"where": "deferred"}
                    ),
                    "expect_codes": ["coverage_deferred_without_reason"],
                },
                {
                    "id": "stale_review",
                    "description": "text edited after the independent review",
                    "mutate": lambda s: _set_text(
                        s, "intro", "The limit screw is 73 mm long. (revised)"
                    ),
                    "expect_codes": ["review_stale"],
                },
                {
                    "id": "missing_review",
                    "description": "no independent review at all",
                    "mutate": lambda s: s.pop("review"),
                    "expect_codes": ["missing_review"],
                },
                {
                    "id": "claim_not_on_page",
                    "description": "a claim whose sentence is not on the page",
                    "mutate": lambda s: s["claims"][0].__setitem__(
                        "text", "The cage spring pulls the cage sideways."
                    ),
                    "expect_codes": ["claim_not_on_page"],
                },
            ],
        },
        "physics_g1": {
            "gate_fn": verify_physics_content_admission,
            "clean_spec": _physics_clean_spec,
            "gate_kwargs": {
                "known_ku_ids": {"ku-projectile", "ku-pendulum"},
                "known_textbook_ids": {"tb-renjiao-physics-bx1"},
            },
            "faults": [
                {
                    "id": "image_only_formula",
                    "description": "formula is an image, not recomputable text",
                    "mutate": lambda s: s.__setitem__(
                        "formulas", [{"image_only": True}]
                    ),
                    "expect_codes": ["image_only_formula"],
                },
                {
                    "id": "unreviewed_label",
                    "description": "knowledge-point label without a reviewer",
                    "mutate": lambda s: s.__setitem__(
                        "knowledge_label", {"ku_id": "ku-projectile"}
                    ),
                    "expect_codes": ["missing_label_reviewer"],
                },
                {
                    "id": "label_mismatch",
                    "description": "label ku_id does not match the question ku_id",
                    "mutate": lambda s: s.__setitem__(
                        "knowledge_label",
                        {"ku_id": "ku-pendulum", "reviewed_by": "reviewer"},
                    ),
                    "expect_codes": ["label_mismatch"],
                },
                {
                    "id": "missing_ledger",
                    "description": "source ledger deleted",
                    "mutate": lambda s: s.pop("source_ledger"),
                    "expect_codes": ["missing_ledger"],
                },
                {
                    "id": "curriculum_unreviewed",
                    "description": "curriculum mapping without a named reviewer",
                    "mutate": lambda s: s["curriculum_mapping"].pop("reviewed_by"),
                    "expect_codes": ["missing_human_review"],
                },
            ],
        },
        "fact_table": {
            "gate_fn": verify_fact_table,
            "clean_spec": example_fact_table,
            "gate_kwargs": {
                "known_textbook_ids": {"demo-textbook"},
                "ledger_check": lambda _t: True,
            },
            "faults": [
                {
                    "id": "setting_claims_source_fact",
                    "description": "a B setting claims to be a source fact",
                    "mutate": lambda s: s["settings"][0]["value"].__setitem__(
                        "kind", "source_fact"
                    ),
                    "expect_codes": ["setting_claims_source_fact"],
                },
                {
                    "id": "step_basis_uses_setting",
                    "description": "a step cites a B setting instead of an A fact",
                    "mutate": lambda s: s["steps"][0].__setitem__("basis", ["B1"]),
                    "expect_codes": ["basis_uses_setting"],
                },
                {
                    "id": "a_fact_without_page",
                    "description": "an A fact without a page-level source",
                    "mutate": lambda s: s["facts"][0]["source"].pop("page"),
                    "expect_codes": ["bad_page"],
                },
                {
                    "id": "question_basis_uses_setting",
                    "description": "a question cites a B setting instead of an A fact",
                    "mutate": lambda s: s["questions"][0].__setitem__("basis", ["B2"]),
                    "expect_codes": ["basis_uses_setting"],
                },
            ],
        },
        "dynamic_figure": {
            "gate_fn": verify_dynamic_figure,
            "clean_spec": example_dynamic_figure,
            "gate_kwargs": {"known_ku_ids": {"demo-ku-quadratic"}},
            "faults": [
                {
                    "id": "expectation_mismatch",
                    "description": "a readout expectation does not recompute",
                    "mutate": lambda s: s["readouts"][0]["expected"].__setitem__(
                        "value", 5.0
                    ),
                    "expect_codes": ["expectation_mismatch"],
                },
                {
                    "id": "default_out_of_range",
                    "description": "a slider default outside its min/max",
                    "mutate": lambda s: s["parameters"][0]["default"].__setitem__(
                        "value", 9.0
                    ),
                    "expect_codes": ["default_out_of_range"],
                },
                {
                    "id": "undeclared_variable",
                    "description": "an expression uses a variable that was never declared",
                    "mutate": lambda s: s["readouts"][0].__setitem__(
                        "expression", "a*z^2+b"
                    ),
                    "expect_codes": ["bad_expression"],
                },
                {
                    "id": "extreme_not_finite",
                    "description": "division by zero at a slider extreme",
                    "mutate": lambda s: (
                        s["readouts"][0].__setitem__("expression", "1/(x-5)"),
                        s["readouts"][0]["expected"].__setitem__("value", 0.0),
                    ),
                    "expect_codes": ["extreme_not_finite"],
                },
            ],
        },
        "look": {
            "gate_fn": check_look_metrics,
            "clean_spec": example_look_spec,
            "gate_kwargs": {},
            "faults": [
                {
                    "id": "turn",
                    "description": "a wall part turned 20 deg, unmarked",
                    "mutate": lambda s: s["parts"][0].__setitem__("turn_deg", 20),
                    "expect_codes": ["look_unbudgeted_turn"],
                },
                {
                    "id": "turn-error",
                    "description": "a recorded 3.5 px turn error",
                    "mutate": lambda s: s["parts"][0].__setitem__("turn_error_px", 3.5),
                    "expect_codes": ["look_turn_error"],
                },
                {
                    "id": "flat",
                    "description": "every face one grey",
                    "mutate": lambda s: s["parts"][0].__setitem__(
                        "side_lightness", 0.90
                    ),
                    "expect_codes": ["look_flat"],
                },
                {
                    "id": "pale",
                    "description": "caps painted the stage colour",
                    "mutate": lambda s: s["parts"][0].__setitem__(
                        "stage_lightness", 0.90
                    ),
                    "expect_codes": ["look_pale"],
                },
                {
                    "id": "still",
                    "description": "the camera frozen across steps",
                    "mutate": lambda s: s["camera"].__setitem__("same_framing_run", 6),
                    "expect_codes": ["look_same_framing"],
                },
                {
                    "id": "small",
                    "description": "the subject drawn at 5%",
                    "mutate": lambda s: s["parts"][0].__setitem__("span_pct", 5),
                    "expect_codes": ["look_small_subject"],
                },
                {
                    "id": "leader-long",
                    "description": "a corner-to-corner leader",
                    "mutate": lambda s: s["leaders"][0].__setitem__("length_pct", 95),
                    "expect_codes": ["look_leader_long"],
                },
                {
                    "id": "leader-cross",
                    "description": "a leader zig-zagging over a lit part",
                    "mutate": lambda s: s["leaders"][0].__setitem__("crosses_pct", 60),
                    "expect_codes": ["look_leader_cross"],
                },
                {
                    "id": "cover",
                    "description": "an opaque part over a lit part",
                    "mutate": lambda s: s["parts"][0].__setitem__("covered_pct", 98),
                    "expect_codes": ["look_covered_focus"],
                },
            ],
        },
    }


def run_standard_catalog() -> dict[str, Any]:
    """Run every standard fault plan; the clean fixture of each gate must
    pass, and every planted fault must be caught."""
    catalog = standard_fault_catalog()
    reports = {name: run_fault_planting(plan) for name, plan in catalog.items()}
    return {
        "passed": all(r["passed"] for r in reports.values()),
        "gates": reports,
        "faults_total": sum(r["faults_total"] for r in reports.values()),
        "faults_caught": sum(r["faults_caught"] for r in reports.values()),
    }
