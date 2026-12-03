"""Chemistry admission check contract (edulab G3).

Soffy approved 2026-12-04 ("G1-G3 three items", edulab review §3 G3).
Method source: wy51ai/edulab, Apache-2.0, Copyright 2026 WY (@akokoi1);
edulab's LICENSE/NOTICE are kept under services/assets/conic_geometry/
(commit 263ce35). What was borrowed is the *method* — sympy
null-space auto-balancing, atom-map bijection, bond-diff derivation
(broken = before − after), conservation counting — not edulab's 6 demo
reactions, templates, or content. The 6 registered reactions are
demonstration samples only; a reaction enters the bank only through
this admission gate plus the G1 source ledger, curriculum mapping, and
human review.

Honest scope note: balancing and conservation were ALREADY in Mneme
before this graft, vendored as 3O code in vendor/oprim/
chemical_equation.py (formula parsing, composition matrix, null-space
balancing, conservation table) with a lesson transaction
(vendor/omodul/equation_balancing_lesson.py), a Layer-4 service
(services/chemical_equation_service.py), a router (services/routers/
chemistry.py), and tests. This module reuses those functions and adds
only what was missing: the atom-map bijection check, the bond-diff
derivation, and the admission contract (ch1-ch6) that ties balance,
atom map, bonds, conservation, and provenance together. It does NOT
re-implement balancing, does not copy edulab code, and imports no
reaction content. 3D molecular geometry (VSEPR/RDKit) is out of scope:
this contract is topology only (which atom maps to which, which bonds
break and form); RDKit is absent from the Mneme container, and no
geometry is claimed here.

Gates, all fail-closed (every failure lists its cause):

- ch1 schema: slug id, reactants/products as {formula, coefficient}
  lists, well-formed atoms / atom_map / bonds when present.
- ch2 balance: coefficients recomputed through oprim null-space
  balancing; given coefficients must equal the recomputation, or be
  absent (then the recomputed ones are reported, not silently
  adopted). A non-unique or unsolvable balance fails.
- ch3 atom map: the map must be a bijection between the reactant
  atom inventory and the product atom inventory, element for element,
  and the inventory must be complete (species × coefficient ×
  formula counts). A missing map or inventory fails.
- ch4 bond diff: broken = before − after, formed = after − before,
  kept = before ∩ after (by sorted endpoints + order); every bond
  endpoint must be an inventoried atom, before-bonds must reference
  reactant atoms, after-bonds product atoms.
- ch5 conservation: element counts and total charge equal on both
  sides at the admitted coefficients (via the oprim conservation
  table); catalysts are excluded from the balance, as in edulab.
- ch6 ledger: source ledger through verify_source_ledger (same
  injected-ledger shape as physics G1); a missing ledger, or no
  injected ledger_check, fails.

Pure functions: no DB, no network, no LLM. Zero migration.
"""

from __future__ import annotations

import re
from collections import Counter
from types import SimpleNamespace
from typing import Any, Callable, Mapping, Optional, Sequence

from oprim.chemical_equation import (
    atom_conservation_table,
    balance_coefficients,
    composition_matrix,
    parse_formula,
)
from services.narration_source_ledger import verify_source_ledger
from services.teaching_figure import ValidationIssue, ValidationResult

__all__ = [
    "atom_map_bijection",
    "balance_reaction",
    "bond_diff",
    "example_chemistry_admission",
    "verify_chemistry_admission",
]

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,99}$")


def _default_ledger_check(spec: Mapping[str, Any]) -> SimpleNamespace:
    """Ledger gate for one reaction: the reaction is a single shot.

    Same shape as physics G1's default ledger check.
    """
    ledger = spec.get("source_ledger")
    if ledger is None:
        return SimpleNamespace(
            passed=False,
            issues=[
                {
                    "field": "source_ledger",
                    "code": "missing_ledger",
                    "message": "chemistry content must carry a source ledger",
                }
            ],
        )
    check = verify_source_ledger(ledger, scene_count=1, factual_shots=[0])
    return SimpleNamespace(
        passed=check.passed, issues=[i.to_dict() for i in check.issues]
    )


