"""Rate Connections — QSEM-C2 multi-rater elicitation UI.

Stakeholders (raters) record their own rating (polarity/strength/confidence/
delay) of an existing connection. Each save upserts one Rating per
(rater, connection) and recomputes the consensus via network.upsert_rating,
then writes through project_data so every analysis sees the new consensus.
Reuses the PIMS Stakeholders register as the rater list. No structural
editing here (that lives in Edit Data).
"""
from __future__ import annotations

from sespy import network
from sespy.constants import DELAY_LEVELS
from sespy.data_structure import IsaData, Rating
from shiny import Inputs, Outputs, Session, module, reactive, render, ui

from sespy_app.event_bus import EventBus
from sespy_app.i18n import Translator, t
from sespy_app.modules._sign_picker import read_sign, sign_picker

_STRENGTHS = ("weak", "medium", "strong")


@module.ui
def rate_connections_ui() -> ui.Tag:
    return ui.card(
        ui.card_header(t("rate.title")),
        ui.layout_sidebar(
            ui.sidebar(
                ui.output_ui("rater_picker"),
                ui.tags.hr(),
                ui.input_checkbox("contested_only", t("rate.contested_only"), value=False),
                ui.input_checkbox("blind_mode", t("rate.blind_mode"), value=False),
                ui.input_checkbox("bayesian", t("rate.bayesian"), value=False),
                width=260,
            ),
            ui.div(
                ui.output_ui("contested_count"),
                ui.output_data_frame("connections_table"),
                ui.output_ui("table_legend"),
                ui.tags.hr(),
                ui.output_ui("rating_editor"),
                ui.tags.hr(),
                ui.h5(t("rate.current_ratings")),
                ui.output_ui("current_ratings"),
            ),
        ),
        class_="sespy-card sespy-card-canvas",
        full_screen=True,
    )


