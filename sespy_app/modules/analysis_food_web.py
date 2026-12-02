"""Food Web panel (sespy >= 1.22.0): choose which Marine Processes &
Functioning (MPF) elements belong to the food web.

Feeding part: one row per link between members (a select writes
`Connection.feeding`), plus suggested links with Accept / Accept all.

Members part: a checkbox group rendered only when the MPF (id, label) list
changes; other membership changes reach it through `update_checkbox_group`.
A tick writes `Element.food_web` back as a copy of the project (then
`emit_isa_change()`), and only when a flag actually differs, so the value the
group sends back after an update does not emit again.
"""

from __future__ import annotations

import dataclasses
import json

from sespy import food_web as fw
from sespy.data_structure import IsaData, Project
from shiny import Inputs, Outputs, Session, module, reactive, render, ui

from sespy_app.event_bus import EventBus
from sespy_app.i18n import Translator, t
from sespy_app.modules import _food_web_view as view

FEEDING_VALUES = ("", "target_eats_source", "source_eats_target")


def link_key(c) -> str:
    """Identity of a connection: Edit Data forbids two links with the same
    source and target, so this is unique and survives list-index shifts."""
    return f"{c.source}|{c.target}|{c.polarity}"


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
            ui.div(
                ui.h4(t("food_web.title")),
                ui.h5(t("food_web.links"), class_="mt-3"),
                ui.input_action_button(
                    "fw_accept_all", t("food_web.accept_all"),
                    class_="btn btn-sm btn-outline-primary mb-2"),
                ui.output_ui("fw_links_ui"),
                ui.tags.hr(),
                ui.h5(t("food_web.results"), class_="mt-3"),
                ui.output_ui("fw_summary"),
                ui.output_plot("fw_chart", height="380px"),
                ui.download_button("fw_csv", t("food_web.csv"),
                                   class_="btn-sm btn-outline-secondary"),
            ),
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

    tr = translator.t if translator is not None else t
    pending: reactive.Value[frozenset[str] | None] = reactive.value(None)
    last_added: reactive.Value[list[str] | None] = reactive.value(None)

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
        last_added.set(None)
        project_data.set(current.replace(
            isa_data=IsaData(elements=elements, connections=isa.connections)))
        event_bus.emit_isa_change()

    def _names(isa: IsaData, ids) -> list[str]:
        """"id · label" for `ids`, in model order."""
        return [f"{el.id} · {el.label}" for el in isa.elements if el.id in ids]

    def _apply(marks: dict[str, str], add: set[str]) -> list[str]:
        """Set feeding marks (by link key) and tick `add` as members.

        One project write and one `emit_isa_change()`, none if nothing differs.
        Returns the names of the members that were newly added.
        """
        current = project_data.get()
        isa = current.isa_data
        changed = False
        connections = []
        for c in isa.connections:
            value = marks.get(link_key(c))
            if value is not None and c.feeding != value:
                c = dataclasses.replace(c, feeding=value)
                changed = True
            connections.append(c)
        elements = []
        added: set[str] = set()
        for el in isa.elements:
            if el.type == fw.MPF and el.id in add and not el.food_web:
                el = dataclasses.replace(el, food_web=True)
                added.add(el.id)
                changed = True
            elements.append(el)
        if not changed:
            return []
        project_data.set(current.replace(
            isa_data=IsaData(elements=elements, connections=connections)))
        event_bus.emit_isa_change()
        return _names(isa, added)

    def _accept(suggestions: list[dict]) -> None:
        marks = {f"{s['source']}|{s['target']}|+": "target_eats_source"
                 for s in suggestions}
        add = {s["prey"] for s in suggestions} | {s["predator"] for s in suggestions}
        added = _apply(marks, add)
        pending.set(None)
        last_added.set(added or None)

    def _would_add(suggestions: list[dict]) -> set[str]:
        have = set(fw.members(project_data.get().isa_data))
        return ({s["prey"] for s in suggestions}
                | {s["predator"] for s in suggestions}) - have

    # The Members group is rendered ONLY when the MPF (id, label) list changes,
    # never after the panel's own writes: a re-render rebinds the group, which
    # echoes its value back, and two quick ticks then chased each other
    # forever. A calc would not do here (an invalidated calc invalidates its
    # readers even when it recomputes an equal value, and `Value.set` dedupes
    # by identity), so the key is a value written only when it differs.
    def _mpf_key(isa: IsaData) -> tuple[tuple[str, str], ...]:
        return tuple((el.id, el.label) for el in _mpf(isa))

    with reactive.isolate():
        mpf_key: reactive.Value[tuple] = reactive.value(
            _mpf_key(project_data.get().isa_data))

    @reactive.effect
    def _track_mpf_key():
        event_bus.isa_change.get()
        key = _mpf_key(project_data.get().isa_data)
        with reactive.isolate():
            if key != mpf_key.get():
                mpf_key.set(key)

    @output
    @render.ui
    def fw_members_ui():
        choices = mpf_key.get()
        if not choices:
            return ui.p(t("food_web.no_mpf"), class_="text-muted")
        with reactive.isolate():
            selected = fw.members(project_data.get().isa_data)
        return ui.input_checkbox_group(
            "fw_members", None,
            {mid: f"{mid} · {label}" for mid, label in choices},
            selected=selected,
        )

    @reactive.effect
    def _sync_members_group():
        """Programmatic membership changes (Select all, Clear, Accept, project
        load, Edit Data) reach the group in place. Only when the model differs
        from what the group last sent, so the user's own ticks send nothing."""
        event_bus.isa_change.get()
        want = fw.members(project_data.get().isa_data)
        with reactive.isolate():
            if not mpf_key.get() or "fw_members" not in input:
                return
            have = input.fw_members() or ()
        if set(have) != set(want):
            ui.update_checkbox_group("fw_members", selected=want)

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

    # ---- feeding links -----------------------------------------------------

    @output
    @render.ui
    def fw_links_ui():
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        label = {el.id: el.label for el in isa.elements}
        name = {el.id: f"{el.id} \u00b7 {el.label}" for el in isa.elements}
        members = set(fw.members(isa))
        parts = []

        suggestions = fw.suggest_feeding_links(isa)
        if suggestions:
            parts.append(ui.p(tr("food_web.suggestions", n=len(suggestions)),
                              class_="fw-suggestions fw-bold"))
            items = []
            for s in suggestions:
                payload = json.dumps({"prey": s["prey"], "predator": s["predator"]})
                items.append(ui.tags.li(
                    tr("food_web.eats", predator=name[s["predator"]],
                       prey=name[s["prey"]]),
                    " ",
                    ui.tags.button(
                        tr("food_web.accept"), type="button",
                        class_="btn btn-sm btn-outline-success ms-2",
                        onclick=(f"Shiny.setInputValue({json.dumps(session.ns('fw_accept'))},"
                                 f" {payload}, {{priority: 'event'}});"))))
            parts.append(ui.tags.ul(*items, class_="list-unstyled"))

        pend = pending.get()
        names = _names(isa, pend) if pend else []
        if names:
            parts.append(ui.div(
                ui.p(tr("food_web.accept_all_adds", names=", ".join(names))),
                ui.input_action_button(
                    "fw_accept_all_confirm", tr("food_web.accept_all"),
                    class_="btn btn-sm btn-primary"),
                class_="alert alert-warning"))
        added = last_added.get()
        if added:
            parts.append(ui.p(tr("food_web.added_members", names=", ".join(added)),
                              class_="text-success"))

        rows = []
        for c in isa.connections:
            if c.source not in members or c.target not in members:
                continue
            opts = [("", "\u2014"),
                    ("target_eats_source",
                     tr("food_web.eats", predator=label[c.target], prey=label[c.source])),
                    ("source_eats_target",
                     tr("food_web.eats", predator=label[c.source], prey=label[c.target]))]
            key = link_key(c)
            onchange = (f"Shiny.setInputValue({json.dumps(session.ns('fw_feed_set'))},"
                        f" {{link: {json.dumps(key)}, value: this.value}},"
                        " {priority: 'event'});")
            rows.append(ui.tags.tr(
                ui.tags.td(f"{name[c.source]} {c.polarity} \u2192 {name[c.target]}"),
                ui.tags.td(ui.tags.select(
                    *[ui.tags.option(text, value=v, selected=(v == c.feeding))
                      for v, text in opts],
                    class_="form-select form-select-sm", onchange=onchange)),
                **{"data-link": key}))
        if rows:
            parts.append(ui.tags.table(ui.tags.tbody(*rows), class_="table table-sm"))
        elif members:
            parts.append(ui.p(tr("food_web.no_links"), class_="text-muted"))
        return ui.div(*parts)

    # No `ignore_init`: this input is set only by JS, so it is unset at start;
    # an unset input stops the first run with a SilentException, which leaves
    # `ignore_init` armed to swallow the user's FIRST real event. Reading an
    # unset input here is harmless (the effect just stops), and the dict check
    # rejects anything that is not an event.
    @reactive.effect
    @reactive.event(input.fw_feed_set)
    def _feed_set():
        msg = input.fw_feed_set()
        if not isinstance(msg, dict):
            return
        value = msg.get("value")
        if value not in FEEDING_VALUES:
            return
        last_added.set(None)
        _apply({msg.get("link", ""): value}, set())

    @reactive.effect
    @reactive.event(input.fw_accept)  # no ignore_init: see `_feed_set`
    def _accept_one():
        msg = input.fw_accept()
        if not isinstance(msg, dict):
            return
        found = [s for s in fw.suggest_feeding_links(project_data.get().isa_data)
                 if s["prey"] == msg.get("prey") and s["predator"] == msg.get("predator")]
        if found:
            _accept(found)

    @reactive.effect
    @reactive.event(input.fw_accept_all, ignore_init=True)
    def _accept_all():
        suggestions = fw.suggest_feeding_links(project_data.get().isa_data)
        if not suggestions:
            return
        add = _would_add(suggestions)
        if add:
            pending.set(frozenset(add))
        else:
            _accept(suggestions)

    @reactive.effect
    @reactive.event(input.fw_accept_all_confirm, ignore_init=True)
    def _accept_all_confirmed():
        if not input.fw_accept_all_confirm():
            return
        suggestions = fw.suggest_feeding_links(project_data.get().isa_data)
        add = frozenset(_would_add(suggestions))
        if add != pending.get():
            # The model changed since the list was shown: show the current
            # list again instead of applying what was never listed.
            pending.set(add or None)
            return
        _accept(suggestions)

    @reactive.effect
    def _model_changed_clears_pending():
        event_bus.isa_change.get()
        pending.set(None)

    # ---- results -----------------------------------------------------------

    @reactive.calc
    def _summary() -> dict:
        event_bus.isa_change.get()
        return fw.food_web_summary(project_data.get().isa_data)

    @output
    @render.ui
    def fw_summary():
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        if not fw.members(isa):
            return ui.p(tr("food_web.no_members"), class_="text-muted")
        s = _summary()
        if not s["has_web"]:
            return ui.p(tr("food_web.no_links"), class_="text-muted")
        cols = ["element", "level", "role", "k", "k_bu", "k_td", "ti",
                "impact", "negative"]
        header = ui.tags.tr(*(ui.tags.th(tr(f"food_web.col_{c}")) for c in cols))
        body = []
        for r in view.food_web_rows(s, tr):
            cells = [r["element"], r["level"], r["role"], r["k"], r["k_bu"],
                     r["k_td"], r["ti"], r["impact"], r["neg"]]
            body.append(ui.tags.tr(*(ui.tags.td(c) for c in cells),
                                   class_="table-warning" if r["hot"] else None))
        parts = [ui.tags.table(ui.tags.thead(header), ui.tags.tbody(*body),
                               class_="table table-sm")]
        for key, params in s["notes"]:
            parts.append(ui.p(tr(key, **params), class_="text-muted",
                              style="font-size: 0.85rem;"))
        return ui.div(*parts)

    @render.download_button(filename="food_web.csv")
    def fw_csv():
        yield view.food_web_csv(_summary())

    @output
    @render.plot
    def fw_chart():
        import matplotlib.pyplot as plt

        s = _summary()
        fig, ax = plt.subplots(figsize=(8, 3.8))
        pts = view.chart_points(s) if s["has_web"] else {}
        if pts:
            top_k, top_i = view.top_k_ids(s), view.top_impact_ids(s)
            for (prey, pred) in fw.feeding_pairs(project_data.get().isa_data):
                if prey != pred and prey in pts and pred in pts:
                    ax.annotate("", xy=pts[pred], xytext=pts[prey],
                                arrowprops={"arrowstyle": "->", "color": "#888888",
                                            "lw": 1, "shrinkA": 8, "shrinkB": 8})
            for mid, (x, y) in pts.items():
                big = mid in top_k or mid in top_i
                ax.scatter([x], [y], s=260 if big else 90, zorder=3,
                           color="#b03a2e" if big else "#7fa6c9")
                ax.annotate(mid, (x, y), textcoords="offset points",
                            xytext=(0, 12), ha="center", fontsize=8)
            ax.set_xlim(0, 1)
            ax.set_xticks([])
            ax.set_ylabel(tr("food_web.col_level"))
            ys = [y for _, y in pts.values()]
            ax.set_ylim(min(ys) - 0.5, max(ys) + 0.6)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        fig.tight_layout()
        return fig
