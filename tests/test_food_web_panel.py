"""Food Web panel, Members part (sespy >= 1.22.0)."""
from __future__ import annotations

import dataclasses
import re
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
        self.pending = None
        self.edits = 0

    def server(self, input, output, session):
        isa = self.isa or data_structure.load_sample(FIXTURE)
        self.project = reactive.value(data_structure.Project.from_isa(isa))
        self.bus = create_event_bus()
        mod.analysis_food_web_server(
            "food_web", project_data=self.project, event_bus=self.bus)

        @reactive.effect
        @reactive.event(input.outside_edit)
        def _apply_outside_edit():
            project, emit = self.pending
            self.project.set(project)
            if emit:
                self.bus.emit_isa_change()

    def outside_edit(self, ts, project, *, emit=True):
        """Replace the project as another panel would (Edit Data, a load).

        The set runs inside the session's event loop: setting a reactive
        value from test code, outside the loop, fails on Python 3.14
        ("no current event loop"), since invalidating an output reports
        busy through `asyncio.get_event_loop()`.
        """
        self.pending = (project, emit)
        self.edits += 1
        ts.set_inputs(outside_edit=self.edits)


def _html(scope, name) -> str:
    # An empty `set_inputs` waits for a reactive flush, so a session start
    # whose outputs are still rendering settles before the read.
    scope.set_inputs()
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
        scope.set_inputs(fw_members=[], fw_select_all=0)
        ts.flush()
        scope.set_inputs(fw_select_all=1)
        ts.flush()
        n = _changes(h)
        assert _flagged(h) == ["P", "Z", "F", "S"]
        scope.set_inputs(fw_select_all=2)        # second press: nothing differs
        ts.flush()
        assert _changes(h) == n
        scope.set_inputs(fw_members=["P", "Z", "F", "S"])  # group writes same value back
        ts.flush()
        assert _changes(h) == n
        assert _flagged(h) == ["P", "Z", "F", "S"]


class _Spy:
    """Counts Members renders and records `update_checkbox_group` calls."""

    def __init__(self, monkeypatch):
        self.renders = 0
        self.updates: list[list[str]] = []
        real = mod.ui.input_checkbox_group

        def render(*a, **k):
            self.renders += 1
            return real(*a, **k)

        monkeypatch.setattr(mod.ui, "input_checkbox_group", render)
        monkeypatch.setattr(mod.ui, "update_checkbox_group",
                            lambda id, **k: self.updates.append(list(k["selected"])))


def test_own_ticks_do_not_rerender_group(monkeypatch):
    spy = _Spy(monkeypatch)
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        _html(scope, "fw_members_ui")
        n = spy.renders
        scope.set_inputs(fw_members=[])
        ts.flush()
        scope.set_inputs(fw_members=["P"])
        ts.flush()
        scope.set_inputs(fw_members=["P", "Z"])
        ts.flush()
        assert _flagged(h) == ["P", "Z"]
        assert spy.renders == n and spy.updates == []


def test_programmatic_changes_update_group_in_place(monkeypatch):
    spy = _Spy(monkeypatch)
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        _html(scope, "fw_members_ui")
        n = spy.renders
        scope.set_inputs(fw_members=[], fw_select_all=0, fw_clear=0)
        ts.flush()
        scope.set_inputs(fw_select_all=1)
        ts.flush()
        assert spy.updates == [["P", "Z", "F", "S"]]
        scope.set_inputs(fw_members=["P", "Z", "F", "S"])   # the group echoes
        ts.flush()
        assert spy.updates == [["P", "Z", "F", "S"]]
        scope.set_inputs(fw_clear=1)
        ts.flush()
        assert spy.updates[-1] == []
        assert spy.renders == n


def test_group_rerenders_when_mpf_list_changes(monkeypatch):
    spy = _Spy(monkeypatch)
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        _html(scope, "fw_members_ui")
        n = spy.renders
        with reactive.isolate():
            cur = h.project.get()
        isa = cur.isa_data
        h.outside_edit(ts, cur.replace(isa_data=data_structure.IsaData(
            elements=[dataclasses.replace(e, label="Grey seal")
                      if e.id == "S" else e for e in isa.elements],
            connections=isa.connections)))
        assert "S · Grey seal" in _html(scope, "fw_members_ui")
        assert spy.renders == n + 1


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