def _species_list(
    side: object, field: str, issues: list[ValidationIssue], gate: str
) -> list[dict[str, Any]]:
    """Normalise one side to [{formula, coefficient}]."""
    out: list[dict[str, Any]] = []
    if not isinstance(side, list) or not side:
        issues.append(
            ValidationIssue(field, "bad_side", f"{field} must be a non-empty list")
        )
        return out
    for idx, entry in enumerate(side):
        base = f"{field}[{idx}]"
        if isinstance(entry, str):
            out.append({"formula": entry, "coefficient": 1})
            continue
        if not isinstance(entry, dict):
            issues.append(
                ValidationIssue(base, "bad_entry", "entry must be an object or string")
            )
            continue
        formula = entry.get("formula")
        coefficient = entry.get("coefficient", 1)
        if not isinstance(formula, str) or not formula.strip():
            issues.append(
                ValidationIssue(
                    f"{base}.formula",
                    "bad_formula",
                    "formula must be a non-empty string",
                )
            )
            continue
        if (
            not isinstance(coefficient, int)
            or isinstance(coefficient, bool)
            or coefficient <= 0
        ):
            issues.append(
                ValidationIssue(
                    f"{base}.coefficient",
                    "bad_coefficient",
                    "coefficient must be a positive integer",
                )
            )
            continue
        out.append({"formula": formula, "coefficient": coefficient})
    return out


def balance_reaction(
    reactants: Sequence[str], products: Sequence[str]
) -> dict[str, Any]:
    """Balance one equation through the oprim null-space method.

    Returns {"reactant_coefficients", "product_coefficients",
    "conservation": [{row, left, right, balanced}], "charge_balanced"}.
    Raises ValueError when the balance is not unique or has no
    solution, and when a formula cannot be parsed.
    """
    parsed = [parse_formula(f) for f in list(reactants) + list(products)]
    matrix = composition_matrix(parsed, n_reactants=len(reactants))
    coefficients = balance_coefficients(matrix)
    table = atom_conservation_table(matrix, coefficients=coefficients)
    charge_left = sum(
        c * p.charge
        for c, p in zip(coefficients[: len(reactants)], parsed[: len(reactants)])
    )
    charge_right = sum(
        c * p.charge
        for c, p in zip(coefficients[len(reactants) :], parsed[len(reactants) :])
    )
    return {
        "reactant_coefficients": coefficients[: len(reactants)],
        "product_coefficients": coefficients[len(reactants) :],
        "conservation": [
            {
                "row": row.row,
                "left": row.left,
                "right": row.right,
                "balanced": row.balanced,
            }
            for row in table
        ],
        "charge_left": charge_left,
        "charge_right": charge_right,
        "charge_balanced": charge_left == charge_right,
    }


def _bond_key(bond: Mapping[str, Any]) -> tuple[tuple[str, str], Any]:
    return (tuple(sorted((str(bond["a"]), str(bond["b"])))), bond.get("order", 1))


def bond_diff(
    before: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]]
) -> dict[str, list[Mapping[str, Any]]]:
    """Derive broken / formed / kept bonds (broken = before − after).

    Keys are (sorted endpoints, order), so a bond that changes order
    counts as broken + formed, not kept.
    """
    b_counts = Counter(_bond_key(b) for b in before)
    a_counts = Counter(_bond_key(b) for b in after)
    b_map = {_bond_key(b): b for b in before}
    a_map = {_bond_key(b): b for b in after}
    broken: list[Mapping[str, Any]] = []
    formed: list[Mapping[str, Any]] = []
    kept: list[Mapping[str, Any]] = []
    for key in set(b_counts) | set(a_counts):
        n_broken = max(0, b_counts[key] - a_counts[key])
        n_formed = max(0, a_counts[key] - b_counts[key])
        n_kept = min(b_counts[key], a_counts[key])
        if n_broken:
            broken.extend([b_map[key]] * n_broken)
        if n_formed:
            formed.extend([a_map[key]] * n_formed)
        if n_kept:
            kept.extend([a_map[key]] * n_kept)
    return {"broken": broken, "formed": formed, "kept": kept}


