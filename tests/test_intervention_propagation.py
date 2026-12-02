"""Signed propagation in the Intervention panel (sespy >= 1.21.0).

"Run propagation" runs `sespy.dynamics.signed_propagation` in an extended
task (the first call per server process pays cold numpy/scipy imports, so it
must stay off the reactive flush); "Estimate uncertainty" runs
`propagation_sensitivity` in a second one. Both use the generation-counter /
stale-run guard of the 1.2.0 path robustness check: any change to the model,
the removals, the source or the settings clears the result and its
uncertainty, and a result that such a change made stale is dropped.

Replaces tests/test_intervention_diffusion.py: the removal and source tests
(MosaicSES tester report, 23 Oct 2026) are ported to the new ids.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("pyvis.shiny")

from _paths import TRANSLATIONS  # noqa: E402
from sespy import data_structure, i18n  # noqa: E402
from sespy import dynamics as _dyn  # noqa: E402
from shiny import reactive  # noqa: E402
from shiny.testserver import test_server  # noqa: E402

from sespy_app import i18n as app_i18n  # noqa: E402
from sespy_app.event_bus import create_event_bus  # noqa: E402
from sespy_app.modules import analysis_intervention as mod  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample_ses.json"

REAL_SIGNED = _dyn.signed_propagation

HINT = "Not simulated yet"                                   # propagation.hint
NONE = "Nothing is reached from this element"                # propagation.none
CAPTION = "Structural simulation under stated assumptions"   # propagation.caption
UNC_COMPUTING = "Running 200 perturbed versions of the network"
UNC_CAPTION = "200 perturbed versions (seed 0)"
REACHED_COL = "Reached in % of variants"
HOLDS_COL = "Sign holds in %"
UNC_BTN = 'id="intervention-prop_unc_run"'
CSV_BTN = 'id="intervention-prop_csv"'

DEFAULTS = dict(prop_source="D001", prop_preset="interactive", prop_steps=8,
                prop_decay=0.8, prop_stop=0.15, prop_transition="weighted",
                prop_run=0, prop_unc_run=0)
WALK = dict(n_steps=8, decay=0.8, stop_prob=0.15, transition="weighted")


def _computing(n: int) -> str:
    return f"Simulating {n} tokens"                          # propagation.computing


@pytest.fixture(autouse=True)
def fresh_reactive_lock(monkeypatch):
    # Each test_server session runs on its own event loop, but shiny's
    # process-wide reactive lock binds to the loop of its first contended
    # acquire. A task that finishes while a flush holds the lock (the
    # no-out-links run returns at once) then fails in a later test with
    # "bound to a different event loop" and its result never arrives.
    # One app process has one loop, so this is a test-harness artefact.
    # shiny >= 1.9.0 has no such lock (asynchronous reactive execution
    # model; reactive.lock() is a no-op), so there is nothing to reset.
    from shiny.reactive import _core
    if hasattr(_core._reactive_environment, "_lock"):
        monkeypatch.setattr(_core._reactive_environment, "_lock", None)


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", app_i18n.Translator(
        translations=i18n.load_translations(TRANSLATIONS)))


class Harness:
    def __init__(self):
        self.project = None
        self.bus = None

    def server(self, input, output, session):
        self.project = reactive.value(
            data_structure.Project.from_isa(data_structure.load_sample(SAMPLE)))
        self.bus = create_event_bus()
        mod.analysis_intervention_server(
            "intervention", project_data=self.project, event_bus=self.bus)

        # A model change, emitted inside the session's reactive cycle (a bare
        # emit from the test thread is not flushed); prime with 0 first.
        @reactive.effect
        @reactive.event(input.t_isa, ignore_init=True)
        def _isa():
            if input.t_isa():
                self.bus.emit_isa_change()


def _html(scope, name) -> str:
    v = scope.get_output(name)
    if v.status != "ok":
        return f"<{v.status}: {v.error}>"
    return "" if v.value is None else v.value["html"]


def _summary(scope) -> str:
    return _html(scope, "prop_summary")


def _pump(ts, secs) -> None:
    deadline = time.monotonic() + secs
    while time.monotonic() < deadline:
        ts.flush()
        time.sleep(0.05)


def _wait_for_drop(ts, caplog, what: str, secs=30.0) -> None:
    """Flush until the observer logs that it dropped a stale `what` result:
    a positive signal that the stale completion was processed (and ignored)."""
    msg = f"dropped a stale {what} result"
    deadline = time.monotonic() + secs
    while time.monotonic() < deadline:
        ts.flush()
        if any(msg in r.getMessage() for r in caplog.records):
            return
        time.sleep(0.05)
    raise AssertionError(f"no {msg!r} log: the stale result was not dropped")


def _settle(ts, scope, done, secs=45.0) -> None:
    # Generous by default: run alone, a test pays the process's cold imports.
    deadline = time.monotonic() + secs
    while time.monotonic() < deadline:
        ts.flush()
        if done(_summary(scope)):
            return
        time.sleep(0.05)


def _has_table(html: str) -> bool:
    return "<table" in html


def _has_unc(html: str) -> bool:
    return REACHED_COL in html


def _start(ts, **over):
    # The test server has no UI defaults: every input the panel reads is set.
    # Buttons start at 0 (as in the browser); `ignore_init` skips that value.
    ts.set_inputs(t_isa=0)
    scope = ts.make_scope("intervention")
    scope.set_inputs(**{**DEFAULTS, **over})
    return scope


def _fake_sens(isa, source, **kw):
    """propagation_sensitivity stand-in: the baseline's rows with fixed shares."""
    walk = {k: kw[k] for k in ("n_steps", "n_tokens", "decay", "stop_prob", "transition")}
    base = REAL_SIGNED(isa, source, seed=kw.get("seed", 0), **walk)
    rows = [{"id": r["id"], "label": r["label"],
             "reach_probability": r["reach_probability"], "net_sign": r["net_sign"],
             "reached_share": 0.9,
             "sign_holds_share": None if r["net_sign"] == "~" else 0.8,
             "reach_q05": 0.1, "reach_q50": 0.5, "reach_q95": 0.9,
             "signed_mass_q05": -0.1, "signed_mass_q50": 0.1, "signed_mass_q95": 0.3}
            for r in base["rows"]]
    return {"rows": rows, "source": source, "n_runs": kw["n_runs"],
            "base": kw["base"], "flip_mode": "confidence", "draw_strength": False,
            "seed": kw["seed"], "n_tokens": kw["n_tokens"],
            "n_default_confidence": 0}


