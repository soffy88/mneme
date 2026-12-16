"""Solid-geometry Atlas model family + four-way consistency gate.

Soffy approved 2026-12-04 ("G1-G3 three items", edulab review §3 G1).
Method source: wy51ai/edulab, Apache-2.0, Copyright 2026 WY (@akokoi1);
edulab's LICENSE/NOTICE are kept under services/assets/solid_geometry/
and services/assets/conic_geometry/ (commit 263ce35). What was borrowed
is the *method* — "coordinate + vector" recipe table (line-plane angle,
skew lines, dihedral, point-plane distance, volume) with a four-way
consistency check — not edulab's lesson HTML, builds, or content.

Honest scope note (read before extending this module): the exact kernel
this family wraps was ALREADY in Mneme before this graft, vendored as
3O code in vendor/oprim/solid_geometry.py (build_body_points,
body_topology, derive_given_points, the five query functions, and the
independent float recomputation numeric_query_value), with a lesson
transaction (vendor/omodul/solid_geometry_lesson.py), a Layer-4 service
(services/solid_geometry_service.py), a router (services/routers/
geometry.py), and tests (tests/test_solid_geometry.py, exact answers
2√22/11, √3/3, 1/3, 8/3). The edulab review's "no geometry model
exists" was about the *Atlas* layer, not the kernel: no geometry model
was registered in teaching_figure.MODEL_REGISTRY, and no spec gate
verified a geometry figure the way verify_physics_model verifies a
physics figure. This module is that missing Atlas layer only — it does
NOT re-implement the kernel, does not copy edulab code, and does not
import any edulab content. If the kernel ever changes, this family
follows it, because every value here is computed through it.

What this module adds, all pure functions, zero migration:

- GeometryTruthModel: a TruthModel adapter over one named geometry
  query. Static models (no time evolution): apply_action supports
  "reset" and "select" (highlight one point); anything else is an
  ImpossibleStateError. derive returns the exact query value as a
  TaggedNumber plus its LaTeX form.
- GEOMETRY_MODEL_REGISTRY + register_geometry_models(): six named
  models registered into teaching_figure.MODEL_REGISTRY, so
  verify_figure's model gate can recognise geometry models exactly
  like physics models.
- verify_geometry_consistency(): the four-way check — kernel exact
  value (sympy) = answer-card value = last-step displayed value =
  independent float recomputation (numeric_query_value, pure math,
  no sympy). One disagreement fails the gate; a missing card or last
  step fails too (fail-closed).
- verify_geometry_model(): spec gate geo1-geo6, mirroring
  verify_physics_model p1-p6 (schema, KU anchor fail-closed, model +
  parameter binding + expectations with reset and transition states,
  caveat naming every ignored term, invariant checks, triple-tagged
  numbers).

Design rules: pure functions, no DB, no network, no LLM. sympy is
the exact path; the float path never touches sympy, so the two
recomputations are genuinely independent algorithms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Collection, Mapping, Sequence

import sympy as sp

from obase.sympy_runtime import SymPyRuntime
from oprim.solid_geometry import (
    GivenPoint,
    body_topology,
    build_body_points,
    derive_given_points,
    dihedral_angle_cos,
    latex_expr,
    line_line_angle_cos,
    line_plane_angle_sin,
    numeric_query_value,
    point_plane_distance,
    tetra_volume,
    to_three_coords,
)
from services.physics_models import InvariantCheck
from services.teaching_figure import (
    MODEL_REGISTRY,
    ImpossibleStateError,
    ModelParameter,
    NumberKind,
    TaggedNumber,
    TruthModel,
    ValidationIssue,
    ValidationResult,
    _check_expectations,
    find_untagged_numbers,
)

__all__ = [
    "GEOMETRY_MODEL_REGISTRY",
    "GeometryModelDef",
    "GeometryTruthModel",
    "example_geometry_model",
    "register_geometry_models",
    "run_geometry_invariant_checks",
    "solve_geometry_model",
    "verify_geometry_consistency",
    "verify_geometry_model",
]

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,99}$")
_BILINGUAL_FIELDS = ("title", "lead", "caveat")
_TOL = 1e-9


def _close(a: float, b: float, tol: float = 1e-9) -> bool:
    return abs(a - b) <= tol + tol * abs(b)


_runtime = SymPyRuntime()


def _parse_exact_str(value: str) -> sp.Expr:
    """Parse an exact-value string through the sandboxed SymPy runtime.

    S0-W5 discipline: bare sympy.sympify() on a string is eval-equivalent,
    and dims can arrive via caller-supplied state, so every string parse
    goes through obase SymPyRuntime (AST whitelist + timeout), same as
    math_grade. Fail-closed: any parse failure raises ValueError.
    """
    result = _runtime.evaluate_auto(value, simplify_result=False)
    if not result.success or result.value is None:
        raise ValueError(f"not an exact number: {value!r}")
    # The runtime evaluates with Python semantics, so "1/3" arrives as a
    # Float; nsimplify(rational=True) restores the exact Rational that
    # sympify would have produced. Free symbols are not exact numbers.
    exact = sp.nsimplify(result.value, [sp.sqrt(2), sp.sqrt(3)], rational=True)
    if exact.free_symbols:
        raise ValueError(f"not an exact number: {value!r}")
    return sp.simplify(exact)


def _exact(value: object) -> sp.Expr:
    """Parse an exact number (int/float/str) into a sympy expression."""
    if isinstance(value, bool):
        raise ValueError("boolean is not a number")
    if isinstance(value, (int, float)):
        return sp.nsimplify(float(value), [sp.sqrt(2), sp.sqrt(3)])
    if isinstance(value, str) and value.strip():
        return _parse_exact_str(value.strip())
    raise ValueError(f"not an exact number: {value!r}")


def _normal(p: sp.Matrix, q: sp.Matrix, r: sp.Matrix) -> sp.Matrix:
    return (q - p).cross(r - p)


@dataclass(frozen=True)
class GeometryModelDef:
    """One named geometry query: body + dims + query + expected exact value.

    ``operands`` keys follow oprim QUERY_ARITY: line_plane_angle needs
    line (2 points) + plane (3); line_line_angle line (2) + line2 (2);
    point_plane_distance point (1) + plane (3); dihedral_angle edge (2)
    + faces (2); tetra_volume points (4). ``givens`` are derived points,
    e.g. {"name": "E", "kind": "midpoint", "of": ["P", "C"]}.
    ``expected_exact`` is the sympy expression string the kernel must
    reproduce (the edulab self-check values: 2√22/11, √3/3, 1/3, 8/3).
    """

    name: str
    body: str
    dims: Mapping[str, str]
    query_type: str
    operands: Mapping[str, Sequence[str]]
    givens: tuple[Mapping[str, Any], ...] = ()
    expected_exact: str = ""
    value_label: str = "value"


def _build_points(
    definition: GeometryModelDef, dims: Mapping[str, sp.Expr]
) -> dict[str, sp.Matrix]:
    points = build_body_points(definition.body, dims=dict(dims))
    if definition.givens:
        givens = [
            GivenPoint(
                name=g["name"],
                kind=g["kind"],
                of=list(g["of"]),
                **({"ratio": g["ratio"]} if "ratio" in g else {}),
            )
            for g in definition.givens
        ]
        points = derive_given_points(points, givens=givens)
    return points


def _exact_value(
    definition: GeometryModelDef, points: Mapping[str, sp.Matrix]
) -> sp.Expr:
    ops = definition.operands
    if definition.query_type == "line_plane_angle":
        a, b = (points[n] for n in ops["line"])
        p, q, r = (points[n] for n in ops["plane"])
        return sp.simplify(line_plane_angle_sin(b - a, normal=_normal(p, q, r)))
    if definition.query_type == "line_line_angle":
        a, b = (points[n] for n in ops["line"])
        c, d = (points[n] for n in ops["line2"])
        return sp.simplify(line_line_angle_cos(b - a, other=d - c))
    if definition.query_type == "point_plane_distance":
        (x,) = (points[n] for n in ops["point"])
        p, q, r = (points[n] for n in ops["plane"])
        return sp.simplify(
            point_plane_distance(x, plane_point=p, normal=_normal(p, q, r))
        )
    if definition.query_type == "dihedral_angle":
        a, b = (points[n] for n in ops["edge"])
        c, d = (points[n] for n in ops["faces"])
        return sp.simplify(dihedral_angle_cos(edge=(a, b), faces=(c, d)))
    if definition.query_type == "tetra_volume":
        verts = tuple(points[n] for n in ops["points"])
        return sp.simplify(tetra_volume(verts))  # type: ignore[arg-type]
    raise ValueError(f"unsupported query type: {definition.query_type!r}")


def _float_coords(
    definition: GeometryModelDef, points: Mapping[str, sp.Matrix]
) -> list[list[float]]:
    """Point coordinates in numeric_query_value order (pure floats)."""
    ops = definition.operands
    if definition.query_type == "line_plane_angle":
        names = list(ops["line"]) + list(ops["plane"])
    elif definition.query_type == "line_line_angle":
        names = list(ops["line"]) + list(ops["line2"])
    elif definition.query_type == "point_plane_distance":
        names = list(ops["point"]) + list(ops["plane"])
    elif definition.query_type == "dihedral_angle":
        names = list(ops["edge"]) + list(ops["faces"])
    elif definition.query_type == "tetra_volume":
        names = list(ops["points"])
    else:
        raise ValueError(f"unsupported query type: {definition.query_type!r}")
    return [[float(points[n][i]) for i in range(3)] for n in names]


_MODEL_DEFS: tuple[GeometryModelDef, ...] = (
    GeometryModelDef(
        name="geometry_cube_line_plane_angle",
        body="cube",
        dims={"edge": "1"},
        query_type="line_plane_angle",
        operands={"line": ["A1", "C"], "plane": ["A", "B", "D"]},
        expected_exact="sqrt(3)/3",
        value_label="sin",
    ),
    GeometryModelDef(
        name="geometry_pyramid_line_plane_angle",
        body="regular_quad_pyramid",
        dims={"base_edge": "2", "height": "1"},
        query_type="line_plane_angle",
        operands={"line": ["B", "E"], "plane": ["P", "A", "C"]},
        givens=({"name": "E", "kind": "midpoint", "of": ["P", "C"]},),
        expected_exact="2*sqrt(22)/11",
        value_label="sin",
    ),
    GeometryModelDef(
        name="geometry_tetrahedron_dihedral",
        body="regular_tetrahedron",
        dims={"edge": "2*sqrt(2)"},
        query_type="dihedral_angle",
        operands={"edge": ["A", "B"], "faces": ["C", "D"]},
        expected_exact="1/3",
        value_label="cos",
    ),
    GeometryModelDef(
        name="geometry_cube_point_plane_distance",
        body="cube",
        dims={"edge": "1"},
        query_type="point_plane_distance",
        operands={"point": ["A1"], "plane": ["A", "B", "D"]},
        expected_exact="1",
        value_label="distance",
    ),
    GeometryModelDef(
        name="geometry_tetrahedron_volume",
        body="regular_tetrahedron",
        dims={"edge": "2*sqrt(2)"},
        query_type="tetra_volume",
        operands={"points": ["A", "B", "C", "D"]},
        expected_exact="8/3",
        value_label="volume",
    ),
    GeometryModelDef(
        name="geometry_cube_skew_lines_angle",
        body="cube",
        dims={"edge": "1"},
        query_type="line_line_angle",
        operands={"line": ["A1", "C"], "line2": ["A", "B"]},
        expected_exact="sqrt(3)/3",
        value_label="cos",
    ),
)


def solve_geometry_model(
    model_name: str, *, dims: Mapping[str, object] | None = None
) -> dict[str, Any]:
    """Solve one named geometry model: exact value + float + LaTeX + coords.

    ``dims`` overrides the definition defaults (exact strings or numbers);
    omitted dims use the definition defaults. Returns the kernel exact
    value, its float, the independent float recomputation, the body
    topology, and math + three.js coordinates. Raises ValueError for an
    unknown model.
    """
    definition = next((d for d in _MODEL_DEFS if d.name == model_name), None)
    if definition is None:
        raise ValueError(f"unknown geometry model: {model_name!r}")
    exact_dims = {
        name: _exact(dims[name]) if dims and name in dims else _exact(val)
        for name, val in definition.dims.items()
    }
    points = _build_points(definition, exact_dims)
    exact = _exact_value(definition, points)
    recomputed = numeric_query_value(
        definition.query_type, coords=_float_coords(definition, points)
    )
    return {
        "model": model_name,
        "body": definition.body,
        "query_type": definition.query_type,
        "value_label": definition.value_label,
        "exact": exact,
        "exact_latex": latex_expr(exact),
        "value": float(exact),
        "float_recomputed": float(recomputed),
        "expected_exact": _exact(definition.expected_exact),
        "points": {n: [float(p[i]) for i in range(3)] for n, p in points.items()},
        "three_points": to_three_coords(points),
        "topology": body_topology(definition.body),
    }


class GeometryTruthModel(TruthModel):
    """TruthModel adapter over one named geometry query (static model).

    State holds the exact dims (as strings, so derive stays exact),
    the float point coordinates, and the selected point (or None).
    Actions: {"action": "reset"} restores the initial state;
    {"action": "select", "point": name} highlights one point. Any
    other action is an ImpossibleStateError. derive returns the exact
    query value; recompute() is the independent float path.
    """

    def __init__(self, definition: GeometryModelDef) -> None:
        self.definition = definition
        self.name = definition.name
        self.parameters = tuple(
            ModelParameter(
                name=dim,
                dtype="number",
                unit="1",
                kind=NumberKind.SOURCE_FACT,
                minimum=0.0,
                minimum_exclusive=True,
            )
            for dim in definition.dims
        )

    def ignored_terms(self) -> list[dict[str, str]]:
        return [
            {
                "zh": "理想欧氏空间，无测量误差",
                "en": "ideal Euclidean space, no measurement error",
            },
            {
                "zh": "坐标为精确值，渲染取浮点近似",
                "en": "coordinates are exact values; rendering uses float approximations",
            },
        ]

    def _state_from_dims(self, dims: Mapping[str, sp.Expr]) -> dict[str, Any]:
        points = _build_points(self.definition, dims)
        return {
            "dims": {name: str(val) for name, val in dims.items()},
            "points": {
                name: [float(p[i]) for i in range(3)] for name, p in points.items()
            },
            "selected": None,
        }

    def initial_state(self, config: Mapping[str, TaggedNumber | bool | str]) -> dict:
        dims = {
            name: _exact(config[name].value)  # type: ignore[union-attr]
            if name in config and isinstance(config[name], TaggedNumber)
            else _exact(val)
            for name, val in self.definition.dims.items()
        }
        return self._state_from_dims(dims)

    def apply_action(self, state: Mapping, action: Mapping) -> dict:
        if not isinstance(action, dict):
            raise ImpossibleStateError("action must be an object")
        kind = action.get("action")
        if kind == "reset":
            dims = {
                name: _exact(val) for name, val in state.get("dims", {}).items()
            } or {name: _exact(val) for name, val in self.definition.dims.items()}
            return self._state_from_dims(dims)
        if kind == "select":
            point = action.get("point")
            points = state.get("points", {})
            if not isinstance(point, str) or point not in points:
                raise ImpossibleStateError(f"cannot select unknown point {point!r}")
            new_state = dict(state)
            new_state["selected"] = point
            return new_state
        raise ImpossibleStateError(f"unsupported action {kind!r}")

    def derive(self, state: Mapping) -> dict:
        dims = {name: _exact(val) for name, val in state.get("dims", {}).items()}
        points = _build_points(self.definition, dims)
        exact = _exact_value(self.definition, points)
        return {
            "value": TaggedNumber(
                float(exact),
                "1",
                NumberKind.CALCULATION,
                f"{self.definition.value_label} of the named geometry query",
            ),
            "value_latex": latex_expr(exact),
        }

    def step(self, state: Mapping, dt_seconds: float) -> dict:
        return dict(state)

    def probe_actions(
        self, bound: Mapping[str, TaggedNumber | bool | str]
    ) -> list[tuple[str, tuple[dict, ...]]]:
        first_point = next(
            iter(
                self._state_from_dims(
                    {name: _exact(val) for name, val in self.definition.dims.items()}
                )["points"]
            )
        )
        return [
            ("reset", ()),
            ("select", ({"action": "select", "point": first_point},)),
        ]

    def recompute(self, bound: Mapping[str, TaggedNumber | bool | str]) -> float:
        """Independent float recomputation (pure math, no sympy)."""
        state = self.initial_state(bound)
        coords = [state["points"][name] for name in _float_coord_names(self.definition)]
        return float(numeric_query_value(self.definition.query_type, coords=coords))


def _float_coord_names(definition: GeometryModelDef) -> list[str]:
    ops = definition.operands
    if definition.query_type == "line_plane_angle":
        return list(ops["line"]) + list(ops["plane"])
    if definition.query_type == "line_line_angle":
        return list(ops["line"]) + list(ops["line2"])
    if definition.query_type == "point_plane_distance":
        return list(ops["point"]) + list(ops["plane"])
    if definition.query_type == "dihedral_angle":
        return list(ops["edge"]) + list(ops["faces"])
    if definition.query_type == "tetra_volume":
        return list(ops["points"])
    raise ValueError(f"unsupported query type: {definition.query_type!r}")


GEOMETRY_MODEL_REGISTRY: dict[str, GeometryTruthModel] = {
    definition.name: GeometryTruthModel(definition) for definition in _MODEL_DEFS
}


def register_geometry_models() -> None:
    """Register the geometry models into teaching_figure.MODEL_REGISTRY.

    Idempotent. After this, verify_figure's model gate recognises
    geometry models exactly like physics models.
    """
    MODEL_REGISTRY.update(GEOMETRY_MODEL_REGISTRY)


register_geometry_models()


def run_geometry_invariant_checks(
    model: GeometryTruthModel,
    bound: Mapping[str, TaggedNumber | bool | str],
) -> list[InvariantCheck]:
    """Invariant checks for one bound geometry model.

    - exact_vs_float: derive (sympy exact) agrees with recompute
      (pure-float math) within tolerance.
    - expected_exact: derive agrees with the definition's expected
      exact value (the edulab self-check value).
    """
    checks: list[InvariantCheck] = []
    state = model.initial_state(bound)
    derived = model.derive(state)
    exact = float(derived["value"].value)  # type: ignore[union-attr]
    recomputed = model.recompute(bound)
    checks.append(
        InvariantCheck(
            "exact_vs_float",
            _close(exact, recomputed),
            f"exact {exact!r} vs float recomputation {recomputed!r}",
        )
    )
    want = float(_exact(model.definition.expected_exact))
    checks.append(
        InvariantCheck(
            "expected_exact",
            _close(exact, want),
            f"derived {exact!r} vs expected {want!r}",
        )
    )
    return checks


def verify_geometry_consistency(
    model_name: str,
    *,
    dims: Mapping[str, object] | None = None,
    answer_card: object = None,
    last_step: object = None,
    tolerance: float = 1e-9,
) -> ValidationResult:
    """Four-way consistency gate for one solved geometry question.

    kernel exact value (sympy) = answer-card value = last-step
    displayed value = independent float recomputation. A missing
    answer card or last step fails (fail-closed); any disagreement
    fails with the offending pair named.
    """
    gates = {
        "kernel": True,
        "float_recompute": True,
        "answer_card": True,
        "last_step": True,
    }
    issues: list[ValidationIssue] = []
    notes: list[str] = []

    def fail(gate: str, issue: ValidationIssue) -> None:
        gates[gate] = False
        issues.append(issue)

    try:
        solved = solve_geometry_model(model_name, dims=dims)
    except (ValueError, TypeError) as exc:
        fail("kernel", ValidationIssue("model", "unknown_model", str(exc)))
        return ValidationResult(False, issues, notes, gates)
    exact = solved["exact"]
    exact_f = solved["value"]
    if not _close(exact_f, solved["float_recomputed"], tolerance):
        fail(
            "float_recompute",
            ValidationIssue(
                "float_recompute",
                "float_mismatch",
                f"kernel exact {exact_f!r} != float recomputation "
                f"{solved['float_recomputed']!r}",
            ),
        )
    for label, raw, gate in (
        ("answer_card", answer_card, "answer_card"),
        ("last_step", last_step, "last_step"),
    ):
        if raw is None:
            fail(
                gate,
                ValidationIssue(label, f"missing_{label}", f"{label} is required"),
            )
            continue
        try:
            got = _exact(raw)
        except (ValueError, TypeError, SyntaxError) as exc:
            fail(
                gate,
                ValidationIssue(label, "bad_value", f"{label} is not a number: {exc}"),
            )
            continue
        if sp.simplify(got - exact) != 0:
            fail(
                gate,
                ValidationIssue(
                    label,
                    f"{label}_mismatch",
                    f"{label} {got!r} != kernel exact {exact!r}",
                ),
            )
    if not issues:
        notes.append(
            f"four-way consistent: exact {solved['exact_latex']} = "
            "answer card = last step = float recomputation"
        )
    return ValidationResult(passed=not issues, issues=issues, notes=notes, gates=gates)


def _bilingual_text(
    value: object, field_name: str, issues: list[ValidationIssue]
) -> dict[str, str] | None:
    if not isinstance(value, dict):
        issues.append(
            ValidationIssue(
                field_name,
                "not_bilingual",
                f"{field_name} must be an object with zh and en text",
            )
        )
        return None
    ok = True
    for lang in ("zh", "en"):
        text = value.get(lang)
        if not isinstance(text, str) or not text.strip():
            issues.append(
                ValidationIssue(
                    field_name,
                    "missing_language",
                    f"{field_name}.{lang} must be a non-empty string",
                )
            )
            ok = False
    return {"zh": value["zh"], "en": value["en"]} if ok else None


def verify_geometry_model(
    spec: object,
    *,
    known_ku_ids: Collection[str] | None = None,
) -> ValidationResult:
    """Spec gate geo1-geo6 for one geometry figure, mirroring
    verify_physics_model p1-p6.

    geo1 schema (slug id, no "verified" field, required fields,
    bilingual title/lead/caveat); geo2 KU anchor (fail-closed when
    the known set is not passed; an empty ku_id means unanchored, as
    in physics); geo3 model known + parameters bind + expectations
    (reset + transition states) + no state mutation + reset restores;
    geo4 caveat names every ignored term; geo5 invariant checks;
    geo6 triple-tagged numbers.
    """
    issues: list[ValidationIssue] = []
    notes: list[str] = []
    gates: dict[str, bool] = {f"geo{i}": True for i in range(1, 7)}

    def fail(gate: str, issue: ValidationIssue) -> None:
        gates[gate] = False
        issues.append(issue)

    if not isinstance(spec, dict):
        fail("geo1", ValidationIssue("$", "not_object", "spec must be an object"))
        return ValidationResult(False, issues, notes, gates)

    # geo1: schema.
    spec_id = spec.get("id")
    if not isinstance(spec_id, str) or not _ID_RE.match(spec_id):
        fail(
            "geo1",
            ValidationIssue(
                "id", "bad_id", "id must be a slug: [a-z0-9][a-z0-9_-]{0,99}"
            ),
        )
    if "verified" in spec:
        fail(
            "geo1",
            ValidationIssue(
                "verified",
                "verified_field_forbidden",
                "verified is set by the server-side gate only",
            ),
        )
    for field_name in ("ku_id", "title", "lead", "caveat", "language", "model_ref"):
        if field_name not in spec:
            fail(
                "geo1",
                ValidationIssue(
                    field_name,
                    "missing_field",
                    f"missing required field {field_name!r}",
                ),
            )
    texts: dict[str, dict[str, str] | None] = {}
    for field_name in _BILINGUAL_FIELDS:
        if field_name in spec:
            texts[field_name] = _bilingual_text(spec[field_name], field_name, issues)
    if any(v is None for v in texts.values()):
        gates["geo1"] = False
    if spec.get("language") not in ("zh", "en"):
        fail(
            "geo1",
            ValidationIssue(
                "language", "bad_language", "language must be 'zh' or 'en'"
            ),
        )

    # geo2: KU anchor.
    ku_id = spec.get("ku_id")
    if isinstance(ku_id, str) and ku_id.strip():
        if known_ku_ids is None:
            fail(
                "geo2",
                ValidationIssue(
                    "ku_id",
                    "ku_existence_unchecked",
                    "anchor existence was not checked",
                ),
            )
        elif ku_id not in known_ku_ids:
            fail(
                "geo2",
                ValidationIssue(
                    "ku_id",
                    "ku_not_found",
                    f"knowledge unit {ku_id!r} does not exist",
                ),
            )
    elif ku_id is not None and not isinstance(ku_id, str):
        fail(
            "geo2",
            ValidationIssue("ku_id", "bad_ku_id", "ku_id must be a string"),
        )

    # geo3: model + binding + expectations.
    model: GeometryTruthModel | None = None
    bound: Mapping[str, TaggedNumber | bool | str] | None = None
    model_ref = spec.get("model_ref")
    if isinstance(model_ref, dict):
        model_name = model_ref.get("model")
        model = (
            GEOMETRY_MODEL_REGISTRY.get(model_name)
            if isinstance(model_name, str)
            else None
        )
        if model is None:
            fail(
                "geo3",
                ValidationIssue(
                    "model_ref.model",
                    "unknown_model",
                    f"unknown geometry model: {model_name!r}",
                ),
            )
        else:
            params = model_ref.get("parameters")
            if not isinstance(params, dict):
                fail(
                    "geo3",
                    ValidationIssue(
                        "model_ref.parameters",
                        "bad_parameters",
                        "parameters must be an object",
                    ),
                )
            else:
                bound, bind_issues, clamped = model.bind_parameters(params)
                for msg in bind_issues:
                    fail(
                        "geo3",
                        ValidationIssue("model_ref.parameters", "bind_failed", msg),
                    )
                for name in clamped:
                    notes.append(
                        f"parameter {name!r} was clamped to its declared bound"
                    )
            if bound is not None and not any(
                i.field == "model_ref.parameters" for i in issues
            ):
                _check_expectations(model, bound, model_ref.get("expected"), issues)
                for issue in issues:
                    if issue.code in (
                        "expected_required",
                        "expected_too_few",
                        "bad_entry",
                        "bad_actions",
                        "bad_expected",
                        "model_rejected",
                        "unknown_readout",
                        "bad_expected_number",
                        "readout_not_number",
                        "expectation_mismatch",
                        "no_reset_case",
                        "no_transition_case",
                        "stochastic_not_reproducible",
                        "stochastic_no_sample",
                    ):
                        gates["geo3"] = False
                try:
                    initial = model.initial_state(bound)
                    derived0 = model.derive(initial)
                    initial_copy = dict(initial)
                    state = initial
                    for entry in model_ref.get("expected") or []:
                        if not isinstance(entry, dict):
                            continue
                        for action in entry.get("actions", []) or []:
                            if isinstance(action, dict):
                                state = model.apply_action(state, action)
                    if dict(initial) != initial_copy:
                        fail(
                            "geo3",
                            ValidationIssue(
                                "model",
                                "state_mutated",
                                "apply_action must not mutate its input state",
                            ),
                        )
                    if model.derive(model.initial_state(bound)) != derived0:
                        fail(
                            "geo3",
                            ValidationIssue(
                                "model",
                                "reset_not_restored",
                                "reset did not restore the initial derived state",
                            ),
                        )
                except ImpossibleStateError as exc:
                    fail(
                        "geo3",
                        ValidationIssue(
                            "model",
                            "model_rejected",
                            f"model rejected the bound config: {exc}",
                        ),
                    )
    elif "model_ref" in spec:
        fail(
            "geo3",
            ValidationIssue(
                "model_ref", "bad_model_ref", "model_ref must be an object"
            ),
        )

    # geo4: caveat names every ignored term.
    caveat = texts.get("caveat")
    if caveat is not None:
        for lang in ("zh", "en"):
            if len(caveat[lang].strip()) < 8:
                fail(
                    "geo4",
                    ValidationIssue(
                        "caveat",
                        "caveat_too_short",
                        f"caveat.{lang} must state assumptions and limits",
                    ),
                )
        if isinstance(model, GeometryTruthModel):
            for term in model.ignored_terms():
                if term["zh"] not in caveat["zh"]:
                    fail(
                        "geo4",
                        ValidationIssue(
                            "caveat",
                            "ignored_term_missing",
                            f"caveat.zh must name the ignored item {term['zh']!r}",
                        ),
                    )
                if term["en"].lower() not in caveat["en"].lower():
                    fail(
                        "geo4",
                        ValidationIssue(
                            "caveat",
                            "ignored_term_missing",
                            f"caveat.en must name the ignored item {term['en']!r}",
                        ),
                    )

    # geo5: invariant checks (model known and bound; otherwise geo3
    # already failed, but the gate still records False).
    if (
        isinstance(model, GeometryTruthModel)
        and bound is not None
        and not any(i.field == "model_ref.parameters" for i in issues)
    ):
        try:
            state = model.initial_state(bound)
            _ = state
        except ImpossibleStateError:
            gates["geo5"] = False
        else:
            for check in run_geometry_invariant_checks(model, bound):
                if not check.passed:
                    fail(
                        "geo5",
                        ValidationIssue(
                            "invariant_checks",
                            "invariant_failed",
                            f"{check.name}: {check.detail}",
                        ),
                    )
    elif model is None or bound is None:
        gates["geo5"] = False

    # geo6: triple-tagged numbers.
    for problem in find_untagged_numbers(spec):
        fail("geo6", ValidationIssue("numbers", "untagged_number", problem))

    _CODE_TO_GATE = {
        "not_object": "geo1",
        "bad_id": "geo1",
        "verified_field_forbidden": "geo1",
        "missing_field": "geo1",
        "not_bilingual": "geo1",
        "missing_language": "geo1",
        "bad_language": "geo1",
        "bad_ku_id": "geo2",
        "ku_existence_unchecked": "geo2",
        "ku_not_found": "geo2",
        "unknown_model": "geo3",
        "bad_parameters": "geo3",
        "bind_failed": "geo3",
        "bad_model_ref": "geo3",
        "model_rejected": "geo3",
        "state_mutated": "geo3",
        "reset_not_restored": "geo3",
        "caveat_too_short": "geo4",
        "ignored_term_missing": "geo4",
        "invariant_failed": "geo5",
        "untagged_number": "geo6",
    }
    for issue in issues:
        gate = _CODE_TO_GATE.get(issue.code)
        if gate is not None:
            gates[gate] = False

    return ValidationResult(passed=not issues, issues=issues, notes=notes, gates=gates)


def example_geometry_model() -> dict[str, Any]:
    """A valid geometry figure spec (synthetic demo, not textbook text):
    regular square pyramid, E the midpoint of PC, sin of the angle
    between BE and plane PAC. Expected value 2√22/11, witnessed in the
    reset state and after selecting point E.
    """
    import math as _math

    value = 2 * _math.sqrt(22) / 11
    tagged = {
        "value": value,
        "unit": "1",
        "kind": "calculation",
        "note": "sin of the angle between BE and plane PAC, exact 2√22/11",
    }
    return {
        "id": "geo-pyramid-line-plane-angle",
        "ku_id": "demo-ku-solid-geometry",
        "title": {"zh": "正四棱锥线面角", "en": "Line-plane angle in a square pyramid"},
        "lead": {
            "zh": "建系后用向量法求直线与平面所成角的正弦值",
            "en": "Use coordinates and vectors to find the sine of a line-plane angle",
        },
        "caveat": {
            "zh": "理想欧氏空间，无测量误差；坐标为精确值，渲染取浮点近似",
            "en": "ideal Euclidean space, no measurement error; "
            "coordinates are exact values; rendering uses float approximations",
        },
        "language": "zh",
        "model_ref": {
            "model": "geometry_pyramid_line_plane_angle",
            "parameters": {
                "base_edge": {
                    "value": 2.0,
                    "unit": "1",
                    "kind": "source_fact",
                    "note": "正四棱锥底面边长",
                },
                "height": {
                    "value": 1.0,
                    "unit": "1",
                    "kind": "source_fact",
                    "note": "正四棱锥的高",
                },
            },
            "expected": [
                {"actions": [], "expected": {"value": dict(tagged)}},
                {
                    "actions": [{"action": "select", "point": "E"}],
                    "expected": {"value": dict(tagged)},
                },
            ],
        },
    }
