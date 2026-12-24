"""Live feedback #17 (2026-11-11): "It would be good if in AI-assisted SES
creation it would be possible to change the polarity, since there are some
logical problems. And also in some cases the word 'enables' is not always
suitable ... (What does Rating in the feedback give?)"

Ported from the R app's connection review (connection_review_tabbed.R): each
suggested connection has a sign and a reverse-direction control; a changed row
reads with R's neutral wording (drives/increases, affects/reduces) instead of
the type verb. The Feedback dialog says what the rating is for.

razinkele/SESPy#41: the sign is chosen from evidence or by the user, never
preset. A row without evidence starts on "Choose a sign".

test_server runs no JavaScript: these tests cover the server's half of the
rules in ROW_JS; test_wizard_e2e.py covers the browser's.
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from html import escape
from pathlib import Path

import pytest
import shiny
from _paths import TRANSLATIONS
from _wizard_rows import rows as review_rows
from sespy import i18n
from sespy.data_structure import ConnectionSuggestion, IsaData, Project
from shiny import reactive
from shiny.testserver import test_server

from sespy_app.event_bus import create_event_bus
from sespy_app.i18n import Translator, load_translations
from sespy_app.modules.ai_isa_wizard import (
    _ClaudeIdle,
    _render_connection_review,
    _render_suggestions_table,
    ai_isa_wizard_server,
    ai_isa_wizard_ui,
)
from sespy_app.modules.topbar_actions import _feedback_modal

ROOT = Path(__file__).resolve().parents[1]
TR = Translator(translations=load_translations(TRANSLATIONS))
LANGS = ("en", "es", "fr", "de", "lt", "pt", "it", "no", "el")
# Names with R knowledge-base matches, so R's scorer yields suggestions.
NAMES = {"drivers": "Food security", "activities": "Commercial fishing",
         "pressures": "Overfishing", "states": "Fish stock decline",
         "impacts": "Reduced fish provisioning", "welfare": "Income",
         "responses": "Fishing quotas"}
FREEFORM = ["drivers", "activities", "pressures", "states", "impacts", "welfare", "responses"]
SUGG = [ConnectionSuggestion(source="R001", target="D001", polarity="+",
                             relevance=0.3, rationale="MPA enables Tourism")]
LABELS = {"R001": "MPA", "D001": "Tourism"}


UNSIGNED = ConnectionSuggestion(source="R001", target="D001", polarity=None,
                                relevance=0.3, rationale="MPA affects Tourism")
EVIDENCED = ConnectionSuggestion(source="R001", target="D001", polarity="-",
                                 relevance=0.3, rationale="MPA restricts Tourism",
                                 polarity_source="Smith & Jones 2020")


def test_each_row_has_a_sign_picker_and_a_reverse_control(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", TR)
    html = str(_render_connection_review(SUGG, _ClaudeIdle(), False, LABELS))
    (r,) = review_rows(html)
    assert r.input("pol") == "pol_0_sp3_0" and r.input("swap") == "swap_0_sp3_0"
    row = re.search(r'<tr[^>]*class="wiz-sugg"[^>]*>', html).group(0)
    for attr, value in (("data-from-label", "MPA"), ("data-to-label", "Tourism"),
                        ("data-pol", "+"),
                        ("data-vpos", TR.t("wizard.verb_positive")),
                        ("data-vneg", TR.t("wizard.verb_negative"))):
        assert f'{attr}="{escape(value)}"' in row, attr
    assert r.sign == "+" and r.glyph == "+"


def _one_row(monkeypatch, s, *, rule_based=True, lang="en"):
    tr = Translator(translations=load_translations(TRANSLATIONS))
    tr.set_language(lang)
    monkeypatch.setattr(i18n, "_default_translator", tr)
    table = "sp3" if rule_based else "sp4"
    (r,) = review_rows(str(_render_suggestions_table(
        [s], table=table, title="T", labels=LABELS, rule_based=rule_based)), table)
    return r


def test_unsigned_row_shows_affects_and_no_glyph(monkeypatch):
    r = _one_row(monkeypatch, UNSIGNED)
    assert r.glyph == "" and r.data["pol"] == "" and r.source is None
    assert r.cell("wiz-rat") == "MPA affects Tourism"
    # The library writes this rationale in English; the row is translated.
    spanish = TR.translations["polarity.affects"]["es"]
    assert spanish != "affects"
    assert _one_row(monkeypatch, UNSIGNED, lang="es").cell("wiz-rat") \
        == f"MPA {spanish} Tourism"


def test_unset_row_shows_choose_a_sign_prompt(monkeypatch):
    r = _one_row(monkeypatch, UNSIGNED)
    assert r.sign is None
    assert re.search(r'<option value="" selected[^>]*>\s*Choose a sign', r.html)


def test_claude_sp4_row_starts_unsigned(monkeypatch):
    s = ConnectionSuggestion("R001", "D001", None, 0.8, "Protection draws visitors")
    r = _one_row(monkeypatch, s, rule_based=False)
    assert r.sign is None and r.glyph == ""
    assert r.cell("wiz-rat") == "Protection draws visitors"      # as returned


def test_evidenced_row_shows_its_citation(monkeypatch):
    r = _one_row(monkeypatch, EVIDENCED)
    assert r.sign == "-" and r.glyph == "\u2212"
    assert r.source == "from: Smith & Jones 2020"
    assert r.cell("wiz-rat") == "MPA restricts Tourism"


def test_the_page_carries_the_row_updater_script(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", TR)
    html = str(ai_isa_wizard_ui("wizard"))
    assert "wiz-sugg" in html and "<script" in html


# ---- what Finish saves -------------------------------------------------------

@contextmanager
def _wizard(monkeypatch):
    monkeypatch.setattr(i18n, "_default_translator", TR)
    monkeypatch.setattr(shiny.ui, "notification_show", lambda *a, **kw: None)
    holder: list[reactive.Value[Project]] = []

    def server(input, output, session):
        pd = reactive.value(Project.from_isa(IsaData()))
        holder.append(pd)

        @reactive.effect
        @reactive.event(session.make_scope("wizard").input["test_empty_project"],
                        ignore_init=True)
        def _():                                    # as another page would
            pd.set(Project.from_isa(IsaData()))

        ai_isa_wizard_server("wizard", project_data=pd, event_bus=create_event_bus(),
                             translator=TR)

    with test_server(server) as ts:
        yield ts.make_scope("wizard"), holder


def _clicker(scope):
    clicks = {}

    def click(btn):
        scope.set_inputs(**{btn: 0}) if btn not in clicks else None
        clicks.setdefault(btn, 0)
        clicks[btn] += 1
        scope.set_inputs(**{btn: clicks[btn]})
    return click


def _drive_to_review(scope, click=None, *, replace=False):
    """`click` from an earlier run keeps counting its buttons; `replace`
    confirms the "Start over?" dialog."""
    click = click or _clicker(scope)
    click("wizard_start")
    if replace:
        click("wizard_replace")
    answers = {0: ("answer_regional_sea", "baltic"), 1: ("answer_ecosystem_type", "Open coast"),
               2: ("answer_countries", ["LT"]), 3: ("answer_main_issue", ["Eutrophication"])}
    for step in range(11):
        if step in answers:
            scope.set_inputs(**{answers[step][0]: answers[step][1]})
        else:
            target = FREEFORM[step - 4]
            gen = scope.get_export("gen").value[target]   # K1 row-id generation
            scope.set_inputs(**{f"entry_{gen}_{target}_0": NAMES[target]})
        click("wizard_next")
    html = scope.get_output("wizard_step_render").value["html"]
    assert review_rows(html)
    return html, click


def _evidenced(html):
    return next(r for r in review_rows(html) if r.sign)


def _saved(holder):
    with reactive.isolate():
        return [(c.source, c.target, c.polarity)
                for c in holder[0].get().isa_data.connections]


def _again(scope, click):
    """The same suggestion set rendered anew, by starting the (stubbed) Claude
    call: what the rows show now can only come from the server's state."""
    click("wizard_claude_generate")
    click("wizard_claude_consent_confirm")
    html = scope.get_output("wizard_step_render").value["html"]
    assert "spinner-border" in html, "the step did not re-render"
    return html


