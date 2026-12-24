"""#41 A1 -- the shared sign picker: nothing preselected.

test_server does not feed update_* messages back into inputs, so the reset
test records the call; the browser proof is test_data_entry_e2e.py.
"""
from __future__ import annotations

import re

import pytest
from _paths import TRANSLATIONS
from sespy.i18n import Translator, load_translations
from shiny import module, reactive, render
from shiny.testserver import test_server

from sespy_app.modules._sign_picker import read_sign, reset_sign, sign_picker

TR = Translator(translations=load_translations(TRANSLATIONS))


def _selected(html: str) -> list[str]:
    return re.findall(r'<option value="([^"]*)" selected', html)


def test_picker_initial_value_is_none():
    html = str(sign_picker("sign", TR.t))
    assert _selected(html) == [""]
    assert read_sign("") is None
    assert re.findall(r'<option value="([^"]*)"', html) == ["", "+", "-"]
    assert TR.t("polarity.reinforcing") in html and TR.t("polarity.opposing") in html


def test_picker_shows_choose_a_sign_prompt_while_unset():
    html = str(sign_picker("sign", TR.t))
    assert re.search(r'<option value="" selected[^>]*>\s*Choose a sign', html)
    assert "sespy-sign-source" not in html


@pytest.mark.parametrize("sign", ["+", "-"])
def test_picker_selected_evidence_shows_source(sign):
    html = str(sign_picker("sign", TR.t, selected=sign, source="Smith & Jones 2020"))
    assert _selected(html) == [sign]
    assert "from: Smith &amp; Jones 2020" in html
    # Shown only while the evidenced sign is still the chosen one.
    assert f"input['sign'] === '{sign}'" in html.replace("&#39;", "'").replace("&apos;", "'")


@pytest.mark.parametrize("selected", [None, "", "?", "positive"])
def test_a_source_without_a_sign_shows_nothing(selected):
    html = str(sign_picker("sign", TR.t, selected=selected, source="Smith 2020"))
    assert _selected(html) == [""]
    assert "Smith 2020" not in html


def test_reset_returns_to_none(monkeypatch):
    sent: list[tuple[str, dict]] = []

    def server(input, output, session):
        monkeypatch.setattr(session, "send_input_message",
                            lambda id, msg: sent.append((id, msg)), raising=False)

        @reactive.effect
        @reactive.event(input.go, ignore_init=True)
        def _():
            reset_sign(session, "sign")

    with test_server(server) as ts:
        ts.set_inputs(go=0)
        ts.set_inputs(go=1)
    # The empty value must really be sent: Shiny drops a None from the message.
    assert len(sent) == 1 and sent[0][0] == "sign"
    assert sent[0][1]["value"] in ("", [""])


@pytest.mark.parametrize("value, sign", [
    ("+", "+"), ("-", "-"), ("", None), (None, None), ("?", None), (["+"], None), (1, None)])
def test_read_sign_maps_empty_to_none(value, sign):
    assert read_sign(value) == sign


def test_picker_id_is_namespaced_in_a_module():
    @module.server
    def mod(input, output, session):
        @output
        @render.ui
        def box():
            return sign_picker("sign", TR.t, selected="+", source="Smith 2020")

    with test_server(lambda input, output, session: mod("m")) as ts:
        html = ts.make_scope("m").get_output("box").value["html"]
    assert 'id="m-sign"' in html
    assert 'data-ns-prefix="m-"' in html      # input['sign'] resolves inside the module


def test_no_radio_buttons():
    # input_radio_buttons(selected=None) checks the first choice.
    assert 'type="radio"' not in str(sign_picker("sign", TR.t))
