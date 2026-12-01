"""Timing guard for signed propagation (spec P9) on the largest bundled model.

Reference graph: `data/qsem-model-2026-01-12 (3).qsem` (121 elements, 386
links), loaded with `qsem_to_isa` as the import panel does. The source is the
element with the most out-links (ties: first in element order), which is N080
with 25.

The spec budgets are 2 s (defaults), 30 s (Report preset, 10,000 tokens) and
30 s (uncertainty, defaults). This test allows 1.5x for slow machines; the
manual check on laguna (release) holds the real budgets. Marked slow: run with
`-m slow -s` to see the timings.
"""
import json
import time
from collections import Counter
from pathlib import Path

import pytest

from sespy import dynamics as dyn
from sespy.data_structure import IsaData
from sespy.qsem_import import qsem_to_isa

pytestmark = pytest.mark.slow

QSEM = Path(__file__).resolve().parent.parent / "data" / "qsem-model-2026-01-12 (3).qsem"
MARGIN = 1.5
BUDGET_DEFAULT = 2.0 * MARGIN
BUDGET_REPORT = 30.0 * MARGIN
BUDGET_UNCERTAINTY = 30.0 * MARGIN


@pytest.fixture(scope="module")
def isa() -> IsaData:
    data = json.loads(QSEM.read_text(encoding="utf-8"))
    elements, connections = qsem_to_isa(data)
    return IsaData(elements=elements, connections=connections)


def _source(isa: IsaData) -> str:
    # Distinct targets per source: parallel links deduplicate in the walk.
    out = Counter(src for src, _ in {(c.source, c.target) for c in isa.connections})
    best = max(out.values())
    return next(el.id for el in isa.elements if out.get(el.id, 0) == best)


def _timed(fn, *args, **kwargs) -> tuple[float, dict]:
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    return time.perf_counter() - t0, result


def test_propagation_timings(isa):
    assert (len(isa.elements), len(isa.connections)) == (121, 386)
    source = _source(isa)
    assert source == "N080"

    # Warm-up: the first call imports scipy.stats lazily; keep that out of
    # the timings.
    from scipy import stats  # noqa: F401
    dyn.signed_propagation(isa, source, n_tokens=20, n_steps=2)

    t_default, r_default = _timed(dyn.signed_propagation, isa, source)
    t_report, r_report = _timed(dyn.signed_propagation, isa, source, n_tokens=10000)
    t_unc, r_unc = _timed(dyn.propagation_sensitivity, isa, source)

    print(f"\nTimings (DELL): default {t_default:.3f} s, report {t_report:.3f} s, "
          f"uncertainty {t_unc:.3f} s")

    # The runs did real work, so the timings measure something.
    assert r_default["rows"] and r_report["rows"] and r_unc["rows"]
    assert r_report["n_tokens"] == 10000 and r_unc["n_runs"] == 200

    assert t_default < BUDGET_DEFAULT, f"defaults took {t_default:.2f} s"
    assert t_report < BUDGET_REPORT, f"report preset took {t_report:.2f} s"
    assert t_unc < BUDGET_UNCERTAINTY, f"uncertainty took {t_unc:.2f} s"
