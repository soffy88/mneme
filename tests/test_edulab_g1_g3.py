"""edulab G1-G3 graft tests (2026-12-04).

G1: solid-geometry Atlas model family + four-way consistency gate.
G2: conic range endpoint attainability (d9) on dynamic figures.
G3: chemistry admission contract (balance + atom map + bond diff).

All fixtures are synthetic demos, not bank content. Tests are pure
functions except the conic flagship, which runs the existing 3O skill.
"""

from __future__ import annotations

import copy
import math
from types import SimpleNamespace

import pytest
import sympy as sp

from oprim.conic_analysis import (
    build_conic,
    chord_vieta,
    dot_product_expr,
    range_over_m,
)
from oprim.conic_analysis import ConicSpec
from oskill.conic_chord_skill import AnalyticGeometrySpec, solve_conic_chord
from services.chemistry_checks import (
    atom_map_bijection,
    balance_reaction,
    bond_diff,
    example_chemistry_admission,
    verify_chemistry_admission,
)
from services.dynamic_figure import (
    example_dynamic_figure,
    range_endpoint_attainability,
    verify_dynamic_figure,
)
from services.geometry_models import (
    GEOMETRY_MODEL_REGISTRY,
    example_geometry_model,
    register_geometry_models,
    solve_geometry_model,
    verify_geometry_consistency,
    verify_geometry_model,
)
from services.teaching_figure import MODEL_REGISTRY, ImpossibleStateError


def _tagged(value: float, note: str = "", kind: str = "calculation") -> dict:
    return {"value": value, "unit": "1", "kind": kind, "note": note}


def _ledger_pass(spec) -> SimpleNamespace:
    return SimpleNamespace(passed=True, issues=[])


# ── G1: geometry model family ─────────────────────────────────────────────

EXPECTED = {
    "geometry_cube_line_plane_angle": sp.sqrt(3) / 3,
    "geometry_pyramid_line_plane_angle": 2 * sp.sqrt(22) / 11,
    "geometry_tetrahedron_dihedral": sp.Rational(1, 3),
    "geometry_cube_point_plane_distance": sp.Integer(1),
    "geometry_tetrahedron_volume": sp.Rational(8, 3),
    "geometry_cube_skew_lines_angle": sp.sqrt(3) / 3,
}


@pytest.mark.parametrize("model_name,expected", list(EXPECTED.items()))
def test_geometry_models_reproduce_edulab_self_checks(model_name, expected) -> None:
    solved = solve_geometry_model(model_name)
    assert sp.simplify(solved["exact"] - expected) == 0
    assert solved["value"] == pytest.approx(float(expected), abs=1e-12)
    assert solved["float_recomputed"] == pytest.approx(float(expected), abs=1e-9)
    assert solved["expected_exact"] == expected


def test_geometry_registry_has_six_models() -> None:
    assert set(GEOMETRY_MODEL_REGISTRY) == set(EXPECTED)
    register_geometry_models()
    for name in EXPECTED:
        assert MODEL_REGISTRY[name].name == name


def test_geometry_topology_counts() -> None:
    cube = solve_geometry_model("geometry_cube_line_plane_angle")
    assert len(cube["topology"]["spheres"]) == 8
    assert len(cube["topology"]["edges"]) == 12
    pyramid = solve_geometry_model("geometry_pyramid_line_plane_angle")
    assert len(pyramid["topology"]["spheres"]) == 6
    assert pyramid["points"]["E"] == pytest.approx(
        [-math.sqrt(2) / 2, 0.0, 0.5], abs=1e-12
    )


def test_geometry_consistency_four_way_passes() -> None:
    result = verify_geometry_consistency(
        "geometry_pyramid_line_plane_angle",
        answer_card="2*sqrt(22)/11",
        last_step=2 * math.sqrt(22) / 11,
    )
    assert result.passed
    assert result.gates == {
        "kernel": True,
        "float_recompute": True,
        "answer_card": True,
        "last_step": True,
    }