@module.server
def rate_connections_server(
    input: Inputs,
    output: Outputs,
    session: Session,
    *,
    project_data,
    event_bus: EventBus,
    translator: Translator | None = None,
) -> None:
    sel_idx: reactive.Value = reactive.value(None)

    @reactive.calc
    def displayed_connections():
        """(true_idx, connection) pairs for the table — full list, or only
        polarity-contested rows when the filter is on. Delegates to the pure
        network.displayed_pairs (unit-tested). `input.contested_only()` is read
        directly (NO try/except — it is a static sidebar checkbox, always
        present; a guard would silently drop the reactive dependency)."""
        event_bus.isa_change.get()
        return network.displayed_pairs(
            project_data.get().isa_data.connections,
            contested_only=input.contested_only(),
            bayesian=input.bayesian(),
        )

    @output
    @render.ui
    def rater_picker():
        shs = project_data.get().stakeholders
        if not shs:
            return ui.tags.p(t("rate.no_stakeholders"), class_="text-muted")
        # Every project change redraws this list, a saved rating included. Keep
        # the person who is rating: without `selected` the browser goes back to
        # the first one, and the next rating is saved in the wrong name.
        with reactive.isolate():
            try:
                current = input.rater()
            except Exception:
                current = None
        choices = {s.id: s.name for s in shs}
        return ui.input_select("rater", t("rate.rating_as"), choices,
                               selected=current if current in choices else None)

    @output
    @render.data_frame
    def connections_table():
        import pandas as pd
        try:
            rater = input.rater()
        except Exception:
            rater = None
        isa = project_data.get().isa_data
        by_id = {el.id: el.label for el in isa.elements}
        contested_label = t("rate.contested")
        bayes = input.bayesian()
        cols = ["source", "target", "polarity", "strength", "confidence", "delay",
                "#ratings", "mine", "disagreement"]
        p_col, s_col = t("rate.p_plus"), t("rate.strength_post")
        if bayes:
            cols += [p_col, s_col]
        rows = []
        for _true_idx, c in displayed_connections():
            # Only the sign criterion changes under the toggle; the strength /
            # confidence spreads (the '~' legend) stay truthful.
            d = network.connection_disagreement(c)
            if bayes:
                d = {**d, "polarity_contested": network.bayesian_contested(c)}
            row = {
                "source": f"{c.source} · {by_id.get(c.source, '?')}",
                "target": f"{c.target} · {by_id.get(c.target, '?')}",
                "polarity": c.polarity,
                "strength": c.strength,
                "confidence": c.confidence,
                "delay": c.delay,
                "#ratings": len(c.ratings),
                "mine": "✓" if rater and any(r.rater_id == rater for r in c.ratings) else "—",
                "disagreement": network.disagreement_cell(d, contested_label=contested_label),
            }
            if bayes:
                if not c.ratings:
                    row[p_col] = "—"
                    row[s_col] = "—"
                else:
                    pol = network.polarity_posterior(c)
                    st = network.strength_posterior(c)
                    row[p_col] = f"{pol['p_plus']:.2f} [{pol['ci_low']:.2f}–{pol['ci_high']:.2f}]"
                    row[s_col] = f"{st['map']} {st['mean'][st['map']]:.2f}"
            rows.append(row)
        return render.DataGrid(
            pd.DataFrame(rows or [{k: "" for k in cols}], columns=cols),
            selection_mode="row", height="260px",
        )

    @reactive.effect
    def _track_selection():
        sel = connections_table.cell_selection()
        if sel and sel.get("rows"):
            sel_idx.set(sel["rows"][0])

    @reactive.effect
    @reactive.event(input.rater)
    def _reset_selection_on_rater():
        sel_idx.set(None)

    @reactive.effect
    @reactive.event(input.contested_only)
    def _reset_selection_on_filter():
        sel_idx.set(None)

    @reactive.effect
    @reactive.event(input.bayesian)
    def _reset_selection_on_bayesian():
        sel_idx.set(None)

    @output
    @render.ui
    def table_legend():
        base = ui.tags.small("⚠ contested sign · ~ strength/confidence spread (0–2 / 0–4)",
                             class_="text-muted")
        if not input.bayesian():
            return base
        return ui.div(base, ui.tags.br(),
                      ui.tags.small(t("rate.bayesian_legend"), class_="text-muted"))

    def _selected():
        """(true_idx, connection) for the cached displayed-row selection, or
        (None, None). SOLE lookup path: resolves sel_idx (a DISPLAYED-row index)
        through displayed_connections() to the TRUE full-list index. Never index
        isa_data.connections by the raw sel_idx (would corrupt under the filter)."""
        idx = sel_idx.get()
        if idx is None:
            return None, None
        pairs = displayed_connections()
        if idx >= len(pairs):
            return None, None
        return pairs[idx]   # (true_idx, conn)

    @output
    @render.ui
    def rating_editor():
        event_bus.isa_change.get()
        try:
            rater = input.rater()
        except Exception:
            rater = None
        _, conn = _selected()
        if not rater or conn is None:
            return ui.tags.p(t("rate.select_connection"), class_="text-muted")
        ex = next((r for r in conn.ratings if r.rater_id == rater), None)
        return ui.div(
            ui.h5(t("rate.your_rating")),
            sign_picker("ed_polarity", t, selected=ex.polarity if ex else None),
            ui.input_select("ed_strength", t("rate.strength"),
                            {s: t(f"strength.{s}") for s in _STRENGTHS},
                            selected=ex.strength if ex else "medium"),
            ui.input_slider("ed_confidence", t("rate.confidence"), min=1, max=5,
                            value=ex.confidence if ex else 3, step=1),
            ui.input_select("ed_delay", t("rate.delay"),
                            {lvl: t(f"delay.{lvl}") for lvl in DELAY_LEVELS},
                            selected=ex.delay if ex else "immediate"),
            ui.input_action_button("save_rating", t("rate.save"), class_="btn btn-primary"),
            ui.input_action_button("remove_rating", t("rate.remove"),
                                   class_="btn btn-outline-danger", style="margin-left:8px;"),
        )

    @output
    @render.ui
    def current_ratings():
        event_bus.isa_change.get()
        _, conn = _selected()
        if conn is None or not conn.ratings:
            return ui.tags.p("—", class_="text-muted")
        try:
            rater = input.rater()
        except Exception:
            rater = None
        rater_has_rated = bool(rater) and any(r.rater_id == rater for r in conn.ratings)
        if input.blind_mode() and not rater_has_rated:
            return ui.tags.p(t("rate.blind_hidden"), class_="text-muted")
        name_by_id = {s.id: s.name for s in project_data.get().stakeholders}
        return ui.tags.ul(*[
            ui.tags.li(f"{name_by_id.get(r.rater_id, r.rater_id)}: "
                       f"{r.polarity}/{r.strength}/{r.confidence}/{r.delay}")
            for r in conn.ratings
        ])

    @output
    @render.ui
    def contested_count():
        event_bus.isa_change.get()
        conns = project_data.get().isa_data.connections
        if input.bayesian():
            n = sum(1 for c in conns if network.bayesian_contested(c))
        else:
            n = sum(1 for c in conns
                    if network.connection_disagreement(c)["polarity_contested"])
        return ui.tags.p(t("rate.contested_count", n=n),
                         class_="text-muted", style="margin-bottom:4px;")

    def _persist(new_conns):
        current = project_data.get()
        project_data.set(current.replace(isa_data=IsaData(
            elements=current.isa_data.elements, connections=new_conns)))
        event_bus.emit_isa_change()
        event_bus.emit_cld_update()

    def _rater_or_warn():
        try:
            rater = input.rater()
        except Exception:
            rater = None
        if not rater:
            ui.notification_show(t("rate.no_stakeholders"), type="warning", duration=3)
        return rater

    @reactive.effect
    @reactive.event(input.save_rating)
    def _save():
        rater = _rater_or_warn()
        if not rater:
            return
        idx, conn = _selected()
        if conn is None:
            ui.notification_show(t("rate.select_connection"), type="warning", duration=3)
            return
        sign = read_sign(input.ed_polarity())
        if sign is None:
            ui.notification_show(t("polarity.rating_needs_sign"), type="warning", duration=5)
            return
        rating = Rating(rater_id=rater,
                        strength=input.ed_strength() or "medium",
                        confidence=(
                            3
                            if input.ed_confidence() in (None, "")
                            else int(input.ed_confidence())
                        ),
                        polarity=sign,
                        delay=input.ed_delay() or "immediate")
        conns = list(project_data.get().isa_data.connections)
        conns[idx] = network.upsert_rating(conn, rating)
        _persist(conns)
        ui.notification_show(t("rate.saved"), type="message", duration=2)

    @reactive.effect
    @reactive.event(input.remove_rating)
    def _remove():
        rater = _rater_or_warn()
        if not rater:
            return
        idx, conn = _selected()
        if conn is None:
            ui.notification_show(t("rate.select_connection"), type="warning", duration=3)
            return
        if not any(r.rater_id == rater for r in conn.ratings):
            ui.notification_show(t("rate.nothing_to_remove"), type="warning", duration=3)
            return
        conns = list(project_data.get().isa_data.connections)
        conns[idx] = network.remove_rating(conn, rater)
        _persist(conns)
        ui.notification_show(t("rate.removed"), type="message", duration=2)