def test_finish_saves_a_flipped_and_reversed_connection(monkeypatch):
    with _wizard(monkeypatch) as (scope, holder):
        html, click = _drive_to_review(scope)
        r = _evidenced(html)
        flipped = "-" if r.sign == "+" else "+"
        scope.set_inputs(**{r.input("accept"): True, r.input("pol"): flipped,
                            r.input("swap"): True})
        click("wizard_finish")
        assert _saved(holder) == [(r.data["to-id"], r.data["from-id"], flipped)]


def test_finish_keeps_an_unchanged_row_as_suggested(monkeypatch):
    with _wizard(monkeypatch) as (scope, holder):
        html, click = _drive_to_review(scope)
        r = _evidenced(html)
        scope.set_inputs(**{r.input("accept"): True})       # picker/reverse never touched
        click("wizard_finish")
        assert _saved(holder) == [(r.data["from-id"], r.data["to-id"], r.sign)]


# ---- the evidence rule ---------------------------------------------------------

@contextmanager
def _claude_wizard(monkeypatch, *outcomes):
    """A wizard whose Claude backend is stubbed: each call returns the next
    outcome; without any it blocks until the test ends."""
    import threading

    import sespy.claude_backend as cb
    done, queue = threading.Event(), list(outcomes)

    def fake(state):
        if queue:
            return queue.pop(0)(state)
        done.wait(30)
        return _outcome()
    monkeypatch.setattr(cb, "suggest_connections", fake)
    with _wizard(monkeypatch) as (scope, holder):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        try:
            yield scope, holder
        finally:
            done.set()


