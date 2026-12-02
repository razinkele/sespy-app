"""Food Web panel (sespy >= 1.22.0): choose which Marine Processes &
Functioning (MPF) elements belong to the food web.

Members part: a checkbox group rendered from the model. A change writes
`Element.food_web` back as a copy of the project (then `emit_isa_change()`),
and only when a flag actually differs, so the re-render that follows an edit
(which sends the same value back) does not emit again.
"""

from __future__ import annotations

import dataclasses

from sespy import food_web as fw
from sespy.data_structure import IsaData, Project
from shiny import Inputs, Outputs, Session, module, reactive, render, ui

from sespy_app.event_bus import EventBus
from sespy_app.i18n import Translator, t


@module.ui
def analysis_food_web_ui() -> ui.Tag:
    return ui.card(
        ui.card_header(t("nav.food_web")),
        ui.layout_sidebar(
            ui.sidebar(
                ui.h5(t("food_web.members")),
                ui.p(t("food_web.members_hint"), class_="text-muted",
                     style="font-size: 0.85rem;"),
                ui.div(
                    ui.input_action_button(
                        "fw_select_all", t("food_web.select_all"),
                        class_="btn btn-sm btn-outline-primary"),
                    ui.input_action_button(
                        "fw_clear", t("food_web.clear"),
                        class_="btn btn-sm btn-outline-secondary ms-2"),
                    class_="mb-2",
                ),
                ui.output_ui("fw_members_ui"),
                width=300,
            ),
            ui.div(ui.h4(t("food_web.title"))),
        ),
        class_="sespy-card sespy-card-canvas",
        full_screen=True,
    )


@module.server
def analysis_food_web_server(
    input: Inputs,
    output: Outputs,
    session: Session,
    *,
    project_data: reactive.Value[Project],
    event_bus: EventBus,
    translator: Translator | None = None,
) -> None:

    def _mpf(isa: IsaData):
        return [e for e in isa.elements if e.type == fw.MPF]

    def _set_members(wanted: set[str]) -> None:
        """Make the MPF members exactly `wanted`; write only on a difference."""
        current = project_data.get()
        isa = current.isa_data
        changed = False
        elements = []
        for el in isa.elements:
            if el.type == fw.MPF and el.food_web != (el.id in wanted):
                el = dataclasses.replace(el, food_web=el.id in wanted)
                changed = True
            elements.append(el)
        if not changed:
            return
        project_data.set(current.replace(
            isa_data=IsaData(elements=elements, connections=isa.connections)))
        event_bus.emit_isa_change()

    @output
    @render.ui
    def fw_members_ui():
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        mpf = _mpf(isa)
        if not mpf:
            return ui.p(t("food_web.no_mpf"), class_="text-muted")
        return ui.input_checkbox_group(
            "fw_members", None,
            {el.id: f"{el.id} · {el.label}" for el in mpf},
            selected=fw.members(isa),
        )

    @reactive.effect
    @reactive.event(input.fw_members, ignore_init=True)
    def _members_changed():
        ticked = set(input.fw_members() or ())
        _set_members(ticked)

    @reactive.effect
    @reactive.event(input.fw_select_all, ignore_init=True)
    def _select_all():
        _set_members({el.id for el in _mpf(project_data.get().isa_data)})

    @reactive.effect
    @reactive.event(input.fw_clear, ignore_init=True)
    def _clear():
        _set_members(set())
