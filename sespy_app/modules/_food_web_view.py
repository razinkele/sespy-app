"""Presentation helpers for the Food Web "Results" block.

Pure functions over `sespy.food_web.food_web_summary` (sespy >= 1.22.0), so
they can be unit-tested without Shiny sessions. The translator `t` is passed
in (key, **placeholders -> text).
"""

from __future__ import annotations

import csv
import io

from sespy_app.modules._paths_view import _csv_safe

_DASH = "—"

CSV_COLUMNS = (
    "id", "label", "trophic_level", "role", "K", "K_bu", "K_td", "K_dir",
    "K_indir", "TI3", "impact", "negative_share",
)


def _top_ids(rows: list[dict], key: str) -> set[str]:
    """Ids holding the maximum of `key`; ties all count, all-zero counts none."""
    best = max((r[key] for r in rows), default=0)
    return {r["id"] for r in rows if r[key] == best} if best > 0 else set()


def top_k_ids(summary: dict) -> set[str]:
    return _top_ids(summary.get("rows", []), "K")


def top_impact_ids(summary: dict) -> set[str]:
    return _top_ids(summary.get("rows", []), "impact")


def food_web_rows(summary: dict, t) -> list[dict]:
    """One display dict per member, in the summary's order."""
    rows = summary.get("rows", [])
    top_k, top_i = top_k_ids(summary), top_impact_ids(summary)
    out = []
    for r in rows:
        level = r["trophic_level"]
        neg = r.get("negative_share")
        out.append({
            "id": r["id"],
            "element": f"{r['id']} · {r['label']}",
            "level": _DASH if level is None else f"{level:.2f}",
            "role": t(f"food_web.role_{r['role']}"),
            "k": f"{r['K']:.2f}",
            "k_bu": f"{r['K_bu']:.2f}",
            "k_td": f"{r['K_td']:.2f}",
            "ti": f"{r['TI3']:.2f}",
            "impact": f"{r['impact']:.2f}",
            "neg": _DASH if neg is None else f"{neg:.0%}",
            "hot": r["id"] in top_k or r["id"] in top_i,
            "top_k": r["id"] in top_k,
            "top_impact": r["id"] in top_i,
        })
    return out


def food_web_csv(summary: dict) -> str:
    """Machine-readable export: English header, raw (unrounded) values."""
    buf = io.StringIO()
    # RFC 4180 CRLF, as the propagation export.
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for r in summary.get("rows", []):
        row = [_csv_safe(r["id"]), _csv_safe(r["label"])]
        for c in CSV_COLUMNS[2:]:
            v = r.get(c)
            row.append("" if v is None else v)
        w.writerow(row)
    return buf.getvalue()


def chart_points(summary: dict) -> dict[str, tuple[float, float]]:
    """id -> (x, y) for placed members: y is the trophic level, x spreads the
    members of one rounded level band evenly (model order)."""
    bands: dict[float, list[str]] = {}
    level = {}
    for r in summary.get("rows", []):
        if r["trophic_level"] is not None:
            level[r["id"]] = r["trophic_level"]
            bands.setdefault(round(r["trophic_level"], 1), []).append(r["id"])
    pts: dict[str, tuple[float, float]] = {}
    for ids in bands.values():
        n = len(ids)
        for i, mid in enumerate(ids):
            pts[mid] = ((i + 1) / (n + 1), level[mid])
    return pts
