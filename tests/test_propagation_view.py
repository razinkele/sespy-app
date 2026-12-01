import csv
import io

from sespy_app.modules import _propagation_view as pv


def t(key, **kw):
    return key + ("|" + ",".join(f"{k}={v}" for k, v in sorted(kw.items())) if kw else "")


def _row(i, label=None, **over):
    r = {"id": i, "label": label or i, "reach_probability": 0.5,
         "first_arrival_min": 1, "first_arrival_q50": 2.0,
         "positive_mass": 1.5, "negative_mass": 0.25,
         "signed_mass_mean": 0.123456, "positive_share": 0.75,
         "negative_share": 0.25, "net_sign": "+"}
    r.update(over)
    return r


def _result(rows, **over):
    r = {"rows": rows, "source": "D001", "n_steps": 8, "n_tokens": 10000,
         "decay": 0.8, "stop_prob": 0.15, "transition": "weighted", "seed": 7,
         "n_default_strength": 0,
         "mass": {"decayed": 0.404, "stopped": 0.25, "absorbed": 0.1,
                  "in_transit": 0.246}}
    r.update(over)
    return r


def _sens(rows, **over):
    s = {"rows": rows, "n_runs": 20, "base": "walk", "flip_mode": "x",
         "draw_strength": False, "seed": 3, "n_tokens": 1000,
         "n_default_confidence": 0}
    s.update(over)
    return s


def _srow(i, holds=0.9, net_sign="+"):
    return {"id": i, "net_sign": net_sign, "reached_share": 0.8,
            "sign_holds_share": holds,
            "reach_q05": 0.1, "reach_q50": 0.2, "reach_q95": 0.3,
            "signed_mass_q05": -1.0, "signed_mass_q50": 0.0,
            "signed_mass_q95": 1.0}


def test_presets_match_spec():
    assert pv.PRESETS == {
        "interactive": {"n_tokens": 1000, "n_steps": 8, "decay": 0.8,
                        "stop_prob": 0.15, "transition": "weighted"},
        "report": {"n_tokens": 10000, "n_steps": 8, "decay": 0.8,
                   "stop_prob": 0.15, "transition": "weighted"},
        "equal": {"n_tokens": 1000, "n_steps": 8, "decay": 1.0,
                  "stop_prob": 0.0, "transition": "equal"},
    }
    assert pv.UNCERTAINTY_MAX_TOKENS == 1000


def test_rows_format_and_order():
    rows = pv.propagation_rows(_result([_row("A", "Alpha"), _row("B")]), t)
    assert [r["id"] for r in rows] == ["A", "B"]
    a = rows[0]
    assert a["element"] == "A · Alpha"
    assert rows[1]["element"] == "B · B"
    assert a["reach"] == "0.50"
    assert a["pos"] == "75%" and a["neg"] == "25%"
    assert a["net"] == "+0.123"
    assert a["sign"] == "+"


def test_rows_render_none_shares_as_dash():
    r = _row("A", positive_share=None, negative_share=None, net_sign="0",
             first_arrival_q50=None, signed_mass_mean=0.0)
    out = pv.propagation_rows(_result([r]), t)[0]
    assert out["pos"] == "—" and out["neg"] == "—"
    assert out["first"] == "—"
    assert "nan" not in " ".join(map(str, out.values())).lower()


def test_join_marks_rows_missing_from_uncertainty():
    res = _result([_row("A"), _row("B")])
    j = pv.join_uncertainty(res, _sens([_srow("B")]), t)
    assert j["A"] == ("propagation.rarely", "propagation.rarely")
    assert j["B"] == ("80%", "90%")
    assert list(j) == ["A", "B"]


def test_join_balanced_shows_balanced_text():
    j = pv.join_uncertainty(_result([_row("A")]), _sens([_srow("A", None)]), t)
    assert j["A"] == ("80%", "propagation.balanced")


def test_join_sign_mismatch_shows_plain_dash():
    # Report preset: the 1,000-token run ruled "~", the 10,000-token table "+".
    res = _result([_row("A", net_sign="+"), _row("B", net_sign="-")])
    sens = _sens([_srow("A", None, "~"), _srow("B", 0.7, "+")])
    j = pv.join_uncertainty(res, sens, t)
    assert j["A"] == ("80%", "—")
    assert j["B"] == ("80%", "—")


def test_join_sign_agreement_keeps_share():
    res = _result([_row("A", net_sign="-")])
    j = pv.join_uncertainty(res, _sens([_srow("A", 0.65, "-")]), t)
    assert j["A"] == ("80%", "65%")