def _outcome(*sugg):
    from typing import get_args

    from sespy.claude_backend import DropReason, ValidationOutcome
    return ValidationOutcome(suggestions=list(sugg), raw_count=len(sugg),
                             drops_by_reason=dict.fromkeys(get_args(DropReason), 0))


def _wait_sp4(scope, old=()):
    """Wait for a Claude table with other row ids than `old`."""
    import time
    deadline = time.time() + 20
    while time.time() < deadline:
        html = scope.get_output("wizard_step_render").value["html"]
        found = review_rows(html, "sp4")
        if found and [r.input("pol") for r in found] != list(old):
            return html
        time.sleep(0.1)
    raise AssertionError("Claude table never rendered")


def test_evidenced_row_shows_from_and_hides_after_change(monkeypatch):
    with _claude_wizard(monkeypatch) as (scope, _holder):
        html, click = _drive_to_review(scope)
        r = _evidenced(html)
        assert r.source.startswith("from: ")
        pol, other = r.input("pol"), "-" if r.sign == "+" else "+"
        scope.set_inputs(**{pol: other})
        # Back on the evidenced sign, it is the user's choice, not evidence.
        scope.set_inputs(**{pol: r.sign})
        after = {x.data["row"]: x for x in review_rows(_again(scope, click))}[r.data["row"]]
        assert after.sign == r.sign and after.source is None
        assert after.data["evidenced"] == ""


@pytest.mark.parametrize("un_reverse", [False, True])
def test_reverse_clears_evidenced_keeps_picked(monkeypatch, un_reverse):
    with _claude_wizard(monkeypatch) as (scope, _holder):
        html, click = _drive_to_review(scope)
        kept, picked = [r for r in review_rows(html) if r.sign][0], \
            next(r for r in review_rows(html) if not r.sign)
        scope.set_inputs(**{picked.input("pol"): "-", kept.input("pol"): kept.sign})
        scope.set_inputs(**{picked.input("swap"): True, kept.input("swap"): True})
        if un_reverse:
            scope.set_inputs(**{picked.input("swap"): False, kept.input("swap"): False})
        after = {r.data["row"]: r for r in review_rows(_again(scope, click))}
        a, b = after[kept.data["row"]], after[picked.data["row"]]
        # The evidence was for the other direction; undoing does not restore it.
        assert a.sign is None and a.source is None and a.glyph == ""
        assert b.sign == "-"
        for old, new in ((kept, a), (picked, b)):
            assert new.checked("swap") is not un_reverse
            ends = (old.data["from-id"], old.data["to-id"])
            assert (new.cell("wiz-src"), new.cell("wiz-tgt")) \
                == (ends if un_reverse else ends[::-1])
            left, right = old.data["from-label"], old.data["to-label"]
            if not un_reverse:
                left, right = right, left
            verb = TR.t("wizard.verb_negative" if new is b else "polarity.affects")
            assert new.cell("wiz-rat") == f"{left} {verb} {right}"