class _Spy:
    def __init__(self, impl, gate=None):
        self.impl, self.gate = impl, gate
        self.calls: list[tuple[str, dict]] = []
        self.isas: list[set[str]] = []
        self.returned: list[int] = []

    def __call__(self, isa, source, **kw):
        self.calls.append((source, kw))
        self.isas.append({e.id for e in isa.elements})
        if self.gate is not None:
            self.gate.wait(timeout=60)  # generous: slow CI must not release a "blocked" worker early
        try:
            return self.impl(isa, source, **kw)
        finally:
            self.returned.append(len(self.calls))


@pytest.fixture
def gated_propagation(monkeypatch):
    """signed_propagation that blocks until released, then returns the real result."""
    gate = threading.Event()
    spy = _Spy(REAL_SIGNED, gate)
    monkeypatch.setattr(mod.dyn, "signed_propagation", spy)
    monkeypatch.setattr(mod.dyn, "propagation_sensitivity", _Spy(_fake_sens))
    yield gate, spy
    gate.set()


@pytest.fixture
def gated_uncertainty(monkeypatch):
    """propagation_sensitivity (fake) that blocks until released."""
    gate = threading.Event()
    spy = _Spy(_fake_sens, gate)
    monkeypatch.setattr(mod.dyn, "propagation_sensitivity", spy)
    yield gate, spy
    gate.set()


def _spy_signed(monkeypatch) -> _Spy:
    spy = _Spy(REAL_SIGNED)
    monkeypatch.setattr(mod.dyn, "signed_propagation", spy)
    return spy


def _spy_sens(monkeypatch) -> _Spy:
    spy = _Spy(_fake_sens)
    monkeypatch.setattr(mod.dyn, "propagation_sensitivity", spy)
    return spy


