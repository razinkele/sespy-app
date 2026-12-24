"""The shared +/- picker (razinkele/SESPy#41): nothing is chosen until the
user, or evidence, chooses.

A select with an empty first option, not radio buttons:
`ui.input_radio_buttons(selected=None)` checks the first choice, and
`update_radio_buttons` drops `selected=None`, so a radio group could neither
start unset nor go back to unset.
"""
from __future__ import annotations

from collections.abc import Callable

from shiny import Session, ui

SIGNS = ("+", "-")


def read_sign(value: object) -> str | None:
    """The picker's input value as '+', '-' or None (not chosen)."""
    return value if isinstance(value, str) and value in SIGNS else None


def sign_picker(id: str, t: Callable[[str], str], *,
                selected: str | None = None, source: str = "") -> ui.TagList:
    """Reinforcing (+) / Opposing (-), starting on "Choose a sign" unless
    `selected` is a sign. Read it with `read_sign(input[id]())`.

    `source` is the citation behind an evidenced `selected`: "from: <source>"
    shows underneath for as long as that sign stays chosen."""
    sign = read_sign(selected)
    picker = ui.input_select(
        id, t("entry.polarity"),
        {"": t("polarity.choose_sign"),
         "+": t("polarity.reinforcing"),
         "-": t("polarity.opposing")},
        selected=sign or "",
    )
    if sign is None or not source:
        return ui.TagList(picker)
    return ui.TagList(picker, ui.panel_conditional(
        f"input['{id}'] === '{sign}'",
        ui.tags.small(f"{t('polarity.from_source')} {source}",
                      class_="text-muted sespy-sign-source"),
    ))


def reset_sign(session: Session, id: str) -> None:
    """Back to "Choose a sign". Call it inside an effect."""
    ui.update_select(id, selected="", session=session)
