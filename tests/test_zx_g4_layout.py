"""zx-study G4 paper-layout contract tests: pass case + failure codes."""

from services.paper_layout import page_dimensions_mm, verify_paper_layout

EXAM = {
    "paper_type": "exam",
    "paper_size": "A4",
    "orientation": "portrait",
    "columns": "single",
    "margins_mm": {"top": 15, "bottom": 15, "left": 25, "right": 15},
    "areas": [
        {"kind": "sealing_line", "x": 0, "y": 15, "w": 18, "h": 267},
        {"kind": "header", "x": 25, "y": 15, "w": 170, "h": 20},
        {"kind": "score_table", "x": 25, "y": 38, "w": 170, "h": 12},
        {"kind": "vertical_arithmetic", "x": 25, "y": 200, "w": 80, "h": 60},
        {"kind": "drawing", "x": 115, "y": 200, "w": 80, "h": 60},
    ],
}


def codes(result):
    return {issue["code"] for issue in result["issues"]}


def variant(**overrides):
    spec = {**EXAM, "areas": [dict(a) for a in EXAM["areas"]]}
    spec.update(overrides)
    return spec


def test_exam_layout_passes():
    assert verify_paper_layout(EXAM)["passed"]


def test_page_dimensions():
    assert page_dimensions_mm("A4", "portrait") == (210, 297)
    assert page_dimensions_mm("A3", "landscape") == (420, 297)
    assert page_dimensions_mm("8K", "portrait") == (273, 394)
    assert page_dimensions_mm("B4", "portrait") == (250, 353)


def test_l1_enums_and_margins():
    assert "unknown_paper_size" in codes(verify_paper_layout(variant(paper_size="A5")))
    assert "unknown_paper_type" in codes(
        verify_paper_layout(variant(paper_type="quiz"))
    )
    assert "unknown_columns" in codes(verify_paper_layout(variant(columns="triple")))
    spec = variant(margins_mm={"top": 2, "bottom": 15, "left": 25, "right": 15})
    assert "invalid_margin" in codes(verify_paper_layout(spec))
    spec = variant(margins_mm={"top": 15, "bottom": 15, "left": 25})
    assert "invalid_margin" in codes(verify_paper_layout(spec))


def test_l1_double_column_needs_width():
    # A4 portrait printable 170mm -> 85mm columns, passes the 80mm floor
    assert verify_paper_layout(variant(columns="double"))["passed"]
    spec = variant(
        columns="double",
        margins_mm={"top": 15, "bottom": 15, "left": 40, "right": 40},
    )
    assert "columns_too_narrow" in codes(verify_paper_layout(spec))


def test_l2_area_geometry():
    spec = variant()
    spec["areas"][1] = {"kind": "header", "x": 25, "y": 15, "w": 200, "h": 20}
    assert "area_outside_printable" in codes(verify_paper_layout(spec))
    spec = variant()
    spec["areas"][0] = {"kind": "sealing_line", "x": 0, "y": 15, "w": 40, "h": 267}
    assert "sealing_strip_too_wide" in codes(verify_paper_layout(spec))
    spec = variant()
    spec["areas"][1] = {"kind": "banner", "x": 25, "y": 15, "w": 170, "h": 20}
    assert "unknown_area_kind" in codes(verify_paper_layout(spec))
    assert "missing_areas" in codes(verify_paper_layout(variant(areas=[])))


def test_l3_overlap():
    spec = variant()
    spec["areas"][4] = {"kind": "drawing", "x": 60, "y": 200, "w": 80, "h": 60}
    assert "areas_overlap" in codes(verify_paper_layout(spec))


def test_l4_required_areas():
    spec = variant(areas=[a for a in EXAM["areas"] if a["kind"] != "sealing_line"])
    assert "required_area_missing" in codes(verify_paper_layout(spec))
    card = {
        "paper_type": "answer_card",
        "paper_size": "A4",
        "margins_mm": {"top": 15, "bottom": 15, "left": 15, "right": 15},
        "areas": [{"kind": "header", "x": 15, "y": 15, "w": 180, "h": 15}],
    }
    assert "required_area_missing" in codes(verify_paper_layout(card))
    card["areas"].append({"kind": "answer_card", "x": 15, "y": 35, "w": 180, "h": 200})
    assert verify_paper_layout(card)["passed"]


def test_l5_consistency():
    spec = variant(paper_type="worksheet")
    assert "sealing_line_not_exam" in codes(verify_paper_layout(spec))
    spec = variant()
    spec["areas"].append({"kind": "sealing_line", "x": 0, "y": 15, "w": 10, "h": 100})
    assert "multiple_sealing_lines" in codes(verify_paper_layout(spec))
    spec = variant()
    spec["areas"][3] = {**spec["areas"][3], "grid_type": "tianzi"}
    assert "grid_type_not_applicable" in codes(verify_paper_layout(spec))
    # double column + sealing strip eating the left margin
    spec = variant(
        columns="double",
        margins_mm={"top": 15, "bottom": 15, "left": 20, "right": 15},
    )
    spec["areas"] = [
        {"kind": "sealing_line", "x": 0, "y": 15, "w": 18, "h": 267},
        {"kind": "header", "x": 20, "y": 15, "w": 175, "h": 20},
    ]
    assert "sealing_eats_column" in codes(verify_paper_layout(spec))


COPYBOOK = {
    "paper_type": "copybook",
    "paper_size": "A4",
    "margins_mm": {"top": 15, "bottom": 15, "left": 15, "right": 15},
    "areas": [
        {
            "kind": "copybook_grid",
            "grid_type": "tianzi",
            "cell_mm": 15,
            "rows": 16,
            "cols": 12,
            "x": 15,
            "y": 15,
            "w": 180,
            "h": 240,
        },
    ],
}


def test_copybook_passes_and_grid_gates():
    assert verify_paper_layout(COPYBOOK)["passed"]
    for grid in ("mizi", "huigong", "pinyin_tianzi", "four_line"):
        spec = {**COPYBOOK, "areas": [{**COPYBOOK["areas"][0], "grid_type": grid}]}
        assert verify_paper_layout(spec)["passed"]
    spec = {**COPYBOOK, "areas": [{**COPYBOOK["areas"][0], "grid_type": "round"}]}
    assert "unknown_grid_type" in codes(verify_paper_layout(spec))
    spec = {**COPYBOOK, "areas": [{**COPYBOOK["areas"][0], "cell_mm": 5}]}
    assert "invalid_grid_cell" in codes(verify_paper_layout(spec))
    spec = {**COPYBOOK, "areas": [{**COPYBOOK["areas"][0], "rows": 20}]}
    assert "grid_rows_overflow" in codes(verify_paper_layout(spec))
    spec = {**COPYBOOK, "areas": [{**COPYBOOK["areas"][0], "cols": 13}]}
    assert "grid_cols_overflow" in codes(verify_paper_layout(spec))


def test_arithmetic_card_requires_vertical_area():
    spec = {
        "paper_type": "arithmetic_card",
        "paper_size": "B4",
        "orientation": "landscape",
        "columns": "double",
        "margins_mm": {"top": 12, "bottom": 12, "left": 15, "right": 15},
        "areas": [
            {"kind": "vertical_arithmetic", "x": 15, "y": 12, "w": 150, "h": 200},
        ],
    }
    assert verify_paper_layout(spec)["passed"]
