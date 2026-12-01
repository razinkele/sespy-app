"""Presentation helpers for the Intervention "Signed propagation" block.

Pure functions over `sespy.dynamics.signed_propagation` and
`propagation_sensitivity` results (sespy >= 1.21.0), so they can be
unit-tested without Shiny sessions or the pyvis fork. The translator `t`
is passed in (key, **placeholders -> text).
"""

from __future__ import annotations

import csv
import io

from sespy_app.modules._paths_view import _csv_safe

PRESETS: dict[str, dict] = {
    "interactive": {"n_tokens": 1000, "n_steps": 8, "decay": 0.8,
                    "stop_prob": 0.15, "transition": "weighted"},
    "report": {"n_tokens": 10000, "n_steps": 8, "decay": 0.8,
               "stop_prob": 0.15, "transition": "weighted"},
    "equal": {"n_tokens": 1000, "n_steps": 8, "decay": 1.0,
              "stop_prob": 0.0, "transition": "equal"},
}

UNCERTAINTY_MAX_TOKENS = 1000

_DASH = "—"

_WALK_COLUMNS = (
    "id", "label", "reach_probability", "first_arrival_min",
    "first_arrival_q50", "positive_mass", "negative_mass",
    "signed_mass_mean", "positive_share", "negative_share", "net_sign",
)
_SENS_COLUMNS = (
    "reached_share", "sign_holds_share", "reach_q05", "reach_q50",
    "reach_q95", "signed_mass_q05", "signed_mass_q50", "signed_mass_q95",
    "uncertainty_net_sign",
)


def _share(x) -> str:
    return _DASH if x is None else f"{x:.0%}"


def element_text(row: dict) -> str:
    """`id · label`, the panel's convention for naming an element: two
    elements may share a label, so the id tells them apart."""
    return f"{row['id']} · {row['label']}"


def propagation_rows(result: dict, t) -> list[dict]:
    """One display dict per result row, in the result's order."""
    out = []
    for r in result.get("rows", []):
        first = r.get("first_arrival_q50")
        net = r.get("signed_mass_mean")
        out.append({
            "id": r["id"],
            "element": element_text(r),
            "reach": f"{r['reach_probability']:.2f}",
            "first": _DASH if first is None else f"{first:g}",
            "pos": _share(r.get("positive_share")),
            "neg": _share(r.get("negative_share")),
            "net": _DASH if net is None else f"{net:+.3f}",
            "sign": r.get("net_sign"),
        })
    return out


def join_uncertainty(rows_result: dict, sens: dict, t) -> dict[str, tuple[str, str]]:
    """Element id -> (reached, holds) for every row of the walk table.
    Ids absent from the (smaller) uncertainty result read "rarely reached".
    "Sign holds" is measured against the uncertainty run's own baseline sign
    (at most 1,000 tokens); when that differs from the table's sign (possible
    under the Report preset) the share does not describe the table, so the
    cell reads a plain dash."""
    by_id = {r["id"]: r for r in sens.get("rows", [])}
    rarely = t("propagation.rarely")
    out: dict[str, tuple[str, str]] = {}
    for r in rows_result.get("rows", []):
        s = by_id.get(r["id"])
        if s is None:
            out[r["id"]] = (rarely, rarely)
            continue
        holds = s.get("sign_holds_share")
        reached = f"{s['reached_share']:.0%}"
        if s.get("net_sign") != r.get("net_sign"):
            out[r["id"]] = (reached, _DASH)
        elif holds is None:
            out[r["id"]] = (reached, t("propagation.balanced"))
        else:
            out[r["id"]] = (reached, f"{holds:.0%}")
    return out


def summary_lines(result: dict, t) -> list[str]:
    m = result["mass"]
    lines = [t("propagation.mass_line",
               decayed=round(m["decayed"] * 100),
               stopped=round(m["stopped"] * 100),
               absorbed=round(m["absorbed"] * 100),
               moving=round(m["in_transit"] * 100),
               n=result["n_steps"])]
    k = result.get("n_default_strength", 0)
    if k > 0:
        lines.append(t("propagation.default_strength", k=k))
    return lines


def uncertainty_lines(sens: dict, table_tokens: int, t) -> list[str]:
    lines = [t("propagation.unc_caption", n=sens["n_runs"], seed=sens["seed"])]
    k = sens.get("n_default_confidence", 0)
    if k > 0:
        lines.append(t("propagation.unc_default_conf", k=k))
    if sens["n_tokens"] < table_tokens:
        lines.append(t("propagation.unc_tokens", n=sens["n_tokens"]))
    return lines


def propagation_csv(result: dict, sens: dict | None) -> str:
    """Machine-readable export: English header, raw (unrounded) values,
    parameters as leading `# key,value` rows."""
    buf = io.StringIO()
    # RFC 4180 CRLF: with "\n" a bare "\r" in a field is not quoted on every
    # Python version (3.11.0), which would split a record in a spreadsheet.
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["# source", _csv_safe(result["source"])])
    for key in ("n_steps", "n_tokens", "decay", "stop_prob", "transition", "seed"):
        w.writerow([f"# {key}", result.get(key)])
    if sens is not None:
        w.writerow(["# n_runs", sens.get("n_runs")])
        w.writerow(["# base", sens.get("base")])
        w.writerow(["# flip_mode", sens.get("flip_mode")])
        w.writerow(["# draw_strength", sens.get("draw_strength")])
        w.writerow(["# uncertainty_n_tokens", sens.get("n_tokens")])
        w.writerow(["# uncertainty_seed", sens.get("seed")])
    w.writerow(_WALK_COLUMNS + (_SENS_COLUMNS if sens is not None else ()))
    by_id = {r["id"]: r for r in sens.get("rows", [])} if sens is not None else {}
    for r in result.get("rows", []):
        row = [
            _csv_safe(r["id"]) if r.get("id") is not None else "",
            _csv_safe(r["label"]) if r.get("label") is not None else "",
        ]
        row += [r.get(c) for c in _WALK_COLUMNS[2:]]
        if sens is not None:
            s = by_id.get(r["id"], {})
            # The uncertainty run's own baseline sign (its sign_holds_share
            # is measured against it, not against the table's net_sign).
            row += [s.get("net_sign" if c == "uncertainty_net_sign" else c)
                    for c in _SENS_COLUMNS]
        w.writerow(row)
    return buf.getvalue()