def _run_to_table(ts, scope, n=1):
    scope.set_inputs(prop_run=n)
    _settle(ts, scope, _has_table)
    assert _has_table(_summary(scope)), _summary(scope)


def _unc_to_columns(ts, scope, n=1):
    scope.set_inputs(prop_unc_run=n)
    _settle(ts, scope, _has_unc)
    assert _has_unc(_summary(scope)), _summary(scope)


# ------------------------------------------------------------------ run ---

def test_run_shows_computing_then_table(gated_propagation):
    gate, spy = gated_propagation
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        assert HINT in _summary(iv), _summary(iv)
        iv.set_inputs(prop_run=1)
        # The click returns at once with the computing line; the task is
        # still blocked in signed_propagation.
        assert _computing(1000) in _summary(iv), _summary(iv)
        assert not _has_table(_summary(iv))
        gate.set()
        _settle(ts, iv, _has_table)
        html = _summary(iv)
        chart = iv.get_output("prop_chart")
    assert spy.calls == [("D001", {**WALK, "n_tokens": 1000, "seed": 0})]
    for col in ("Element", "Reach", "Median first step", "+ share",
                "Net mass", "Sign"):
        assert f"<th>{col}</th>" in html, col
    assert "A001 · Recreational boating" in html             # D001 -> A001, id · label
    assert "Of the injected influence:" in html              # propagation.mass_line
    assert CAPTION in html
    assert _computing(1000) not in html
    assert UNC_BTN in html and "Estimate uncertainty" in html
    assert CSV_BTN in html
    assert not _has_unc(html)
    assert chart.status == "ok"
    # Sign cells are coloured as the chart: + green.
    assert "#2e7d32" in html


def test_run_called_with_preset_values(monkeypatch):
    spy = _spy_signed(monkeypatch)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts, prop_preset="report")
        _run_to_table(ts, iv)
    assert spy.calls == [("D001", {**WALK, "n_tokens": 10000, "seed": 0})]


def test_run_uses_advanced_sliders(monkeypatch):
    spy = _spy_signed(monkeypatch)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(prop_decay=0.5)
        iv.set_inputs(prop_steps=12)
        _run_to_table(ts, iv)
    assert spy.calls == [("D001", {"n_steps": 12, "n_tokens": 1000, "decay": 0.5,
                                   "stop_prob": 0.15, "transition": "weighted",
                                   "seed": 0})]


def test_preset_sets_advanced_controls(monkeypatch):
    # The test server never applies ui.update_* messages back into the
    # inputs (see tests/test_isa_entry_link_rules.py), so record the calls.
    sliders: list[dict] = []
    radios: list[dict] = []
    monkeypatch.setattr(mod.ui, "update_slider",
                        lambda id, **kw: sliders.append({"id": id, **kw}))
    monkeypatch.setattr(mod.ui, "update_radio_buttons",
                        lambda id, **kw: radios.append({"id": id, **kw}))
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        sliders.clear()
        radios.clear()
        iv.set_inputs(prop_preset="equal")
    last = {c["id"]: c for c in sliders}
    assert last["prop_decay"]["value"] == 1.0
    assert last["prop_stop"]["value"] == 0.0
    assert last["prop_steps"]["value"] == 8
    assert radios and radios[-1]["id"] == "prop_transition"
    assert radios[-1]["selected"] == "equal"


def test_custom_note_only_when_sliders_differ_from_preset(monkeypatch):
    monkeypatch.setattr(mod, "_PRESET_GRACE_S", 0.0)   # no grace: test the comparison
    monkeypatch.setattr(mod.ui, "update_slider", lambda id, **kw: None)
    monkeypatch.setattr(mod.ui, "update_radio_buttons", lambda id, **kw: None)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        assert "Custom" not in _html(iv, "prop_preset_note")
        iv.set_inputs(prop_decay=0.5)
        assert "Custom" in _html(iv, "prop_preset_note")
        iv.set_inputs(prop_decay=0.8)
        assert "Custom" not in _html(iv, "prop_preset_note")
        # The sliders are not moved by the (recorded) preset update here, so
        # the interactive values read as custom under "equal" ...
        iv.set_inputs(prop_preset="equal")
        assert "Custom" in _html(iv, "prop_preset_note")
        # ... until they hold the equal preset's values.
        iv.set_inputs(prop_decay=1.0, prop_stop=0.0, prop_transition="equal")
        assert "Custom" not in _html(iv, "prop_preset_note")


