"""Offline paper layout schema contract (zx-study G4, clean rewrite).

Method adapted from 132465798a/zx-study (正贤学习平台, MIT, Copyright
(c) 2026 正贤, https://github.com/132465798a/zx-study), approved by
Soffy 2026-12-14 ("G4也接", right after G1-G3) from the review report
zx审查与Mneme对照.md. Source files consulted for the *schema shape
only*: shared/print.ts (paper sizes, columns, answer card, sealing
line, score table), electron/print/document.ts and
src/views/print/parts/ (composition grid, four-line grid, tianzi /
mizi / huigong / pinyin-tianzi copybook grids, vertical-arithmetic
and drawing areas). No Electron print implementation, no HTML/CSS
template and no upstream asset was ported; this is a clean Python
rewrite of the layout vocabulary as a fail-closed pure-function gate.

Why: Mneme's ExamSheet (wrong-notebook graft, services/exam_sheet.py)
assembles and exports papers but has no layout dimension -- A4 is
hard-coded in its print CSS. This contract validates a paper layout
spec before any renderer consumes it: size/column/area/grid types
from declared enums, areas inside the page geometry, required areas
per paper type, no overlapping reserved areas, and answer-card /
sealing-line consistency. It renders nothing.

Pure functions: no DB, no network, no LLM. Issue shape matches
services.learner_evidence / services.zx_study_contracts
(gate / field / code / message), fail-closed throughout.
"""

from __future__ import annotations

from typing import Mapping, Sequence

# ── declared vocabulary ───────────────────────────────────────────────────

PAPER_SIZES_MM = {
    "A4": (210, 297),
    "A3": (297, 420),
    "B4": (250, 353),
    "8K": (273, 394),
}
"""Portrait (width, height) in mm. 8K is the Chinese 8开 sheet."""

ORIENTATIONS = frozenset({"portrait", "landscape"})
COLUMN_MODES = frozenset({"single", "double"})
PAPER_TYPES = frozenset(
    {"exam", "answer_card", "copybook", "arithmetic_card", "worksheet"}
)

AREA_KINDS = frozenset(
    {
        "header",
        "score_table",
        "sealing_line",
        "answer_card",
        "vertical_arithmetic",
        "drawing",
        "composition_grid",
        "copybook_grid",
    }
)

COPYBOOK_GRIDS = frozenset({"tianzi", "mizi", "huigong", "pinyin_tianzi", "four_line"})
"""田字格 / 米字格 / 回宫格 / 拼音田字格 / 四线三格."""

GRID_AREA_KINDS = frozenset({"copybook_grid", "composition_grid"})

REQUIRED_AREAS = {
    "exam": frozenset({"header", "sealing_line"}),
    "answer_card": frozenset({"answer_card"}),
    "copybook": frozenset({"copybook_grid"}),
    "arithmetic_card": frozenset({"vertical_arithmetic"}),
    "worksheet": frozenset({"header"}),
}

MIN_MARGIN_MM = 5
MIN_COLUMN_WIDTH_MM = 80
MAX_SEALING_STRIP_MM = 25
MIN_GRID_CELL_MM = 8
MAX_GRID_CELL_MM = 30


def _issue(issues: list, gate: str, field: str, code: str, message: str) -> None:
    issues.append({"gate": gate, "field": field, "code": code, "message": message})


def _non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def page_dimensions_mm(paper_size: str, orientation: str) -> tuple:
    width, height = PAPER_SIZES_MM[paper_size]
    if orientation == "landscape":
        return (height, width)
    return (width, height)