# ---- Feeding links and suggestions (A2) -------------------------------------

# `fw_feed_set` / `fw_accept` are JS-only event inputs and are NOT seeded: the
# first event of a session must apply (it used to be swallowed by ignore_init).
SEED = dict(fw_members=[], fw_select_all=0, fw_accept_all=0,
            fw_accept_all_confirm=0)


def _members_isa(ids):
    isa = data_structure.load_sample(FIXTURE)
    return data_structure.IsaData(
        elements=[dataclasses.replace(e, food_web=e.id in ids)
                  for e in isa.elements],
        connections=isa.connections)


def _feeding(h) -> dict[str, str]:
    with reactive.isolate():
        return {f"{c.source}|{c.target}|{c.polarity}": c.feeding
                for c in h.project.get().isa_data.connections if c.feeding}


def test_link_rows_only_between_members():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        html = _html(scope, "fw_links_ui")
        assert "P|Z|+" in html and "Z|P|-" in html
        assert "Z|F|+" not in html and "F|S|+" not in html


def test_select_sets_feeding_value():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        before = _changes(h)
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        ts.flush()
        assert _feeding(h) == {"P|Z|+": "target_eats_source"}
        assert _changes(h) == before + 1
        assert "Zooplankton eats Phytoplankton" in _html(scope, "fw_links_ui")


def test_unset_event_inputs_do_not_error():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        ts.flush()
        assert _changes(h) == 0 and _feeding(h) == {}
        assert scope.get_output("fw_links_ui").status == "ok"


def test_first_feed_set_of_session_applies():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        ts.flush()
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        ts.flush()
        assert _feeding(h) == {"P|Z|+": "target_eats_source"}
        assert _changes(h) == 1


def test_first_accept_of_session_applies():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        ts.flush()
        scope.set_inputs(fw_accept={"prey": "P", "predator": "Z"})
        ts.flush()
        assert _feeding(h) == {"P|Z|+": "target_eats_source"}
        assert _flagged(h) == ["P", "Z"]


def test_suggestions_banner_counts_pairs():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert "4 likely feeding links found" in _html(scope, "fw_suggest_ui")


def test_accept_marks_plus_link_and_adds_members():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        before = _changes(h)
        scope.set_inputs(fw_accept={"prey": "P", "predator": "Z"})
        ts.flush()
        assert _feeding(h) == {"P|Z|+": "target_eats_source"}
        assert _flagged(h) == ["P", "Z"]
        assert _changes(h) == before + 1
        html = _html(scope, "fw_suggest_ui")
        assert "Added as members: P · Phytoplankton, Z · Zooplankton" in html
        assert "3 likely feeding links found" in html


def test_accept_all_lists_members_first():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        before = _changes(h)
        scope.set_inputs(fw_accept_all=1)
        ts.flush()
        html = _html(scope, "fw_suggest_ui")
        assert ("Accepting all also adds these members: P · Phytoplankton, "
                "Z · Zooplankton, F · Herring, S · Seal") in html
        assert _feeding(h) == {} and _changes(h) == before
        scope.set_inputs(fw_accept_all_confirm=1)
        ts.flush()
        assert len(_feeding(h)) == 4
        assert _flagged(h) == ["P", "Z", "F", "S"]
        assert _changes(h) == before + 1
        assert "Added as members" in _html(scope, "fw_suggest_ui")