def test_a_sign_picked_after_reverse_counts(monkeypatch):
    """The cleared picker reports "" and then the new pick, even when that is
    the sign the evidence had."""
    with _wizard(monkeypatch) as (scope, holder):
        html, click = _drive_to_review(scope)
        r = _evidenced(html)
        scope.set_inputs(**{r.input("pol"): r.sign, r.input("accept"): True})
        scope.set_inputs(**{r.input("swap"): True})
        click("wizard_finish")
        assert _saved(holder) == []                         # refused: no sign now
        scope.set_inputs(**{r.input("pol"): ""})            # what ROW_JS does
        scope.set_inputs(**{r.input("pol"): r.sign})
        click("wizard_finish")
        assert _saved(holder) == [(r.data["to-id"], r.data["from-id"], r.sign)]


# ---- row ids and suggestion sets -----------------------------------------------

def test_row_ids_carry_generation(monkeypatch):
    with _wizard(monkeypatch) as (scope, _holder):
        html, click = _drive_to_review(scope)
        before = [r.input("pol") for r in review_rows(html)]
        click("wizard_back")
        click("wizard_next")
        after = [r.input("pol") for r in review_rows(
            scope.get_output("wizard_step_render").value["html"])]
        assert len(after) == len(before) and not set(after) & set(before)


def _pair(state, a, b):
    ids = {e.type: e.id for e in state.elements}
    return ConnectionSuggestion(ids[a], ids[b], None, 0.9, f"{a} to {b}")


def test_new_suggestion_set_starts_unpicked(monkeypatch):
    """Asking Claude again gives a new set, even with the same connection."""
    def same(state):
        return _outcome(_pair(state, "Drivers", "Activities"))
    with _claude_wizard(monkeypatch, same, same) as (scope, _holder):
        _html, click = _drive_to_review(scope)
        click("wizard_claude_generate")
        click("wizard_claude_consent_confirm")
        (r,) = review_rows(_wait_sp4(scope), "sp4")
        scope.set_inputs(**{r.input("pol"): "-", r.input("accept"): True,
                            r.input("swap"): True})
        click("wizard_claude_generate")
        (r2,) = review_rows(_wait_sp4(scope, [r.input("pol")]), "sp4")
        assert r2.sign is None
        assert not r2.checked("accept") and not r2.checked("swap")


def test_pick_never_moves_to_another_connection(monkeypatch):
    """Row 0 of the next set is another connection: nothing picked on the old
    row 0 may reach it. Two rows for one pair keep separate picks."""
    def first(state):
        return _outcome(_pair(state, "Drivers", "Activities"))

    def second(state):
        p = _pair(state, "Activities", "Pressures")
        return _outcome(p, p)
    with _claude_wizard(monkeypatch, first, second) as (scope, holder):
        _html, click = _drive_to_review(scope)
        click("wizard_claude_generate")
        click("wizard_claude_consent_confirm")
        (r,) = review_rows(_wait_sp4(scope), "sp4")
        scope.set_inputs(**{r.input("pol"): "-", r.input("accept"): True})
        click("wizard_claude_generate")
        a, b = review_rows(_wait_sp4(scope, [r.input("pol")]), "sp4")
        # A late message for the old row is ignored.
        scope.set_inputs(**{r.input("pol"): "+"})
        scope.set_inputs(**{b.input("pol"): "+", b.input("accept"): True})
        click("wizard_finish")
        assert _saved(holder) == [(b.data["from-id"], b.data["to-id"], "+")]
        assert a.sign is None


# ---- Back, Start over and re-renders keep or drop the picks --------------------

def _html(scope):
    return scope.get_output("wizard_step_render").value["html"]


def _step(scope):
    return scope.get_export("step").value


def _rename(scope, target, name):
    gen = scope.get_export("gen").value[target]
    scope.set_inputs(**{f"entry_{gen}_{target}_0": name})


def test_back_next_keeps_picks_when_elements_unchanged(monkeypatch):
    with _wizard(monkeypatch) as (scope, holder):
        html, click = _drive_to_review(scope)
        r = next(r for r in review_rows(html) if not r.sign)
        scope.set_inputs(**{r.input("pol"): "-", r.input("swap"): True,
                            r.input("accept"): True})
        click("wizard_back")
        assert _step(scope) == 10
        click("wizard_next")
        after = {x.data["row"]: x for x in review_rows(_html(scope))}[r.data["row"]]
        assert after.sign == "-" and after.checked("swap") and after.checked("accept")
        # A row nobody touched still has its evidence.
        assert _evidenced(_html(scope)).source.startswith("from: ")
        click("wizard_finish")                       # the new inputs never reported
        assert _saved(holder) == [(r.data["to-id"], r.data["from-id"], "-")]