def test_join_balanced_both_tilde_stays_balanced():
    res = _result([_row("A", net_sign="~")])
    j = pv.join_uncertainty(res, _sens([_srow("A", None, "~")]), t)
    assert j["A"] == ("80%", "propagation.balanced")


def test_summary_lines_conditional_default_strength():
    lines = pv.summary_lines(_result([]), t)
    assert lines == ["propagation.mass_line|absorbed=10,decayed=40,moving=25,n=8,stopped=25"]
    lines = pv.summary_lines(_result([], n_default_strength=3), t)
    assert lines[1] == "propagation.default_strength|k=3"


def test_uncertainty_lines_tokens_note_only_when_fewer():
    s = _sens([], n_default_confidence=2)
    assert pv.uncertainty_lines(s, 1000, t) == [
        "propagation.unc_caption|n=20,seed=3",
        "propagation.unc_default_conf|k=2"]
    lines = pv.uncertainty_lines(s, 10000, t)
    assert lines[-1] == "propagation.unc_tokens|n=1000"
    assert len(pv.uncertainty_lines(_sens([]), 1000, t)) == 1


def test_element_text_is_id_dot_label():
    assert pv.element_text({"id": "A", "label": "Alpha"}) == "A · Alpha"
    # two elements may share a label: the id tells them apart
    a = pv.element_text({"id": "A", "label": "Same"})
    b = pv.element_text({"id": "B", "label": "Same"})
    assert a != b


def _parse(text):
    return list(csv.reader(io.StringIO(text, newline="")))


def test_csv_round_trips_embedded_line_breaks():
    res = _result([_row("A", "North\rBay"), _row("B", "Two\nlines"),
                   _row("C", "=SUM(A1)\rx")])
    text = pv.propagation_csv(res, None)
    rows = _parse(text)
    hi = next(i for i, r in enumerate(rows) if r[0] == "id")
    body = rows[hi + 1:]
    assert [r[1] for r in body] == ["North\rBay", "Two\nlines", "'=SUM(A1)\rx"]
    # the writer quotes a field holding a bare CR, and ends records with CRLF
    assert '"North\rBay"' in text
    assert text.endswith("\r\n")


def test_csv_header_and_values_match_rows():
    res = _result([_row("A"), _row("B", positive_share=None)])
    rows = _parse(pv.propagation_csv(res, None))
    assert rows[0] == ["# source", "D001"]
    assert ["# n_tokens", "10000"] in rows
    assert ["# transition", "weighted"] in rows
    hi = next(i for i, r in enumerate(rows) if r[0] == "id")
    assert rows[hi] == ["id", "label", "reach_probability",
                        "first_arrival_min", "first_arrival_q50",
                        "positive_mass", "negative_mass", "signed_mass_mean",
                        "positive_share", "negative_share", "net_sign"]
    body = rows[hi + 1:]
    assert [r[0] for r in body] == [r["id"] for r in pv.propagation_rows(res, t)]
    assert body[0][7] == "0.123456"
    assert body[1][8] == ""


def test_csv_with_sensitivity_columns():
    res = _result([_row("A"), _row("B")])
    rows = _parse(pv.propagation_csv(res, _sens([_srow("B")])))
    assert ["# n_tokens", "10000"] in rows
    assert ["# uncertainty_n_tokens", "1000"] in rows
    assert ["# uncertainty_seed", "3"] in rows
    assert ["# n_runs", "20"] in rows
    hi = next(i for i, r in enumerate(rows) if r[0] == "id")
    assert rows[hi][-9:] == ["reached_share", "sign_holds_share", "reach_q05",
                             "reach_q50", "reach_q95", "signed_mass_q05",
                             "signed_mass_q50", "signed_mass_q95",
                             "uncertainty_net_sign"]
    a, b = rows[hi + 1], rows[hi + 2]
    assert a[-9:] == [""] * 9
    assert b[-9] == "0.8"
    assert b[-1] == "+"


def test_csv_neutralises_formula_labels():
    res = _result([_row("+X", "=SUM(A1)")], source="-S1")
    rows = _parse(pv.propagation_csv(res, None))
    assert rows[0] == ["# source", "'-S1"]
    hi = next(i for i, r in enumerate(rows) if r[0] == "id")
    assert rows[hi + 1][0] == "'+X"
    assert rows[hi + 1][1] == "'=SUM(A1)"