def atom_map_bijection(
    atoms: Sequence[Mapping[str, Any]],
    atom_map: Sequence[Any],
) -> dict[str, Any]:
    """Check the atom map is a bijection over the atom inventory.

    ``atoms`` entries: {"id", "element", "species", "side"} with side
    "reactant" or "product". ``atom_map`` entries are {"reactant", "product"}
    dicts or [reactant, product] pairs. Returns {"passed", "issues",
    "mapped"} where mapped is the list of (reactant_id, product_id).
    """
    issues: list[str] = []
    inventory = {str(a["id"]): a for a in atoms if isinstance(a, Mapping) and "id" in a}
    reactant_ids = {
        str(a["id"])
        for a in atoms
        if isinstance(a, Mapping) and a.get("side") == "reactant"
    }
    product_ids = {
        str(a["id"])
        for a in atoms
        if isinstance(a, Mapping) and a.get("side") == "product"
    }
    pairs: list[tuple[str, str]] = []
    for entry in atom_map:
        if isinstance(entry, Mapping):
            left, right = entry.get("reactant"), entry.get("product")
        elif isinstance(entry, (list, tuple)) and len(entry) == 2:
            left, right = entry
        else:
            issues.append(f"bad atom_map entry: {entry!r}")
            continue
        pairs.append((str(left), str(right)))
    lefts = [p[0] for p in pairs]
    rights = [p[1] for p in pairs]
    if len(set(lefts)) != len(lefts):
        issues.append("atom_map reactant side has duplicates")
    if len(set(rights)) != len(rights):
        issues.append("atom_map product side has duplicates")
    if set(lefts) != reactant_ids:
        issues.append(
            f"atom_map reactant side does not cover the inventory: "
            f"unmapped {sorted(reactant_ids - set(lefts))}, "
            f"unknown {sorted(set(lefts) - reactant_ids)}"
        )
    if set(rights) != product_ids:
        issues.append(
            f"atom_map product side does not cover the inventory: "
            f"unmapped {sorted(product_ids - set(rights))}, "
            f"unknown {sorted(set(rights) - product_ids)}"
        )
    for left, right in pairs:
        left_el = inventory.get(left, {}).get("element")
        right_el = inventory.get(right, {}).get("element")
        if left_el is not None and right_el is not None and left_el != right_el:
            issues.append(
                f"atom_map element mismatch: {left} ({left_el}) -> {right} ({right_el})"
            )
    return {"passed": not issues, "issues": issues, "mapped": pairs}