def test_custom_note_waits_for_sliders_after_preset_change(monkeypatch):
    # The preset's slider updates make a browser round trip, so for a moment
    # the new preset meets the old slider values. The note must not flash
    # "Custom" then, but must appear if the sliders never follow.
    # The note reads a fake clock, so a slow machine cannot use up the grace
    # before the first check; only the re-render timer runs in real time.
    clock = [1000.0]
    monkeypatch.setattr(mod, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(mod, "_PRESET_GRACE_S", 0.3)
    monkeypatch.setattr(mod.ui, "update_slider", lambda id, **kw: None)
    monkeypatch.setattr(mod.ui, "update_radio_buttons", lambda id, **kw: None)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(prop_preset="equal")
        assert "Custom" not in _html(iv, "prop_preset_note")
        clock[0] += 5.0            # the grace has passed; the timer re-renders
        deadline = time.monotonic() + 10
        while "Custom" not in _html(iv, "prop_preset_note") and time.monotonic() < deadline:
            _pump(ts, 0.1)
        assert "Custom" in _html(iv, "prop_preset_note")


def test_input_change_while_running_drops_stale_result(gated_propagation, caplog):
    caplog.set_level(logging.DEBUG, logger=mod.__name__)
    gate, spy = gated_propagation
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(prop_run=1)
        assert _computing(1000) in _summary(iv)
        iv.set_inputs(prop_steps=5)            # invalidates the in-flight run
        assert HINT in _summary(iv), _summary(iv)
        gate.set()
        deadline = time.monotonic() + 45
        while not spy.returned and time.monotonic() < deadline:
            ts.flush()
            time.sleep(0.05)
        assert spy.returned, "the stale run never returned"
        _wait_for_drop(ts, caplog, "propagation")
        html = _summary(iv)
    assert HINT in html, html
    assert not _has_table(html)


def test_task_error_shows_alert_not_crash(monkeypatch):
    def boom(*args, **kw):
        raise RuntimeError("kaboom in the propagation run")

    monkeypatch.setattr(mod.dyn, "signed_propagation", boom)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(prop_run=1)
        _settle(ts, iv, lambda s: "alert-danger" in s)
        html = _summary(iv)
        assert ts.is_ok, ts.error
    assert "alert-danger" in html, html
    assert "The propagation run failed: kaboom in the propagation run" in html
    assert UNC_BTN not in html


# ------------------------------------------- removals and the source -------
# MosaicSES tester report, 23 Oct 2026: removing an element left the old
# diffusion chart unchanged, because it always ran on the full model.

def test_propagation_runs_without_removed_elements(gated_propagation):
    gate, spy = gated_propagation
    gate.set()
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts, ablate=["P001"])
        _run_to_table(ts, iv)
        html = _summary(iv)
    assert spy.isas and "P001" not in spy.isas[0]
    assert "Recreational boating" in html
    assert "Anchor damage" not in html


def test_removed_source_shows_none_not_stuck(gated_propagation):
    gate, spy = gated_propagation          # never released before the asserts
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(ablate=["D001"])     # the chosen source is removed
        iv.set_inputs(prop_run=1)
        _pump(ts, 0.5)
        html = _summary(iv)
    assert NONE in html, html
    assert "Simulating" not in html
    assert UNC_BTN not in html
    assert spy.calls == []


def test_source_without_out_links_shows_none_and_no_uncertainty_button():
    # D001's only out-link goes to A001; with A001 removed, D001 is still a
    # valid source but reaches nothing.
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts, ablate=["A001"])
        iv.set_inputs(prop_run=1)
        _settle(ts, iv, lambda s: NONE in s)
        html = _summary(iv)
        assert ts.is_ok, ts.error
    assert NONE in html, html
    assert UNC_BTN not in html
    assert CSV_BTN not in html
    assert not _has_table(html)


