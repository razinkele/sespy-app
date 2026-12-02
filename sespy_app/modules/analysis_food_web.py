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
                ui.output_ui("fw_suggest_ui"),
                ui.output_ui("fw_links_ui"),
                ui.tags.hr(),
                ui.h5(t("food_web.results"), class_="mt-3"),
                ui.output_ui("fw_summary"),
                ui.output_ui("fw_results_extra"),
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
    # The Project object this panel last wrote: any other project means the
    # model changed from outside the panel (load, Edit Data, ...).
    own_write: list[Project | None] = [None]

    def _write(project: Project) -> None:
        own_write[0] = project
        project_data.set(project)
        event_bus.emit_isa_change()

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
        _write(current.replace(
            isa_data=IsaData(elements=elements, connections=isa.connections)))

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
        _write(current.replace(
            isa_data=IsaData(elements=elements, connections=connections)))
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

    # The choices the page's group was last rendered with (not reactive).
    rendered_mpf: list[tuple | None] = [None]

    @output
    @render.ui
    def fw_members_ui():
        choices = mpf_key.get()
        rendered_mpf[0] = choices
        if not choices:
            return ui.p(t("food_web.no_mpf"), class_="text-muted")
        with reactive.isolate():
            selected = fw.members(project_data.get().isa_data)
        return ui.input_checkbox_group(
            "fw_members",
            ui.span(tr("food_web.members"), class_="visually-hidden"),
            {mid: f"{mid} · {label}" for mid, label in choices},
            selected=selected,
        )

    @reactive.effect
    def _sync_members_group():
        """Programmatic membership changes (Select all, Clear, Accept, project
        load, Edit Data) reach the group in place. Only when the model differs
        from what the group last sent, so the user's own ticks send nothing."""
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        want = fw.members(isa)
        if not rendered_mpf[0] or rendered_mpf[0] != _mpf_key(isa):
            # The group on the page has other choices (its re-render is
            # pending, e.g. while the panel is hidden): an update would tick
            # only the ids it has and its echo would untick the rest. The
            # re-render carries the selection.
            return
        with reactive.isolate():
            if "fw_members" not in input:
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
    # Suggestions, the "Accept all" confirmation and the "Added as members"
    # note re-render freely (`fw_suggest_ui`). The link table (`fw_links_ui`)
    # is rendered once per model SHAPE - the members and the links between
    # them, not their feeding values - so marking a link keeps the table, and
    # keyboard focus, in place. Feeding values changed elsewhere (Accept,
    # project load, Edit Data) are set in place with `ui.update_select`: each
    # select has a stable id, `fw_link_<position in the shape>`.

    def _links_shape(isa: IsaData) -> tuple:
        members = set(fw.members(isa))
        label = {el.id: el.label for el in isa.elements}
        links = tuple(
            (link_key(c), c.source, c.target, c.polarity,
             label[c.source], label[c.target])
            for c in isa.connections
            if c.source in members and c.target in members)
        return (bool(members), links)

    with reactive.isolate():
        links_shape: reactive.Value[tuple] = reactive.value(
            _links_shape(project_data.get().isa_data))
    # What the page's link table shows, as set by its last render, the user's
    # own marks and `_push_feeding_values` (not reactive): link key -> feeding
    # value, and link key -> the select's position (its id, `fw_link_<i>`).
    shown_feeding: dict[str, str] = {}
    shown_position: dict[str, int] = {}
    rendered_shape: list[tuple | None] = [None]

    @reactive.effect
    def _track_links_shape():
        event_bus.isa_change.get()
        shape = _links_shape(project_data.get().isa_data)
        with reactive.isolate():
            if shape != links_shape.get():
                links_shape.set(shape)

    @output
    @render.ui
    def fw_suggest_ui():
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        name = {el.id: f"{el.id} \u00b7 {el.label}" for el in isa.elements}
        parts = []

        suggestions = fw.suggest_feeding_links(isa)
        if suggestions:
            parts.append(ui.input_action_button(
                "fw_accept_all", tr("food_web.accept_all"),
                class_="btn btn-sm btn-outline-primary mb-2"))
            parts.append(ui.p(tr("food_web.suggestions", n=len(suggestions)),
                              class_="fw-suggestions fw-bold"))
            items = []
            for s in suggestions:
                payload = json.dumps({"prey": s["prey"], "predator": s["predator"]})
                eats = tr("food_web.eats", predator=name[s["predator"]],
                          prey=name[s["prey"]])
                items.append(ui.tags.li(
                    eats,
                    " ",
                    ui.tags.button(
                        tr("food_web.accept"), type="button",
                        class_="btn btn-sm btn-outline-success ms-2",
                        aria_label=f"{tr('food_web.accept')}: {eats}",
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
        return ui.div(*parts)

    @output
    @render.ui
    def fw_links_ui():
        shape = links_shape.get()
        rendered_shape[0] = shape
        has_members, links = shape
        with reactive.isolate():
            feeding = {link_key(c): c.feeding or ""
                       for c in project_data.get().isa_data.connections}
        shown_feeding.clear()
        shown_position.clear()
        rows = []
        for i, (key, src, tgt, polarity, src_label, tgt_label) in enumerate(links):
            value = feeding.get(key, "")
            shown_feeding[key] = value
            shown_position[key] = i
            opts = [("", "\u2014"),
                    ("target_eats_source",
                     tr("food_web.eats", predator=tgt_label, prey=src_label)),
                    ("source_eats_target",
                     tr("food_web.eats", predator=src_label, prey=tgt_label))]
            text = f"{src} \u00b7 {src_label} {polarity} \u2192 {tgt} \u00b7 {tgt_label}"
            onchange = (f"Shiny.setInputValue({json.dumps(session.ns('fw_feed_set'))},"
                        f" {{link: {json.dumps(key)}, value: this.value}},"
                        " {priority: 'event'});")
            rows.append(ui.tags.tr(
                ui.tags.td(text),
                ui.tags.td(ui.tags.select(
                    *[ui.tags.option(label, value=v, selected=(v == value))
                      for v, label in opts],
                    id=session.ns(f"fw_link_{i}"),
                    class_="form-select form-select-sm", onchange=onchange,
                    aria_label=text, **{"data-link": key})),
                **{"data-link": key}))
        if rows:
            return ui.tags.table(ui.tags.tbody(*rows), class_="table table-sm")
        if has_members:
            return ui.p(tr("food_web.no_links"), class_="text-muted")
        return None

    @reactive.effect
    def _push_feeding_values():
        """Only values the page does not already show: the user's own mark
        sends nothing. The update re-fires the select's `change`, which
        echoes the same value once and writes nothing."""
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        if rendered_shape[0] != _links_shape(isa):
            # The table's re-render is pending and carries the values; the
            # old positions may now belong to other links.
            return
        for c in isa.connections:
            key, value = link_key(c), c.feeding or ""
            if key in shown_feeding and shown_feeding[key] != value:
                shown_feeding[key] = value
                ui.update_select(f"fw_link_{shown_position[key]}", selected=value)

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
        key = msg.get("link", "")
        if key in shown_feeding:
            shown_feeding[key] = value      # the select already shows it
        now = {link_key(c): c.feeding or ""
               for c in project_data.get().isa_data.connections}
        if now.get(key, value) == value:
            # Nothing to change: e.g. the echo of an `update_select`, which
            # must not clear the "Added as members" note either.
            return
        last_added.set(None)
        _apply({key: value}, set())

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

    # No `ignore_init`: the button is rendered only while there are
    # suggestions (see `_feed_set`); `ignore_none` already skips its 0.
    @reactive.effect
    @reactive.event(input.fw_accept_all)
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

    @reactive.effect
    def _outside_change_clears_note():
        event_bus.isa_change.get()
        if project_data.get() is not own_write[0]:
            last_added.set(None)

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
            # A text cue for the highlighted rows (colour alone is not enough).
            cue = " ".join(c for c, on in (("(top K)", r["top_k"]),
                                           ("(top impact)", r["top_impact"])) if on)
            element = ui.tags.td(r["element"],
                                 ui.span(" " + cue, class_="visually-hidden")
                                 if cue else None)
            cells = [r["level"], r["role"], r["k"], r["k_bu"],
                     r["k_td"], r["ti"], r["impact"], r["neg"]]
            body.append(ui.tags.tr(element, *(ui.tags.td(c) for c in cells),
                                   class_="table-warning" if r["hot"] else None))
        parts = [ui.tags.table(ui.tags.thead(header), ui.tags.tbody(*body),
                               class_="table table-sm")]
        for key, params in s["notes"]:
            parts.append(ui.p(tr(key, **params), class_="text-muted",
                              style="font-size: 0.85rem;"))
        return ui.div(*parts)

    # The chart and the CSV button exist only while there are results; the
    # wrapper re-renders only when that flips, not on every edit.
    def _has_web(isa: IsaData) -> bool:
        return any(prey != pred for prey, pred in fw.feeding_pairs(isa))

    with reactive.isolate():
        has_web: reactive.Value[bool] = reactive.value(
            _has_web(project_data.get().isa_data))

    @reactive.effect
    def _track_has_web():
        event_bus.isa_change.get()
        value = _has_web(project_data.get().isa_data)
        with reactive.isolate():
            if value != has_web.get():
                has_web.set(value)

    @output
    @render.ui
    def fw_results_extra():
        if not has_web.get():
            return None
        return ui.div(
            ui.output_plot("fw_chart", height="380px"),
            ui.download_button("fw_csv", tr("food_web.csv"),
                               class_="btn-sm btn-outline-secondary"),
        )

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
