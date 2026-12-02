"""Food Web results helpers (sespy >= 1.22.0)."""
from __future__ import annotations

import csv
import io

from sespy_app.modules import _food_web_view as v


def _row(i, label="Lab", level=1.0, role="basal", **kw):
    r = {"id": i, "label": label, "trophic_level": level, "role": role,
         "K": 0.0, "K_bu": 0.0, "K_td": 0.0, "K_dir": 0.0, "K_indir": 0.0,
         "TI3": 0.0, "impact": 0.0, "negative_share": 0.0}
    r.update(kw)
    return r


def _t(key, **kw):
    return key


def test_rows_format():
    s = {"rows": [_row("A", level=2.5, role="consumer", K=1.234, impact=0.5,
                       negative_share=0.4),
                  _row("B", level=None, role="unplaced", negative_share=None)]}
    a, b = v.food_web_rows(s, _t)
    assert a["level"] == "2.50" and a["k"] == "1.23" and a["neg"] == "40%"
    assert a["element"] == "A · Lab" and a["role"] == "food_web.role_consumer"
    assert b["level"] == "—" and b["role"] == "food_web.role_unplaced"
    assert b["neg"] == "—"


def test_highlight_ties_and_all_zero():
    s = {"rows": [_row("A", K=2.0), _row("B", K=2.0), _row("C", K=1.0, impact=3.0)]}
    hot = {r["id"]: r["hot"] for r in v.food_web_rows(s, _t)}
    assert hot == {"A": True, "B": True, "C": True}
    assert not any(r["hot"] for r in v.food_web_rows({"rows": [_row("A")]}, _t))


def test_top_flags_split_k_and_impact():
    s = {"rows": [_row("A", K=2.0), _row("B", K=1.0, impact=3.0), _row("C")]}
    rows = {r["id"]: (r["top_k"], r["top_impact"]) for r in v.food_web_rows(s, _t)}
    assert rows == {"A": (True, False), "B": (False, True), "C": (False, False)}


def test_csv_round_trip_crlf_and_formula_guard():
    s = {"rows": [_row("A", label="=SUM(1)", level=None, role="unplaced",
                       K=1.23456789),
                  _row("B", level=2.0, role="consumer")]}
    text = v.food_web_csv(s)
    assert "\r\n" in text and "\n" not in text.replace("\r\n", "")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert rows[0] == ["id", "label", "trophic_level", "role", "K", "K_bu",
                       "K_td", "K_dir", "K_indir", "TI3", "impact",
                       "negative_share"]
    assert rows[1][1] != "=SUM(1)" and rows[1][1].endswith("=SUM(1)")
    assert rows[1][2] == "" and rows[1][3] == "unplaced"
    assert rows[1][4] == "1.23456789"
    assert rows[2][2] == "2.0"


def test_chart_points_spread_within_band():
    s = {"rows": [_row("A", level=1.0), _row("B", level=1.0),
                  _row("C", level=2.0), _row("D", level=None, role="unplaced")]}
    pts = v.chart_points(s)
    assert set(pts) == {"A", "B", "C"}
    assert pts["A"][0] < pts["B"][0] and pts["A"][1] == 1.0
    assert pts["C"] == (0.5, 2.0)