def test_geometry_consistency_fails_on_wrong_card() -> None:
    result = verify_geometry_consistency(
        "geometry_pyramid_line_plane_angle",
        answer_card="sqrt(2)/2",
        last_step=2 * math.sqrt(22) / 11,
    )
    assert not result.passed
    assert any(i.code == "answer_card_mismatch" for i in result.issues)


def test_geometry_consistency_fails_on_missing_last_step() -> None:
    result = verify_geometry_consistency(
        "geometry_pyramid_line_plane_angle",
        answer_card="2*sqrt(22)/11",
        last_step=None,
    )
    assert not result.passed
    assert any(i.code == "missing_last_step" for i in result.issues)


def test_geometry_consistency_rejects_unknown_model() -> None:
    result = verify_geometry_consistency(
        "geometry_no_such_model", answer_card="1", last_step=1
    )
    assert not result.passed
    assert any(i.code == "unknown_model" for i in result.issues)


def test_geometry_model_spec_gate_passes() -> None:
    result = verify_geometry_model(
        example_geometry_model(), known_ku_ids={"demo-ku-solid-geometry"}
    )
    assert result.passed, [str(i) for i in result.issues]
    assert all(result.gates.values())


def test_geometry_model_spec_gate_fails_unknown_model() -> None:
    spec = example_geometry_model()
    spec["model_ref"] = dict(spec["model_ref"], model="geometry_no_such_model")
    result = verify_geometry_model(spec, known_ku_ids={"demo-ku-solid-geometry"})
    assert not result.passed
    assert any(i.code == "unknown_model" for i in result.issues)


def test_geometry_model_spec_gate_fails_without_ku_check() -> None:
    result = verify_geometry_model(example_geometry_model(), known_ku_ids=None)
    assert not result.passed
    assert any(i.code == "ku_existence_unchecked" for i in result.issues)


def test_geometry_model_spec_gate_fails_on_missing_ignored_term() -> None:
    spec = example_geometry_model()
    spec["caveat"] = {"zh": "理想欧氏空间，无测量误差", "en": "ideal Euclidean space"}
    result = verify_geometry_model(spec, known_ku_ids={"demo-ku-solid-geometry"})
    assert not result.passed
    assert any(i.code == "ignored_term_missing" for i in result.issues)


def test_geometry_model_spec_gate_fails_on_untagged_number() -> None:
    spec = example_geometry_model()
    spec["weight"] = 3
    result = verify_geometry_model(spec, known_ku_ids={"demo-ku-solid-geometry"})
    assert not result.passed
    assert any(i.code == "untagged_number" for i in result.issues)


def test_geometry_apply_action_select_and_reset() -> None:
    model = GEOMETRY_MODEL_REGISTRY["geometry_pyramid_line_plane_angle"]
    bound, issues, _ = model.bind_parameters(
        {
            "base_edge": _tagged(2.0, "底面边长", kind="source_fact"),
            "height": _tagged(1.0, "高", kind="source_fact"),
        }
    )
    assert not issues
    initial = model.initial_state(bound)
    selected = model.apply_action(initial, {"action": "select", "point": "E"})
    assert selected["selected"] == "E"
    assert initial["selected"] is None  # no mutation
    assert model.apply_action(selected, {"action": "reset"}) == initial
    with pytest.raises(ImpossibleStateError):
        model.apply_action(initial, {"action": "select", "point": "Z"})
    with pytest.raises(ImpossibleStateError):
        model.apply_action(initial, {"action": "rotate"})


# ── G2: endpoint attainability (d9) ────────────────────────────────────────


def test_conic_flagship_range_is_closed_both_ends() -> None:
    """edulab G2 provenance: the existing 3O range_over_m already
    decides closed endpoints by attainment; the flagship must stay
    [-3, 7/4] closed at both ends."""
    sol = solve_conic_chord(
        AnalyticGeometrySpec(
            conic={"kind": "ellipse", "a": 2, "b": "sqrt(3)"},
            query={"through": [1, 0], "target": "dot_product", "vertex": [-1, 0]},
        )
    )
    assert sol.answer_latex == r"\left[-3,\ \frac{7}{4}\right]"
    conic = build_conic(ConicSpec(kind="ellipse", a=2, b="sqrt(3)"))
    chord = chord_vieta(conic, through=(1, 0))
    expr = dot_product_expr(chord, vertex=(-1, 0))
    value_range = range_over_m(expr, chord=chord, horizontal_valid=True)
    assert value_range.lo == -3 and value_range.hi == sp.Rational(7, 4)
    piece = value_range.pieces[0]
    assert piece.lo_closed and piece.hi_closed


