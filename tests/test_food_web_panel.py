"""Food Web panel, Members part (sespy >= 1.22.0)."""
from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from _paths import TRANSLATIONS
from sespy import data_structure, i18n
from sespy import food_web as fw
from shiny import reactive
from shiny.testserver import test_server

from sespy_app import i18n as app_i18n
from sespy_app.event_bus import create_event_bus
from sespy_app.modules import analysis_food_web as mod

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "food_web_demo.json"
NO_MPF = "This model has no Marine Processes & Functioning elements."  # food_web.no_mpf


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", app_i18n.Translator(
        translations=i18n.load_translations(TRANSLATIONS)))


class Harness:
    def __init__(self, isa=None):
        self.isa = isa
        self.project = None
        self.bus = None

    def server(self, input, output, session):
        isa = self.isa or data_structure.load_sample(FIXTURE)
        self.project = reactive.value(data_structure.Project.from_isa(isa))
        self.bus = create_event_bus()
        mod.analysis_food_web_server(
            "food_web", project_data=self.project, event_bus=self.bus)


def _html(scope, name) -> str:
    v = scope.get_output(name)
    if v.status != "ok":
        return f"<{v.status}: {v.error}>"
    return "" if v.value is None else v.value["html"]


def _flagged(h) -> list[str]:
    with reactive.isolate():
        return fw.members(h.project.get().isa_data)


def _changes(h) -> int:
    with reactive.isolate():
        return h.bus.isa_change.get()


def _no_mpf_isa():
    isa = data_structure.load_sample(FIXTURE)
    return data_structure.IsaData(
        elements=[e for e in isa.elements if e.type != fw.MPF], connections=[])


def test_members_lists_only_mpf():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        html = _html(scope, "fw_members_ui")
        for text in ("P · Phytoplankton", "Z · Zooplankton",
                     "F · Herring", "S · Seal"):
            assert text in html
        assert "Nutrient loading" not in html and "Fishing" not in html


def test_ticking_sets_flag_and_emits_change():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        before = _changes(h)
        scope.set_inputs(fw_members=[])          # seed (first value is ignored)
        ts.flush()
        scope.set_inputs(fw_members=["P", "Z"])
        ts.flush()
        assert _flagged(h) == ["P", "Z"]
        assert _changes(h) == before + 1


def test_select_all_and_clear():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(fw_members=[], fw_select_all=0, fw_clear=0)
        ts.flush()
        scope.set_inputs(fw_select_all=1)
        ts.flush()
        assert _flagged(h) == ["P", "Z", "F", "S"]
        scope.set_inputs(fw_clear=1)
        ts.flush()
        assert _flagged(h) == []


def test_no_mpf_message():
    h = Harness(_no_mpf_isa())
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert NO_MPF.replace("&", "&amp;") in _html(scope, "fw_members_ui")


def test_rerender_does_not_emit_again():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(fw_members=[])
        ts.flush()
        scope.set_inputs(fw_members=["P", "Z"])
        ts.flush()
        n = _changes(h)
        _html(scope, "fw_members_ui")            # re-render with the same value
        scope.set_inputs(fw_members=["P", "Z"])  # the group writes the same value back
        ts.flush()
        assert _changes(h) == n
        assert _flagged(h) == ["P", "Z"]


def test_edit_keeps_other_fields_and_connections():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        with reactive.isolate():
            before = h.project.get().isa_data
        scope.set_inputs(fw_members=[])
        ts.flush()
        scope.set_inputs(fw_members=["F"])
        ts.flush()
        with reactive.isolate():
            after = h.project.get().isa_data
        assert after.connections == before.connections
        assert [dataclasses.replace(e, food_web=False) for e in after.elements] \
            == before.elements