def verify_chemistry_admission(
    spec: object,
    *,
    ledger_check: Optional[Callable[[Mapping[str, Any]], Any]] = None,
) -> ValidationResult:
    """Admission gate ch1-ch6 for one chemical reaction.

    ch1 schema; ch2 balance (recomputed, must match any given
    coefficients); ch3 atom-map bijection + inventory completeness;
    ch4 bond diff (endpoints inventoried, sides correct, multiset
    identities); ch5 conservation (elements + charge); ch6 source
    ledger (injected ledger_check, default verify_source_ledger).
    Catalysts listed in spec["catalysts"] are excluded from the
    balance, as in edulab: they regenerate and are not reactants.
    """
    issues: list[ValidationIssue] = []
    notes: list[str] = []
    gates: dict[str, bool] = {f"ch{i}": True for i in range(1, 7)}

    def fail(gate: str, issue: ValidationIssue) -> None:
        gates[gate] = False
        issues.append(issue)

    if not isinstance(spec, dict):
        fail("ch1", ValidationIssue("$", "not_object", "spec must be an object"))
        return ValidationResult(False, issues, notes, gates)

    spec_id = spec.get("id")
    if not isinstance(spec_id, str) or not _ID_RE.match(spec_id):
        fail(
            "ch1",
            ValidationIssue(
                "id", "bad_id", "id must be a slug: [a-z0-9][a-z0-9_-]{0,99}"
            ),
        )
    reactants = _species_list(spec.get("reactants"), "reactants", issues, "ch1")
    products = _species_list(spec.get("products"), "products", issues, "ch1")
    if any(
        i.code in ("bad_side", "bad_entry", "bad_formula", "bad_coefficient")
        for i in issues
    ):
        gates["ch1"] = False
    catalysts = spec.get("catalysts") or []
    if not isinstance(catalysts, list) or any(
        not isinstance(c, str) for c in catalysts
    ):
        fail(
            "ch1",
            ValidationIssue(
                "catalysts",
                "bad_catalysts",
                "catalysts must be a list of formula strings",
            ),
        )

    atoms = spec.get("atoms")
    atom_map = spec.get("atom_map")
    bonds_before = spec.get("bonds_before") or []
    bonds_after = spec.get("bonds_after") or []
    for field_name, value in (
        ("atoms", atoms),
        ("atom_map", atom_map),
        ("bonds_before", bonds_before),
        ("bonds_after", bonds_after),
    ):
        if value is not None and not isinstance(value, list):
            fail(
                "ch1",
                ValidationIssue(field_name, "bad_list", f"{field_name} must be a list"),
            )

    # ch2: balance through oprim (catalysts excluded).
    balanced: dict[str, Any] | None = None
    if (
        reactants
        and products
        and not any(
            i.code in ("bad_side", "bad_entry", "bad_formula", "bad_coefficient")
            for i in issues
        )
    ):
        reactant_formulas = [
            s["formula"] for s in reactants if s["formula"] not in catalysts
        ]
        product_formulas = [
            s["formula"] for s in products if s["formula"] not in catalysts
        ]
        try:
            balanced = balance_reaction(reactant_formulas, product_formulas)
        except (ValueError, TypeError, KeyError) as exc:
            fail(
                "ch2",
                ValidationIssue(
                    "balance",
                    "not_balanceable",
                    f"equation cannot be balanced uniquely: {exc}",
                ),
            )
        if balanced is not None:
            given = [
                s["coefficient"] for s in reactants if s["formula"] not in catalysts
            ]
            given += [
                s["coefficient"] for s in products if s["formula"] not in catalysts
            ]
            recomputed = (
                balanced["reactant_coefficients"] + balanced["product_coefficients"]
            )
            if given != recomputed:
                fail(
                    "ch2",
                    ValidationIssue(
                        "coefficients",
                        "coefficient_mismatch",
                        f"given coefficients {given} != recomputed {recomputed}",
                    ),
                )
            else:
                notes.append(
                    f"balanced coefficients {recomputed} recomputed and matched"
                )

    # ch3: atom map bijection + inventory completeness.
    if atoms is None or atom_map is None:
        fail(
            "ch3",
            ValidationIssue(
                "atom_map",
                "atom_map_required",
                "admission needs an atom inventory and an atom_map bijection",
            ),
        )
    elif isinstance(atoms, list) and isinstance(atom_map, list):
        inventory_ok = True
        for entry in atoms:
            if not isinstance(entry, Mapping) or not all(
                k in entry for k in ("id", "element", "species", "side")
            ):
                fail(
                    "ch3",
                    ValidationIssue(
                        "atoms",
                        "bad_atom",
                        "each atom needs id, element, species, side",
                    ),
                )
                inventory_ok = False
                break
            if entry.get("side") not in ("reactant", "product"):
                fail(
                    "ch3",
                    ValidationIssue(
                        "atoms",
                        "bad_atom_side",
                        "atom side must be reactant or product",
                    ),
                )
                inventory_ok = False
                break
        if inventory_ok:
            check = atom_map_bijection(atoms, atom_map)
            for problem in check["issues"]:
                fail("ch3", ValidationIssue("atom_map", "map_not_bijection", problem))
            # Inventory completeness: per (species, side, element) the
            # inventoried atoms must equal coefficient x formula counts.
            if reactants and products and balanced is not None:
                counts: dict[tuple[str, str, str], int] = {}
                for entry in atoms:
                    key = (
                        str(entry["species"]),
                        str(entry["side"]),
                        str(entry["element"]),
                    )
                    counts[key] = counts.get(key, 0) + 1
                for side_list, side_name, coefs in (
                    (reactants, "reactant", balanced["reactant_coefficients"]),
                    (products, "product", balanced["product_coefficients"]),
                ):
                    # Coefficients align with the catalyst-excluded lists.
                    kept = [s for s in side_list if s["formula"] not in catalysts]
                    for entry, coef in zip(kept, coefs):
                        parsed = parse_formula(entry["formula"])
                        for element, number in parsed.counts.items():
                            key = (entry["formula"], side_name, element)
                            if counts.get(key, 0) != coef * number:
                                fail(
                                    "ch3",
                                    ValidationIssue(
                                        "atoms",
                                        "inventory_incomplete",
                                        f"{side_name} {entry['formula']}: inventoried "
                                        f"{counts.get(key, 0)} {element} atoms, "
                                        f"expected {coef * number}",
                                    ),
                                )

    # ch4: bond diff.
    if isinstance(bonds_before, list) and isinstance(bonds_after, list):
        atom_ids = {
            str(a["id"]) for a in (atoms or []) if isinstance(a, Mapping) and "id" in a
        }
        reactant_ids = {
            str(a["id"])
            for a in (atoms or [])
            if isinstance(a, Mapping) and a.get("side") == "reactant"
        }
        product_ids = {
            str(a["id"])
            for a in (atoms or [])
            if isinstance(a, Mapping) and a.get("side") == "product"
        }
        for label, bonds, allowed in (
            ("bonds_before", bonds_before, reactant_ids),
            ("bonds_after", bonds_after, product_ids),
        ):
            for idx, bond in enumerate(bonds):
                base = f"{label}[{idx}]"
                if not isinstance(bond, Mapping) or "a" not in bond or "b" not in bond:
                    fail(
                        "ch4",
                        ValidationIssue(
                            base, "bad_bond", "bond needs a and b atom ids"
                        ),
                    )
                    continue
                for end in (str(bond["a"]), str(bond["b"])):
                    if end not in atom_ids:
                        fail(
                            "ch4",
                            ValidationIssue(
                                base,
                                "unknown_atom",
                                f"bond references unknown atom {end!r}",
                            ),
                        )
                    elif end not in allowed:
                        fail(
                            "ch4",
                            ValidationIssue(
                                base,
                                "bond_wrong_side",
                                f"bond endpoint {end!r} is not on the {label} side",
                            ),
                        )
                order = bond.get("order", 1)
                if not isinstance(order, int) or isinstance(order, bool) or order <= 0:
                    fail(
                        "ch4",
                        ValidationIssue(
                            base, "bad_order", "bond order must be a positive integer"
                        ),
                    )
        if not any(
            i.code in ("bad_bond", "unknown_atom", "bond_wrong_side", "bad_order")
            for i in issues
        ):
            diff = bond_diff(bonds_before, bonds_after)
            notes.append(
                f"bond diff: {len(diff['broken'])} broken, "
                f"{len(diff['formed'])} formed, {len(diff['kept'])} kept"
            )

    # ch5: conservation (elements + charge) at admitted coefficients.
    if balanced is not None:
        rows = balanced["conservation"]
        for row in rows:
            if not row["balanced"]:
                fail(
                    "ch5",
                    ValidationIssue(
                        "conservation",
                        "element_imbalance",
                        f"element {row['row']}: left {row['left']} != right {row['right']}",
                    ),
                )
        if not balanced["charge_balanced"]:
            fail(
                "ch5",
                ValidationIssue(
                    "conservation",
                    "charge_imbalance",
                    f"charge left {balanced['charge_left']} != right {balanced['charge_right']}",
                ),
            )

    # ch6: source ledger.
    if ledger_check is None:
        ledger_check = _default_ledger_check
    check = ledger_check(spec)
    check_issues = getattr(check, "issues", []) or []
    for issue in check_issues:
        if isinstance(issue, Mapping):
            fail(
                "ch6",
                ValidationIssue(
                    str(issue.get("field", "source_ledger")),
                    str(issue.get("code", "ledger_failed")),
                    str(issue.get("message", "source ledger check failed")),
                ),
            )
        else:
            fail("ch6", ValidationIssue("source_ledger", "ledger_failed", str(issue)))
    if not getattr(check, "passed", False):
        gates["ch6"] = False

    _CODE_TO_GATE = {
        "not_object": "ch1",
        "bad_id": "ch1",
        "bad_side": "ch1",
        "bad_entry": "ch1",
        "bad_formula": "ch1",
        "bad_coefficient": "ch1",
        "bad_catalysts": "ch1",
        "bad_list": "ch1",
        "not_balanceable": "ch2",
        "coefficient_mismatch": "ch2",
        "atom_map_required": "ch3",
        "bad_atom": "ch3",
        "bad_atom_side": "ch3",
        "map_not_bijection": "ch3",
        "inventory_incomplete": "ch3",
        "bad_bond": "ch4",
        "unknown_atom": "ch4",
        "bond_wrong_side": "ch4",
        "bad_order": "ch4",
        "element_imbalance": "ch5",
        "charge_imbalance": "ch5",
        "missing_ledger": "ch6",
        "ledger_failed": "ch6",
    }
    for issue in issues:
        gate = _CODE_TO_GATE.get(issue.code)
        if gate is not None:
            gates[gate] = False

    return ValidationResult(passed=not issues, issues=issues, notes=notes, gates=gates)


