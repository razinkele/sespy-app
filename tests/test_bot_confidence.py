"""Behaviour Over Time: the ISA-derived series survives any stored confidence."""
from __future__ import annotations

import pytest
from _paths import TRANSLATIONS
from sespy import i18n
from sespy.data_structure import Element, IsaData, Project, ProjectMetadata
from shiny import reactive
from shiny.testserver import test_server

from sespy_app import i18n as app_i18n
from sespy_app.event_bus import create_event_bus
from sespy_app.modules import analysis_bot as mod


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", app_i18n.Translator(
        translations=i18n.load_translations(TRANSLATIONS)))


@pytest.mark.parametrize("stored, scale", [
    (5, 0.15), (3, 0.45), (1, 0.75), ("4", 0.30),
    (None, 0.45), ("high", 0.45), (float("inf"), 0.45), (float("nan"), 0.45),
    (9, 0.15), (0, 0.75),
])
def test_noise_scale(stored, scale):
    assert mod._noise_scale(stored) == pytest.approx(scale)


@pytest.mark.parametrize("stored", ["high", float("inf"), 9])
def test_isa_series_is_drawn_for_an_unreadable_confidence(stored):
    project = Project(ProjectMetadata(name="B"), IsaData(
        elements=[Element(id="D1", label="Demand", type="Drivers", confidence=stored)]))

    def server(input, output, session):
        mod.analysis_bot_server("bot", project_data=reactive.value(project),
                                event_bus=create_event_bus())

    with test_server(server, timeout_secs=60) as ts:
        scope = ts.make_scope("bot")
        scope.set_inputs(element="D1", data_source="manual", year_range=(1950, 1960),
                         show_trend=False, show_ma=False)
        scope.set_inputs(data_source="isa")
        assert scope.get_output("bot_table").status == "ok"
        assert "1955" in str(scope.get_output("bot_table").value)
