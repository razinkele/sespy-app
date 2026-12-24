"""#41 A2 -- Standard Entry: the user chooses the sign before Add.

test_server does not feed update_* back into inputs: the reset test records
the call, and test_data_entry_e2e.py proves it in a browser.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import shiny
from _paths import TRANSLATIONS
from sespy import i18n
from sespy.data_structure import Project
from shiny import reactive
from shiny.testserver import test_server

from sespy_app.event_bus import create_event_bus
from sespy_app.i18n import Translator, load_translations
from sespy_app.modules import isa_data_entry
from sespy_app.modules.isa_data_entry import isa_data_entry_server, isa_data_entry_ui

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("isa.connection_needs_ends", "isa.connection_self_loop",
        "isa.connection_exists", "polarity.add_needs_sign")


def _marked() -> Translator:
    """Real translations with these four keys marked in Lithuanian: they carry
    the English text in every language today, so a hard-coded English string
    would otherwise pass."""
    tr = copy.deepcopy(load_translations(TRANSLATIONS))
    for key in KEYS:
        tr[key]["lt"] = f"LT:{key}"
    return Translator(translations=tr, _lang="lt")


@pytest.fixture
def entry(monkeypatch):
    tr = _marked()
    monkeypatch.setattr(i18n, "_default_translator", tr)
    toasts: list[str] = []
    resets: list[str] = []
    selects: list[tuple] = []
    monkeypatch.setattr(shiny.ui, "notification_show", lambda msg, **kw: toasts.append(str(msg)))
    monkeypatch.setattr(isa_data_entry, "reset_sign", lambda session, id: resets.append(id),
                        raising=False)
    monkeypatch.setattr(shiny.ui, "update_select", lambda *a, **kw: selects.append((a, kw)))
    monkeypatch.setattr(shiny.ui, "update_radio_buttons", lambda *a, **kw: selects.append((a, kw)))
    raw = json.loads((ROOT / "data" / "sample_ses.json").read_text(encoding="utf-8"))
    holder: list[reactive.Value[Project]] = []

    def server(input, output, session):
        pd = reactive.value(Project.from_dict(raw))
        holder.append(pd)
        isa_data_entry_server("entry", project_data=pd, event_bus=create_event_bus(),
                              translator=tr)

    def connections():
        with reactive.isolate():
            return holder[0].get().isa_data.connections

    with test_server(server) as ts:
        scope = ts.make_scope("entry")
        # Every input set explicitly: an unset one would silently stop the
        # effect, and a refusal test would pass for the wrong reason.
        scope.set_inputs(new_source="", new_target="", new_polarity="",
                         new_delay="immediate", add_connection=0)
        yield scope, toasts, resets, selects, connections


def test_ui_starts_without_a_sign(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", _marked())
    html = str(isa_data_entry_ui("entry"))
    picker = html[html.index('id="entry-new_polarity"'):]
    picker = picker[:picker.index("</select>")]
    assert '<option value="" selected' in picker
    assert picker.count(" selected") == 1


@pytest.mark.parametrize("unset", ["", "?"])
def test_add_refused_without_sign(entry, unset):
    scope, toasts, resets, _, connections = entry
    scope.set_inputs(new_source="D001", new_target="GB01", new_polarity=unset)
    scope.set_inputs(add_connection=1)
    assert toasts == ["LT:polarity.add_needs_sign"]
    assert len(connections()) == 20 and resets == []


@pytest.mark.parametrize("sign", ["+", "-"])
def test_picker_resets_after_add(entry, sign):
    scope, toasts, resets, _, connections = entry
    scope.set_inputs(new_source="D001", new_target="GB01", new_polarity=sign)
    scope.set_inputs(add_connection=1)
    added = connections()[-1]
    assert (added.source, added.target, added.polarity) == ("D001", "GB01", sign)
    assert len(connections()) == 21 and toasts == []
    assert resets == ["new_polarity"]


def test_endpoint_change_does_not_seed_sign(entry):
    scope, _, resets, selects, _ = entry
    scope.set_inputs(new_source="P001", new_target="MPF2")   # was pre-filled "-"
    scope.set_inputs(new_source="R001")                      # was pre-filled "+"
    assert selects == [] and resets == []


@pytest.mark.parametrize("source, target, key", [
    ("", "D001", "isa.connection_needs_ends"),
    ("D001", "D001", "isa.connection_self_loop"),
    ("P001", "MPF1", "isa.connection_exists"),
    ("D001", "GB01", "polarity.add_needs_sign"),
])
def test_notifications_are_translated(entry, source, target, key):
    scope, toasts, _, _, connections = entry
    scope.set_inputs(new_source=source, new_target=target)
    scope.set_inputs(add_connection=1)
    assert toasts == [f"LT:{key}"]
    assert len(connections()) == 20