def test_accept_all_applies_directly_without_new_members():
    h = Harness(_members_isa({"P", "Z", "F", "S"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        scope.set_inputs(fw_accept_all=1)
        ts.flush()
        assert len(_feeding(h)) == 4
        assert "Accepting all also adds" not in _html(scope, "fw_suggest_ui")


def test_unticking_member_keeps_marks():
    h = Harness(_members_isa({"P", "Z", "F"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        ts.flush()
        scope.set_inputs(fw_members=["F"])
        ts.flush()
        assert _flagged(h) == ["F"]
        assert _feeding(h) == {"P|Z|+": "target_eats_source"}
        assert "P|Z|+" not in _html(scope, "fw_links_ui")


def test_mark_follows_link_after_edit():
    h = Harness(_members_isa({"P", "Z", "F"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        with reactive.isolate():
            cur = h.project.get()
        isa = cur.isa_data
        h.outside_edit(ts, cur.replace(isa_data=data_structure.IsaData(
            elements=isa.elements,
            connections=[c for c in isa.connections
                         if (c.source, c.target) != ("P", "Z")])), emit=False)
        scope.set_inputs(fw_feed_set={"link": "Z|F|+",
                                      "value": "source_eats_target"})
        ts.flush()
        assert _feeding(h) == {"Z|F|+": "source_eats_target"}


def test_feed_set_same_value_emits_nothing():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        scope.set_inputs(fw_feed_set={"link": "P|Z|+", "value": ""})
        ts.flush()
        assert _feeding(h) == {} and _changes(h) == 0
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        ts.flush()
        n = _changes(h)
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source",
                                      "again": 1})
        ts.flush()
        assert _changes(h) == n


def test_confirm_after_untick_applies_nothing_and_relists():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(**SEED)
        ts.flush()
        scope.set_inputs(fw_accept_all=1)
        ts.flush()
        assert "adds these members: F · Herring, S · Seal" in _html(scope, "fw_suggest_ui")
        scope.set_inputs(fw_members=["Z"])      # user unticks P while the box is up
        ts.flush()
        before = _changes(h)
        scope.set_inputs(fw_accept_all_confirm=1)
        ts.flush()
        assert _flagged(h) == ["Z"] and _feeding(h) == {}
        assert _changes(h) == before
        html = _html(scope, "fw_suggest_ui")
        assert ("adds these members: P · Phytoplankton, F · Herring, S · Seal") in html
        scope.set_inputs(fw_accept_all_confirm=2)   # confirming the fresh list applies
        ts.flush()
        assert _flagged(h) == ["P", "Z", "F", "S"] and len(_feeding(h)) == 4


# ---- results ---------------------------------------------------------------

def _marked_isa(ids=("P", "Z", "F", "S")):
    isa = _members_isa(set(ids))
    marks = {"P|Z|+": "target_eats_source", "Z|F|+": "target_eats_source",
             "P|F|+": "target_eats_source", "F|S|+": "target_eats_source"}
    return data_structure.IsaData(
        elements=isa.elements,
        connections=[dataclasses.replace(c, feeding=marks.get(
            f"{c.source}|{c.target}|{c.polarity}", c.feeding))
            for c in isa.connections])


def test_summary_empty_states():
    h = Harness(_members_isa(set()))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert "Tick at least two members" in _html(scope, "fw_summary")
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert "Mark at least one feeding link" in _html(scope, "fw_summary")


def test_summary_table_for_marked_web():
    h = Harness(_marked_isa())
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        html = _html(scope, "fw_summary")
        assert html.count("<tr") == 5          # header + 4 members
        assert "F · Herring" in html and "2.50" in html
        assert "table-warning" in html


def test_results_follow_model_change():
    h = Harness(_marked_isa())
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert "S · Seal" in _html(scope, "fw_summary")
        scope.set_inputs(**SEED, fw_clear=0)
        ts.flush()
        scope.set_inputs(fw_clear=1)
        ts.flush()
        assert "Tick at least two members" in _html(scope, "fw_summary")


def test_chart_renders():
    h = Harness(_marked_isa())
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        html = _html(scope, "fw_results_extra")
        assert "food_web-fw_chart" in html and "food_web-fw_csv" in html
        assert scope.get_output("fw_chart").status == "ok"


def test_no_chart_or_csv_in_empty_states():
    for ids in (set(), {"P", "Z"}):
        h = Harness(_members_isa(ids))
        with test_server(h.server) as ts:
            scope = ts.make_scope("food_web")
            assert _html(scope, "fw_results_extra") == ""


# ---- review fix wave: I3, M6, M8, M9 -----------------------------------------

class _SelectSpy:
    """Counts link-select renders and records `update_select` calls."""

    def __init__(self, monkeypatch):
        self.renders = 0
        self.updates: list[tuple[str, str]] = []
        real = mod.ui.tags.select

        def select(*a, **k):
            self.renders += 1
            return real(*a, **k)

        monkeypatch.setattr(mod.ui.tags, "select", select)
        monkeypatch.setattr(mod.ui, "update_select",
                            lambda id, **k: self.updates.append((id, k["selected"])))


def test_marking_keeps_link_table(monkeypatch):
    spy = _SelectSpy(monkeypatch)
    h = Harness(_members_isa({"P", "Z", "F"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        _html(scope, "fw_links_ui")
        n = spy.renders
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        scope.set_inputs(fw_feed_set={"link": "Z|F|+",
                                      "value": "target_eats_source"})
        assert len(_feeding(h)) == 2
        assert spy.renders == n and spy.updates == []


def test_values_set_elsewhere_reach_selects_in_place(monkeypatch):
    spy = _SelectSpy(monkeypatch)
    h = Harness(_members_isa({"P", "Z", "F", "S"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        html = _html(scope, "fw_links_ui")
        n = spy.renders
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        scope.set_inputs(fw_accept_all=1)       # all members: applies directly
        assert len(_feeding(h)) == 4
        assert spy.renders == n
        # The three links Accept marked; P|Z|+ already showed the value.
        ids = dict(spy.updates)
        assert len(spy.updates) == 3 and set(ids.values()) == {"target_eats_source"}
        for link_id in ids:
            assert f'id="food_web-{link_id}"' in html


def test_no_select_update_when_shape_changes_too(monkeypatch):
    # First member-to-member link is NOT a suggestion, so a position-based
    # update aimed at the old table would land on the wrong link.
    spy = _SelectSpy(monkeypatch)
    base = _members_isa({"P", "Z"})
    conns = sorted(base.connections, key=lambda c: c.polarity != "-")
    h = Harness(data_structure.IsaData(elements=base.elements, connections=conns))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        _html(scope, "fw_links_ui")
        scope.set_inputs(fw_accept_all_confirm=0)    # the button's bind value
        scope.set_inputs(fw_accept_all=1)
        scope.set_inputs(fw_accept_all_confirm=1)
        assert _flagged(h) == ["P", "Z", "F", "S"]
        assert spy.updates == []
        assert set(_feeding(h)) == {"P|Z|+", "Z|F|+", "P|F|+", "F|S|+"}
        html = _html(scope, "fw_links_ui")
        assert 'data-link="F|S|+"' in html


def test_no_group_update_when_mpf_list_changes_too(monkeypatch):
    spy = _Spy(monkeypatch)
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        _html(scope, "fw_members_ui")
        scope.set_inputs(fw_members=[])
        with reactive.isolate():               # load: other labels, S ticked
            cur = h.project.get()
        isa = cur.isa_data
        h.outside_edit(ts, cur.replace(isa_data=data_structure.IsaData(
            elements=[dataclasses.replace(e, label="Grey seal", food_web=True)
                      if e.id == "S" else e for e in isa.elements],
            connections=isa.connections)))
        html = _html(scope, "fw_members_ui")
        assert spy.updates == []
        assert re.search(r'<input[^>]*value="S"[^>]*checked', html), html


def test_note_cleared_by_outside_change():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(fw_accept={"prey": "P", "predator": "Z"})
        assert "Added as members" in _html(scope, "fw_suggest_ui")
        h.outside_edit(ts, data_structure.Project.from_isa(   # e.g. a load
            data_structure.load_sample(FIXTURE)))
        assert "Added as members" not in _html(scope, "fw_suggest_ui")


def test_note_survives_select_echo():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        scope.set_inputs(fw_accept={"prey": "P", "predator": "Z"})
        n = _changes(h)
        # An `update_select` re-fires the select's change with the model value.
        scope.set_inputs(fw_feed_set={"link": "P|Z|+",
                                      "value": "target_eats_source"})
        assert "Added as members" in _html(scope, "fw_suggest_ui")
        assert _changes(h) == n


def test_accept_all_hidden_without_suggestions():
    h = Harness()
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert "food_web-fw_accept_all" in _html(scope, "fw_suggest_ui")
    h = Harness(_marked_isa())
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert "fw_accept_all" not in _html(scope, "fw_suggest_ui")


def test_accessible_labels():
    h = Harness(_members_isa({"P", "Z"}))
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        assert 'class="visually-hidden">Food-web members' in _html(scope, "fw_members_ui")
        assert 'aria-label="P · Phytoplankton + → Z · Zooplankton"' \
            in _html(scope, "fw_links_ui")
        assert 'aria-label="Accept: Z · Zooplankton eats P · Phytoplankton"' \
            in _html(scope, "fw_suggest_ui")
    h = Harness(_marked_isa())
    with test_server(h.server) as ts:
        scope = ts.make_scope("food_web")
        html = _html(scope, "fw_summary")
        assert "(top K)" in html and "(top impact)" in html