def verify_paper_layout(spec: object) -> dict:
    """Validate one offline paper layout spec (gates l1-l6).

    Spec shape::

        {
          "paper_type": "exam",
          "paper_size": "A4" | "A3" | "B4" | "8K",
          "orientation": "portrait" | "landscape",
          "columns": "single" | "double",
          "margins_mm": {"top": 15, "bottom": 15, "left": 20, "right": 15},
          "areas": [
            {"kind": "sealing_line", "x": 0, "y": 15, "w": 18, "h": 267},
            {"kind": "copybook_grid", "grid_type": "tianzi",
             "cell_mm": 15, "rows": 10, "x": .., "y": .., "w": .., "h": ..},
            ...
          ],
        }

    Coordinates are mm from the page's top-left corner. Gates:
    l1 spec enums + margins; l2 area kinds + geometry inside the
    printable area (sealing strip excepted, it lives at the left
    edge); l3 reserved areas never overlap; l4 required areas per
    paper type; l5 answer-card / sealing-line / grid consistency;
    l6 copybook grid cell geometry.
    """
    issues: list = []
    layout = spec if isinstance(spec, Mapping) else None
    if layout is None:
        _issue(issues, "l1", "spec", "not_an_object", "layout spec must be an object")
        return {"passed": False, "issues": issues}

    # l1: enums and margins
    paper_type = layout.get("paper_type")
    if paper_type not in PAPER_TYPES:
        _issue(
            issues,
            "l1",
            "spec.paper_type",
            "unknown_paper_type",
            f"paper_type must be one of {sorted(PAPER_TYPES)}",
        )
    paper_size = layout.get("paper_size")
    if paper_size not in PAPER_SIZES_MM:
        _issue(
            issues,
            "l1",
            "spec.paper_size",
            "unknown_paper_size",
            f"paper_size must be one of {sorted(PAPER_SIZES_MM)}",
        )
    orientation = layout.get("orientation", "portrait")
    if orientation not in ORIENTATIONS:
        _issue(
            issues,
            "l1",
            "spec.orientation",
            "unknown_orientation",
            "orientation must be portrait or landscape",
        )
    columns = layout.get("columns", "single")
    if columns not in COLUMN_MODES:
        _issue(
            issues,
            "l1",
            "spec.columns",
            "unknown_columns",
            "columns must be single or double",
        )
    margins = layout.get("margins_mm")
    margins = margins if isinstance(margins, Mapping) else {}
    for side in ("top", "bottom", "left", "right"):
        value = margins.get(side)
        if not _is_number(value) or value < MIN_MARGIN_MM:
            _issue(
                issues,
                "l1",
                f"spec.margins_mm.{side}",
                "invalid_margin",
                f"margin {side} must be at least {MIN_MARGIN_MM}mm; "
                "undeclared margins fail closed",
            )
    if issues:
        return {"passed": False, "issues": issues}

    page_w, page_h = page_dimensions_mm(paper_size, orientation)
    printable = {
        "x0": margins["left"],
        "y0": margins["top"],
        "x1": page_w - margins["right"],
        "y1": page_h - margins["bottom"],
    }
    if printable["x1"] <= printable["x0"] or printable["y1"] <= printable["y0"]:
        _issue(
            issues,
            "l1",
            "spec.margins_mm",
            "margins_consume_page",
            "margins leave no printable area",
        )
        return {"passed": False, "issues": issues}
    if columns == "double":
        column_width = (printable["x1"] - printable["x0"]) / 2
        if column_width < MIN_COLUMN_WIDTH_MM:
            _issue(
                issues,
                "l1",
                "spec.columns",
                "columns_too_narrow",
                f"double column leaves {column_width:.0f}mm per column, below "
                f"the {MIN_COLUMN_WIDTH_MM}mm floor; use a larger sheet or "
                "single column",
            )

    areas = layout.get("areas")
    if not isinstance(areas, Sequence) or isinstance(areas, str) or not areas:
        _issue(
            issues,
            "l2",
            "spec.areas",
            "missing_areas",
            "layout must declare its reserved areas",
        )
        return {"passed": False, "issues": issues}

    # l2: area kinds and geometry
    parsed: list = []
    for idx, raw in enumerate(areas):
        field = f"spec.areas[{idx}]"
        area = raw if isinstance(raw, Mapping) else None
        if area is None:
            _issue(issues, "l2", field, "not_an_object", "area must be an object")
            continue
        kind = area.get("kind")
        if kind not in AREA_KINDS:
            _issue(
                issues,
                "l2",
                f"{field}.kind",
                "unknown_area_kind",
                f"area kind must be one of {sorted(AREA_KINDS)}",
            )
            continue
        rect = {}
        valid_rect = True
        for key in ("x", "y", "w", "h"):
            value = area.get(key)
            if (
                not _is_number(value)
                or (key in ("w", "h") and value <= 0)
                or (key in ("x", "y") and value < 0)
            ):
                _issue(
                    issues,
                    "l2",
                    f"{field}.{key}",
                    "invalid_rect",
                    f"area {key} must be a number (w/h positive, x/y non-negative)",
                )
                valid_rect = False
            else:
                rect[key] = value
        if not valid_rect:
            continue
        if kind == "sealing_line":
            if (
                rect["x"] + rect["w"] > MAX_SEALING_STRIP_MM
                or rect["w"] > MAX_SEALING_STRIP_MM
            ):
                _issue(
                    issues,
                    "l2",
                    field,
                    "sealing_strip_too_wide",
                    f"sealing line is a left-edge strip at most "
                    f"{MAX_SEALING_STRIP_MM}mm wide including its offset",
                )
            if rect["y"] + rect["h"] > page_h:
                _issue(
                    issues,
                    "l2",
                    field,
                    "area_outside_page",
                    "sealing strip extends past the page bottom",
                )
        else:
            if (
                rect["x"] < printable["x0"]
                or rect["y"] < printable["y0"]
                or rect["x"] + rect["w"] > printable["x1"]
                or rect["y"] + rect["h"] > printable["y1"]
            ):
                _issue(
                    issues,
                    "l2",
                    field,
                    "area_outside_printable",
                    "reserved area must fit inside the printable area "
                    "(page minus margins)",
                )
        parsed.append((idx, kind, rect, area))

    # l3: no overlapping reserved areas
    for i in range(len(parsed)):
        for j in range(i + 1, len(parsed)):
            idx_a, kind_a, a, _ = parsed[i]
            idx_b, kind_b, b, _ = parsed[j]
            overlap_x = a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
            overlap_y = a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]
            if overlap_x and overlap_y:
                _issue(
                    issues,
                    "l3",
                    f"spec.areas[{idx_b}]",
                    "areas_overlap",
                    f"{kind_b} area overlaps {kind_a} area "
                    f"(areas[{idx_a}]); reserved areas never overlap",
                )

    # l4: required areas per paper type
    present = {kind for _, kind, _, _ in parsed}
    for required in sorted(REQUIRED_AREAS[paper_type] - present):
        _issue(
            issues,
            "l4",
            "spec.areas",
            "required_area_missing",
            f"paper_type {paper_type} requires a {required} area",
        )

    # l5: consistency
    for idx, kind, rect, area in parsed:
        field = f"spec.areas[{idx}]"
        if kind == "sealing_line" and paper_type != "exam":
            _issue(
                issues,
                "l5",
                field,
                "sealing_line_not_exam",
                "sealing line belongs to exam papers only",
            )
        if kind == "answer_card" and paper_type == "copybook":
            _issue(
                issues,
                "l5",
                field,
                "answer_card_on_copybook",
                "a copybook sheet carries no answer card",
            )
        grid_type = area.get("grid_type")
        if kind in GRID_AREA_KINDS:
            if kind == "copybook_grid" and grid_type not in COPYBOOK_GRIDS:
                _issue(
                    issues,
                    "l5",
                    f"{field}.grid_type",
                    "unknown_grid_type",
                    f"copybook grid_type must be one of {sorted(COPYBOOK_GRIDS)}",
                )
            if kind == "composition_grid" and grid_type is not None:
                _issue(
                    issues,
                    "l5",
                    f"{field}.grid_type",
                    "grid_type_not_applicable",
                    "composition grid has no copybook grid_type",
                )
        elif grid_type is not None:
            _issue(
                issues,
                "l5",
                f"{field}.grid_type",
                "grid_type_not_applicable",
                "grid_type belongs to copybook_grid areas only",
            )
    sealing = [rect for _, kind, rect, _ in parsed if kind == "sealing_line"]
    if sealing and columns == "double":
        strip_end = max(rect["x"] + rect["w"] for rect in sealing)
        if margins["left"] < strip_end + MIN_MARGIN_MM:
            _issue(
                issues,
                "l5",
                "spec.margins_mm.left",
                "sealing_eats_column",
                "double column with a sealing line needs left margin beyond "
                "the strip, or the strip eats the left column",
            )
    if len(sealing) > 1:
        _issue(
            issues,
            "l5",
            "spec.areas",
            "multiple_sealing_lines",
            "a paper has at most one sealing line",
        )

    # l6: copybook grid geometry
    for idx, kind, rect, area in parsed:
        if kind != "copybook_grid":
            continue
        field = f"spec.areas[{idx}]"
        cell = area.get("cell_mm")
        if not _is_number(cell) or not (MIN_GRID_CELL_MM <= cell <= MAX_GRID_CELL_MM):
            _issue(
                issues,
                "l6",
                f"{field}.cell_mm",
                "invalid_grid_cell",
                f"copybook cell must be {MIN_GRID_CELL_MM}-{MAX_GRID_CELL_MM}mm",
            )
            continue
        rows = area.get("rows")
        if rows is not None:
            if not isinstance(rows, int) or isinstance(rows, bool) or rows <= 0:
                _issue(
                    issues,
                    "l6",
                    f"{field}.rows",
                    "invalid_grid_rows",
                    "copybook rows must be a positive integer",
                )
            elif rows * cell > rect["h"] + 0.5:
                _issue(
                    issues,
                    "l6",
                    f"{field}.rows",
                    "grid_rows_overflow",
                    "declared rows x cell size overflow the grid area height",
                )
        cols = area.get("cols")
        if cols is not None and _is_number(cols) and cols * cell > rect["w"] + 0.5:
            _issue(
                issues,
                "l6",
                f"{field}.cols",
                "grid_cols_overflow",
                "declared cols x cell size overflow the grid area width",
            )

    return {"passed": not issues, "issues": issues}