def test_changing_removal_clears_result_and_uncertainty(gated_propagation):
    gate, _ = gated_propagation
    gate.set()
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts, ablate=[])
        _run_to_table(ts, iv)
        _unc_to_columns(ts, iv)
        iv.set_inputs(ablate=["P001"])
        html = _summary(iv)
    assert HINT in html, html
    assert not _has_table(html)
    assert not _has_unc(html)
    assert UNC_BTN not in html


def test_removed_element_not_offered_as_source():
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(ablate=["A001"])
        html = _html(iv, "prop_controls")
    assert 'value="A001"' not in html and 'value="D001"' in html


# --------------------------------------------------------- uncertainty -----

def test_uncertainty_button_only_after_run(monkeypatch):
    _spy_sens(monkeypatch)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        assert UNC_BTN not in _summary(iv)
        assert CSV_BTN not in _summary(iv)
        _run_to_table(ts, iv)
        html = _summary(iv)
    assert UNC_BTN in html
    assert "Estimate uncertainty" in html


def test_uncertainty_called_with_capped_tokens(monkeypatch):
    spy = _spy_sens(monkeypatch)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts, prop_preset="report")
        _run_to_table(ts, iv)
        _unc_to_columns(ts, iv)
        html = _summary(iv)
    assert len(spy.calls) == 1
    src, kw = spy.calls[0]
    assert src == "D001"
    assert kw == {**WALK, "n_tokens": 1000, "n_runs": 200, "base": 0.5, "seed": 0}
    assert UNC_CAPTION in html
    assert "Uncertainty used 1000 tokens per version." in html   # unc_tokens
    assert HOLDS_COL in html
    assert ">90%<" in html and ">80%<" in html


def test_uncertainty_shows_computing_then_columns(gated_uncertainty):
    gate, _ = gated_uncertainty
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        _run_to_table(ts, iv)
        iv.set_inputs(prop_unc_run=1)
        mid = _summary(iv)
        gate.set()
        _settle(ts, iv, _has_unc)
        html = _summary(iv)
    assert UNC_COMPUTING in mid, mid
    assert _has_table(mid)                     # the table stays while it runs
    assert UNC_CAPTION in html
    assert UNC_COMPUTING not in html
    assert "Uncertainty used" not in html      # interactive: same token count


def test_stale_uncertainty_dropped_when_settings_change(gated_uncertainty, caplog):
    # Order matters: the old uncertainty worker stays blocked while a
    # replacement Run completes, and is released only afterwards, so its
    # result reaches `_unc_observe` when the table it was computed for is
    # already gone. Only the generation guard keeps it out of the new table.
    caplog.set_level(logging.DEBUG, logger=mod.__name__)
    gate, spy = gated_uncertainty
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        _run_to_table(ts, iv)
        iv.set_inputs(prop_unc_run=1)
        assert UNC_COMPUTING in _summary(iv)
        deadline = time.monotonic() + 30
        while not spy.calls and time.monotonic() < deadline:
            ts.flush()
            time.sleep(0.05)
        assert spy.calls, "the uncertainty worker never started"
        iv.set_inputs(prop_decay=0.5)          # settings change mid-run
        assert HINT in _summary(iv), _summary(iv)
        _run_to_table(ts, iv, n=2)             # the replacement table, worker still blocked
        before = _summary(iv)
        assert not spy.returned, "the old worker finished before the replacement"
        gate.set()                             # now the stale run finishes
        deadline = time.monotonic() + 30
        while not spy.returned and time.monotonic() < deadline:
            ts.flush()
            time.sleep(0.05)
        assert spy.returned, "the stale uncertainty run never returned"
        _wait_for_drop(ts, caplog, "uncertainty")
        final = _summary(iv)
    assert _has_table(before) and not _has_unc(before), before
    # The old shares never appear beside the new table.
    assert _has_table(final) and not _has_unc(final), final
    assert UNC_CAPTION not in final and UNC_COMPUTING not in final