def _ellipse_range_spec(**overrides) -> dict:
    """Dynamic figure for MA·MB(θ): θ in [0°, 90°], value
    4 − 12(cos²θ + 3/4)/(4 − cos²θ). At θ=0° the value is −3
    (horizontal line attains it); at θ=90° it is 7/4 (vertical line
    attains it); at the default θ=45° it is −2/7."""
    spec = example_dynamic_figure()
    spec["id"] = "demo-ellipse-dot-product-range"
    spec["ku_id"] = "demo-ku-conic-range"
    spec["parameters"] = [
        {
            "name": "theta",
            "label": "直线倾斜角（度）",
            "min": _tagged(0.0, "水平线"),
            "max": _tagged(90.0, "竖直线"),
            "step": _tagged(1.0, "步长"),
            "default": _tagged(45.0, "默认倾斜角"),
            "unit": "1",
        }
    ]
    spec["readouts"] = [
        {
            "name": "dot",
            "label": "MA·MB",
            "expression": "4 - 12*(cos(theta*pi/180)^2+3/4)/(4-cos(theta*pi/180)^2)",
            "unit": "1",
            "expected": _tagged(-2 / 7, "θ=45° 时 MA·MB=−2/7"),
        }
    ]
    spec["range_readouts"] = [
        {
            "name": "dot",
            "expression": "4 - 12*(cos(theta*pi/180)^2+3/4)/(4-cos(theta*pi/180)^2)",
            "lo": _tagged(-3.0, "水平线取到"),
            "hi": _tagged(1.75, "竖直线取到"),
            "lo_closed": True,
            "hi_closed": True,
            "unit": "1",
        }
    ]
    spec["assertions"] = [
        {
            "text": "椭圆 x²/4+y²/3=1 上过焦点弦的 MA·MB 取值范围",
            "refs": [{"kind": "ku", "id": "demo-ku-conic-range"}],
        }
    ]
    spec.update(overrides)
    return spec


def test_d9_closed_endpoints_attained_by_real_lines() -> None:
    spec = _ellipse_range_spec()
    result = verify_dynamic_figure(spec, known_ku_ids={"demo-ku-conic-range"})
    assert result.passed, [str(i) for i in result.issues]
    assert result.gates["d9"] is True
    attained = range_endpoint_attainability(spec)
    assert min(attained["dot"]) == pytest.approx(-3.0, abs=1e-9)
    assert max(attained["dot"]) == pytest.approx(1.75, abs=1e-9)


def test_d9_open_endpoint_attained_fails() -> None:
    spec = _ellipse_range_spec()
    spec["range_readouts"][0]["hi_closed"] = False
    result = verify_dynamic_figure(spec, known_ku_ids={"demo-ku-conic-range"})
    assert not result.passed
    assert any(i.code == "range_endpoint_attained_but_open" for i in result.issues)


def test_d9_closed_endpoint_not_attained_fails() -> None:
    spec = _ellipse_range_spec()
    spec["range_readouts"][0]["lo"] = _tagged(-2.9, "取不到的下端点")
    result = verify_dynamic_figure(spec, known_ku_ids={"demo-ku-conic-range"})
    assert not result.passed
    assert any(i.code == "range_endpoint_not_attained" for i in result.issues)


def test_d9_vacuous_without_range_readouts() -> None:
    result = verify_dynamic_figure(
        example_dynamic_figure(), known_ku_ids={"demo-ku-quadratic"}
    )
    assert result.gates["d9"] is True


# ── G3: chemistry admission ───────────────────────────────────────────────