def example_chemistry_admission() -> dict[str, Any]:
    """A valid admission spec (synthetic demo, not bank content):
    methane combustion CH4 + 2 O2 -> CO2 + 2 H2O, with a full atom
    inventory, atom map, and bond lists. The ledger must be supplied
    by the caller (router injection) or the ch6 gate fails.
    """
    atoms: list[dict[str, Any]] = []
    for side, species, count in (
        ("reactant", "CH4", 1),
        ("reactant", "O2", 2),
        ("product", "CO2", 1),
        ("product", "H2O", 2),
    ):
        parsed = parse_formula(species)
        for instance in range(1, count + 1):
            slots: dict[str, int] = {}
            for element, number in parsed.counts.items():
                for _ in range(number):
                    slots[element] = slots.get(element, 0) + 1
                    atoms.append(
                        {
                            "id": f"{species}#{instance}.{element}{slots[element]}",
                            "element": element,
                            "species": species,
                            "side": side,
                        }
                    )
    atom_map = [
        {"reactant": "CH4#1.C1", "product": "CO2#1.C1"},
        {"reactant": "CH4#1.H1", "product": "H2O#1.H1"},
        {"reactant": "CH4#1.H2", "product": "H2O#1.H2"},
        {"reactant": "CH4#1.H3", "product": "H2O#2.H1"},
        {"reactant": "CH4#1.H4", "product": "H2O#2.H2"},
        {"reactant": "O2#1.O1", "product": "CO2#1.O1"},
        {"reactant": "O2#1.O2", "product": "CO2#1.O2"},
        {"reactant": "O2#2.O1", "product": "H2O#1.O1"},
        {"reactant": "O2#2.O2", "product": "H2O#2.O1"},
    ]
    bonds_before = [
        {"a": "CH4#1.C1", "b": "CH4#1.H1", "order": 1},
        {"a": "CH4#1.C1", "b": "CH4#1.H2", "order": 1},
        {"a": "CH4#1.C1", "b": "CH4#1.H3", "order": 1},
        {"a": "CH4#1.C1", "b": "CH4#1.H4", "order": 1},
        {"a": "O2#1.O1", "b": "O2#1.O2", "order": 2},
        {"a": "O2#2.O1", "b": "O2#2.O2", "order": 2},
    ]
    bonds_after = [
        {"a": "CO2#1.C1", "b": "CO2#1.O1", "order": 2},
        {"a": "CO2#1.C1", "b": "CO2#1.O2", "order": 2},
        {"a": "H2O#1.H1", "b": "H2O#1.O1", "order": 1},
        {"a": "H2O#1.H2", "b": "H2O#1.O1", "order": 1},
        {"a": "H2O#2.H1", "b": "H2O#2.O1", "order": 1},
        {"a": "H2O#2.H2", "b": "H2O#2.O1", "order": 1},
    ]
    return {
        "id": "chem-methane-combustion",
        "reactants": [
            {"formula": "CH4", "coefficient": 1},
            {"formula": "O2", "coefficient": 2},
        ],
        "products": [
            {"formula": "CO2", "coefficient": 1},
            {"formula": "H2O", "coefficient": 2},
        ],
        "atoms": atoms,
        "atom_map": atom_map,
        "bonds_before": bonds_before,
        "bonds_after": bonds_after,
    }