def test_uncertainty_error_shows_alert_and_keeps_table(monkeypatch):
    def boom(*args, **kw):
        raise RuntimeError("kaboom in the uncertainty run")

    monkeypatch.setattr(mod.dyn, "propagation_sensitivity", boom)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        _run_to_table(ts, iv)
        iv.set_inputs(prop_unc_run=1)
        _settle(ts, iv, lambda s: "alert-danger" in s)
        html = _summary(iv)
        assert ts.is_ok, ts.error
    assert "alert-danger" in html, html
    assert "kaboom in the uncertainty run" in html
    assert _has_table(html) and not _has_unc(html)


def test_isa_change_clears_both(monkeypatch):
    _spy_sens(monkeypatch)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        _run_to_table(ts, iv)
        _unc_to_columns(ts, iv)
        ts.set_inputs(t_isa=1)
        html = _summary(iv)
    assert HINT in html, html
    assert not _has_table(html)
    assert not _has_unc(html)
    assert UNC_BTN not in html


# ------------------------------------------------- real library results ----

def test_real_uncertainty_renders_columns_and_captions():
    # No fakes: the real propagation_sensitivity result goes through the
    # panel (interactive preset, sample model) and the CSV body.
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        _run_to_table(ts, iv)
        scope_ok = ts.is_ok
        iv.set_inputs(prop_unc_run=1)
        _settle(ts, iv, lambda s: _has_unc(s) or "alert-danger" in s, secs=90.0)
        html = _summary(iv)
        assert ts.is_ok, ts.error
    assert scope_ok
    assert _has_unc(html), html
    assert HOLDS_COL in html
    assert UNC_CAPTION in html


def test_real_results_feed_the_csv():
    from sespy_app.modules._propagation_view import propagation_csv

    isa = data_structure.load_sample(SAMPLE)
    r = REAL_SIGNED(isa, "D001")
    s = _dyn.propagation_sensitivity(isa, "D001", n_runs=20)
    text = propagation_csv(r, s)
    assert "reached_share" in text and "# n_runs,20" in text
    assert len([ln for ln in text.splitlines() if not ln.startswith("#")]) == 1 + len(r["rows"])


def test_zero_decay_renders_dashes_and_grey_chart():
    # decay=0: every share is None (Review Focus 1): "—", never NaN or a crash.
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(prop_decay=0.0)
        _run_to_table(ts, iv)
        html = _summary(iv)
        chart = iv.get_output("prop_chart")
        assert ts.is_ok, ts.error
    assert "—" in html and "nan" not in html.lower()
    assert chart.status == "ok"


def test_mounts_in_mosaic_form_with_no_inputs():
    # As tests/test_mosaicses_contract.py mounts it (empty project, the
    # translator keyword), with no inputs set: every propagation output renders.
    from sespy.data_structure import IsaData, Project, ProjectMetadata

    def server(input, output, session):
        mod.analysis_intervention_server(
            "intervention",
            project_data=reactive.value(Project(ProjectMetadata(name="m"), IsaData())),
            event_bus=create_event_bus(), translator=app_i18n.Translator(
                translations=i18n.load_translations(TRANSLATIONS)))

    with test_server(server, timeout_secs=90) as ts:
        iv = ts.make_scope("intervention")
        # The first flush can return before every output has rendered (the
        # old module behaves the same); pump until it settles.
        _pump(ts, 3.0)
        for out_id in ("prop_summary", "prop_controls", "prop_chart",
                       "prop_preset_note", "prop_csv", "bbn_summary"):
            out = iv.get_output(out_id)
            assert out.status == "ok", (out_id, out.status, out.error)


def test_setting_and_run_in_one_flush_still_runs(monkeypatch):
    # A debounced slider value and the Run click can land in one flush; the
    # invalidation (higher priority) must run first so it cannot clear the run.
    spy = _spy_signed(monkeypatch)
    with test_server(Harness().server, timeout_secs=90) as ts:
        iv = _start(ts)
        iv.set_inputs(prop_steps=5, prop_run=1)
        _settle(ts, iv, _has_table)
        html = _summary(iv)
    assert _has_table(html), html
    assert spy.calls == [("D001", {**WALK, "n_steps": 5, "n_tokens": 1000, "seed": 0})]