def test_balance_methane_and_cu_nitric_acid() -> None:
    balanced = balance_reaction(["CH4", "O2"], ["CO2", "H2O"])
    assert balanced["reactant_coefficients"] == [1, 2]
    assert balanced["product_coefficients"] == [1, 2]
    assert all(row["balanced"] for row in balanced["conservation"])
    assert balanced["charge_balanced"] is True
    balanced = balance_reaction(["Cu", "HNO3"], ["Cu(NO3)2", "NO", "H2O"])
    assert balanced["reactant_coefficients"] == [3, 8]
    assert balanced["product_coefficients"] == [3, 2, 4]


def test_bond_diff_electrolysis() -> None:
    before = [
        {"a": "H2O#1.Ha", "b": "H2O#1.A", "order": 1},
        {"a": "H2O#1.Hb", "b": "H2O#1.A", "order": 1},
        {"a": "H2O#2.Ha", "b": "H2O#2.A", "order": 1},
        {"a": "H2O#2.Hb", "b": "H2O#2.A", "order": 1},
    ]
    after = [
        {"a": "H2#1.Ha", "b": "H2#1.Hb", "order": 1},
        {"a": "H2#2.Ha", "b": "H2#2.Hb", "order": 1},
        {"a": "O2#1.Oa", "b": "O2#1.Ob", "order": 2},
    ]
    diff = bond_diff(before, after)
    assert len(diff["broken"]) == 4
    assert len(diff["formed"]) == 3
    assert diff["kept"] == []


def test_atom_map_bijection_passes_and_fails() -> None:
    atoms = [
        {"id": "H2#1.Ha", "element": "H", "species": "H2", "side": "reactant"},
        {"id": "H2#1.Hb", "element": "H", "species": "H2", "side": "reactant"},
        {"id": "H2O#1.Ha", "element": "H", "species": "H2O", "side": "product"},
        {"id": "H2O#1.Hb", "element": "H", "species": "H2O", "side": "product"},
    ]
    good = [["H2#1.Ha", "H2O#1.Ha"], ["H2#1.Hb", "H2O#1.Hb"]]
    assert atom_map_bijection(atoms, good)["passed"]
    missing = [["H2#1.Ha", "H2O#1.Ha"]]
    assert not atom_map_bijection(atoms, missing)["passed"]
    duplicate = [
        ["H2#1.Ha", "H2O#1.Ha"],
        ["H2#1.Hb", "H2O#1.Ha"],
    ]
    assert not atom_map_bijection(atoms, duplicate)["passed"]
    mismatch_atoms = copy.deepcopy(atoms)
    mismatch_atoms[2]["element"] = "O"
    assert not atom_map_bijection(mismatch_atoms, good)["passed"]


def test_chemistry_admission_passes_on_methane() -> None:
    spec = example_chemistry_admission()
    result = verify_chemistry_admission(spec, ledger_check=_ledger_pass)
    assert result.passed, [str(i) for i in result.issues]
    assert all(result.gates.values())
    assert any("broken" in n for n in result.notes)


def test_chemistry_admission_fails_on_wrong_coefficient() -> None:
    spec = example_chemistry_admission()
    spec["reactants"][1]["coefficient"] = 1
    result = verify_chemistry_admission(spec, ledger_check=_ledger_pass)
    assert not result.passed
    assert any(i.code == "coefficient_mismatch" for i in result.issues)


def test_chemistry_admission_fails_without_atom_map() -> None:
    spec = example_chemistry_admission()
    del spec["atom_map"]
    result = verify_chemistry_admission(spec, ledger_check=_ledger_pass)
    assert not result.passed
    assert any(i.code == "atom_map_required" for i in result.issues)


def test_chemistry_admission_fails_without_ledger() -> None:
    spec = example_chemistry_admission()
    result = verify_chemistry_admission(spec)
    assert not result.passed
    assert any(i.code == "missing_ledger" for i in result.issues)


def test_chemistry_admission_fails_on_unknown_bond_atom() -> None:
    spec = example_chemistry_admission()
    spec["bonds_after"][0]["a"] = "CO2#1.X9"
    result = verify_chemistry_admission(spec, ledger_check=_ledger_pass)
    assert not result.passed
    assert any(i.code == "unknown_atom" for i in result.issues)