def test_renamed_element_resets_only_its_rows(monkeypatch):
    with _wizard(monkeypatch) as (scope, _holder):
        html, click = _drive_to_review(scope)
        scope.set_inputs(**{r.input(c): v for r in review_rows(html)
                            for c, v in (("pol", "-"), ("accept", True))})
        click("wizard_back")
        _rename(scope, "responses", "Fishing quota rules")
        click("wizard_next")
        rows = review_rows(_html(scope))
        renamed = [r for r in rows if "Fishing quota rules"
                   in (r.data["from-label"], r.data["to-label"])]
        others = [r for r in rows if r not in renamed]
        assert renamed and others
        assert not any(r.checked("accept") for r in renamed)
        assert all(r.sign is None or r.source for r in renamed)
        assert all(r.checked("accept") and r.sign == "-" for r in others)


def test_back_drops_sp4_entries(monkeypatch):
    def one(state):
        return _outcome(_pair(state, "Drivers", "Activities"))
    with _claude_wizard(monkeypatch, one, one) as (scope, holder):
        _drive, click = _drive_to_review(scope)
        click("wizard_claude_generate")
        click("wizard_claude_consent_confirm")
        (r,) = review_rows(_wait_sp4(scope), "sp4")
        scope.set_inputs(**{r.input("pol"): "-", r.input("accept"): True})
        click("wizard_back")
        click("wizard_next")
        assert review_rows(_html(scope), "sp4") == []
        click("wizard_claude_generate")
        (r2,) = review_rows(_wait_sp4(scope), "sp4")
        assert r2.sign is None and not r2.checked("accept")
        click("wizard_finish")
        assert _saved(holder) == []


@pytest.mark.parametrize("emptied", [False, True])
def test_start_over_empties_state(monkeypatch, emptied):
    """Both ways back in: the "Start over?" dialog, and Start on a project
    that was emptied elsewhere. The same names give the same ids and labels."""
    def one(state):
        return _outcome(_pair(state, "Drivers", "Activities"))
    with _claude_wizard(monkeypatch, one) as (scope, holder):
        html, click = _drive_to_review(scope)
        click("wizard_claude_generate")
        click("wizard_claude_consent_confirm")
        html = _wait_sp4(scope)
        scope.set_inputs(**{r.input(c): v for r in review_rows(html) + review_rows(html, "sp4")
                            for c, v in (("pol", "-"), ("accept", True))})
        click("wizard_finish")
        assert _saved(holder)
        if emptied:
            click("test_empty_project")
            assert _saved(holder) == []
        html, click = _drive_to_review(scope, click, replace=not emptied)
        assert not any(r.checked("accept") for r in review_rows(html))
        assert all(r.sign is None or r.source for r in review_rows(html))
        assert review_rows(html, "sp4") == []        # not last run's Claude table


def test_pick_survives_claude_rerender(monkeypatch):
    def one(state):
        return _outcome(_pair(state, "Drivers", "Activities"))
    with _claude_wizard(monkeypatch, one) as (scope, holder):
        html, click = _drive_to_review(scope)
        r = next(r for r in review_rows(html) if not r.sign)
        scope.set_inputs(**{r.input("pol"): "-", r.input("accept"): True})
        click("wizard_claude_generate")
        click("wizard_claude_consent_confirm")
        html = _wait_sp4(scope)
        after = {x.data["row"]: x for x in review_rows(html)}[r.data["row"]]
        assert after.sign == "-" and after.checked("accept")
        assert after.input("pol") == r.input("pol")   # same set, same input
        click("wizard_finish")
        assert _saved(holder) == [(r.data["from-id"], r.data["to-id"], "-")]


# ---- rating hint ---------------------------------------------------------------

def test_feedback_dialog_says_what_the_rating_is_for():
    html = str(_feedback_modal(TR))
    assert escape(TR.t("feedback.rating_help"), quote=False) in html


@pytest.mark.parametrize("key", ["wizard.verb_positive", "wizard.verb_negative",
                                 "wizard.reverse", "feedback.rating_help"])
def test_new_keys_cover_all_languages(key):
    tr = load_translations(TRANSLATIONS)
    for lang in LANGS:
        assert tr[key].get(lang, "").strip(), (key, lang)
    assert sum(tr[key][lang] != tr[key]["en"] for lang in LANGS[1:]) >= 7, key
