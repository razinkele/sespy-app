"""#41 A5 -- Rate Connections: a rating is saved only with a chosen sign.

test_server has no browser: the row-change test proves what the editor shows
for the new row. That the input value follows is proven in
test_rate_connections_e2e.py.
"""
from __future__ import annotations

import copy
import re
from dataclasses import replace

import pytest
import shiny
from _paths import TRANSLATIONS
from sespy import i18n
from sespy.data_structure import Connection, Element, IsaData, Project, Rating, Stakeholder
from shiny import reactive
from shiny.testserver import test_server

from sespy_app.event_bus import create_event_bus
from sespy_app.i18n import Translator, load_translations
from sespy_app.modules.rate_connections import rate_connections_server

KEY = "polarity.rating_needs_sign"


def _marked() -> Translator:
    """The key carries the English text in every language today, so a
    hard-coded English string would otherwise pass."""
    tr = copy.deepcopy(load_translations(TRANSLATIONS))
    tr[KEY]["lt"] = f"LT:{KEY}"
    return Translator(translations=tr, _lang="lt")


def _project() -> Project:
    """Row 0: no rating. Row 1: rated "-" by S1. Row 2: S1's rating has no
    sign (a JSON null loads as None). Every stored sign is "-", so a default
    "+" cannot hide behind it."""
    elements = [Element(id=i, label=i, type=ty) for i, ty in
                (("D001", "Drivers"), ("A001", "Activities"), ("P001", "Pressures"),
                 ("MPF1", "Marine Processes & Functioning"))]
    ends = [("D001", "A001"), ("A001", "P001"), ("P001", "MPF1")]
    ratings = [[], [Rating(rater_id="S1", polarity="-", strength="strong")],
               [replace(Rating(rater_id="S1"), polarity=None)]]
    conns = [Connection(source=s, target=t, polarity="-", ratings=r)
             for (s, t), r in zip(ends, ratings, strict=True)]
    return Project.from_isa(IsaData(elements=[], connections=[])).replace(
        isa_data=IsaData(elements=elements, connections=conns),
        stakeholders=[Stakeholder(id="S1", name="Port"), Stakeholder(id="S2", name="NGO")])


class _Rate:
    def __init__(self, scope, toasts, project):
        self.scope, self.toasts, self._project = scope, toasts, project

    def select(self, row: int) -> None:
        self.scope.set_inputs(
            connections_table_cell_selection={"type": "row", "rows": [row], "cols": []},
            connections_table_data_view_rows=[0, 1, 2])

    def shown_sign(self) -> str:
        """The option the editor's picker opens on."""
        html = self.scope.get_output("rating_editor").value["html"]
        found = re.search(r'<select[^>]*id="rate-ed_polarity".*?</select>', html, re.S)
        assert found, "the editor has no sign picker"
        picker = found.group()
        marked = [o for o in picker.split("<option")[1:] if " selected" in o]
        assert len(marked) == 1, picker
        return marked[0].split('value="')[1].split('"')[0]

    def connection(self, row: int) -> Connection:
        with reactive.isolate():
            return self._project[0].get().isa_data.connections[row]


@pytest.fixture
def rate(monkeypatch):
    tr = _marked()
    monkeypatch.setattr(i18n, "_default_translator", tr)
    toasts: list[str] = []
    monkeypatch.setattr(shiny.ui, "notification_show", lambda msg, **kw: toasts.append(str(msg)))
    holder: list[reactive.Value[Project]] = []

    def server(input, output, session):
        pd = reactive.value(_project())
        holder.append(pd)
        rate_connections_server("rate", project_data=pd, event_bus=create_event_bus(),
                                translator=tr)

    with test_server(server) as ts:
        scope = ts.make_scope("rate")
        # Every input _save reads is set: an unset one would silently stop it,
        # and a refusal test would pass for the wrong reason. Not the buttons:
        # a plain 0 counts as a click.
        scope.set_inputs(rater="S1", contested_only=False, blind_mode=False, bayesian=False,
                         ed_polarity="", ed_strength="medium", ed_confidence=3,
                         ed_delay="immediate")
        assert toasts == []
        yield _Rate(scope, toasts, holder)


def test_new_rating_sign_starts_unset(rate):
    rate.select(0)
    assert rate.shown_sign() == ""


def test_existing_rating_keeps_its_sign(rate):
    rate.select(1)
    assert rate.shown_sign() == "-"


def test_existing_rating_without_a_sign_starts_unset(rate):
    rate.select(2)
    assert rate.shown_sign() == ""


def test_row_change_resets_sign(rate):
    rate.select(1)
    rate.scope.set_inputs(ed_polarity="-")
    rate.select(0)
    assert rate.shown_sign() == ""
    rate.select(1)
    assert rate.shown_sign() == "-"


@pytest.mark.parametrize("unset", ["", "?"])
def test_save_refused_without_sign(rate, unset):
    rate.select(0)
    rate.scope.set_inputs(ed_polarity=unset)
    rate.scope.set_inputs(save_rating=1)
    assert rate.toasts == [f"LT:{KEY}"]
    assert rate.connection(0).ratings == []
    assert rate.connection(0).polarity == "-"


def test_refused_save_keeps_the_existing_rating(rate):
    rate.select(1)
    before = rate.connection(1)
    rate.scope.set_inputs(ed_polarity="", ed_strength="weak")
    rate.scope.set_inputs(save_rating=1)
    assert rate.toasts == [f"LT:{KEY}"]
    assert rate.connection(1) == before


@pytest.mark.parametrize("sign", ["+", "-"])
def test_save_with_a_sign(rate, sign):
    rate.select(0)
    rate.scope.set_inputs(ed_polarity=sign, ed_strength="strong")
    rate.scope.set_inputs(save_rating=1)
    (saved,) = rate.connection(0).ratings
    assert (saved.rater_id, saved.polarity, saved.strength) == ("S1", sign, "strong")
    assert rate.connection(0).polarity == sign
    assert len(rate.toasts) == 1 and KEY not in rate.toasts[0]


def test_saving_keeps_the_chosen_rater(rate):
    """Every save redraws the "Rating as" list. It must stay on the person who
    is rating: it used to jump back to the first one, whose rating the next
    save then replaced."""
    rate.scope.set_inputs(rater="S2")
    rate.select(0)
    rate.scope.set_inputs(ed_polarity="+")
    rate.scope.set_inputs(save_rating=1)
    assert [r.rater_id for r in rate.connection(0).ratings] == ["S2"]
    html = rate.scope.get_output("rater_picker").value["html"]
    assert '<option value="S2" selected' in html, html
