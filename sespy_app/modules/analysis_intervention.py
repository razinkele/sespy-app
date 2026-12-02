"""Intervention Analysis — "what if we ablate node(s) X?" scenarios.

Mirrors `modules/analysis_intervention.R`. The user picks one or more
nodes to remove; the module shows the change in centrality (selected
metric) for every remaining node, sorted by delta. Nodes most affected
by the ablation are the ones structurally dependent on the removed
node(s) — useful counterpart to leverage analysis ("removing this
high-leverage node ripples through these other nodes").
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from typing import Any

from pyvis.network import Network
from pyvis.shiny import output_pyvis_network, render_pyvis_network
from sespy import bayes
from sespy import dynamics as dyn
from sespy import network as net_analysis
from sespy.constants import (
    DEFAULT_GROUP_COLOR,
    DEFAULT_GROUP_SHAPE,
    EDGE_COLORS,
    ELEMENT_COLORS,
    ELEMENT_SHAPES,
)
from sespy.data_structure import IsaData, Project
from sespy.input_utils import safe_float, safe_int
from shiny import Inputs, Outputs, Session, module, reactive, render, ui
from shiny.types import SilentException

from sespy_app.event_bus import EventBus
from sespy_app.i18n import Translator, t
from sespy_app.modules._propagation_view import (
    PRESETS,
    UNCERTAINTY_MAX_TOKENS,
    element_text,
    join_uncertainty,
    propagation_csv,
    propagation_rows,
    summary_lines,
    uncertainty_lines,
)

#: Sentinel for "task in flight" (BBN, signed propagation and its
#: uncertainty run). pgmpy 1.1 imports torch when installed: measured 35–65 s
#: on the FIRST import per server process; the propagation runs take seconds
#: (Report preset, 200 perturbed versions). All run off the event loop
#: (extended task + thread), never at module level
#: (tests/test_no_deprecations.py imports every module cold).
_COMPUTING = object()

#: Signed propagation: fixed arguments, not client-settable (as the path
#: robustness check in analysis_metrics). The fixed walk seed makes a run
#: reproducible; sources share the random stream, which narrows (but does not
#: remove) chance differences between them.
_PROP_SEED = 0
_UNC_N_RUNS = 200
_UNC_BASE = 0.5
_UNC_SEED = 0

#: Seconds the "Settings: Custom" note waits after a preset change, so the
#: preset's slider updates can make their browser round trip first.
_PRESET_GRACE_S = 1.0

#: Sign colours, shared by the table's Sign cell and the chart.
_SIGN_COLOURS = {"+": "#2e7d32", "-": "#c62828", "~": "#757575"}


def _walk_matches_preset(preset: str, walk: dict) -> bool:
    """True when the Advanced controls hold the chosen preset's values."""
    p = PRESETS.get(preset)
    if p is None:
        return False
    return (int(walk["n_steps"]) == p["n_steps"]
            and math.isclose(walk["decay"], p["decay"], abs_tol=1e-9)
            and math.isclose(walk["stop_prob"], p["stop_prob"], abs_tol=1e-9)
            and walk["transition"] == p["transition"])


def _empty_propagation(source: str, n_tokens: int, walk: dict) -> dict:
    """The library's empty shape (nothing moved), for a source the ablation
    removed: the panel then reads "nothing is reached" instead of waiting."""
    return {"rows": [], "source": source, "n_tokens": n_tokens,
            "seed": _PROP_SEED, "n_reached": 0, "n_default_strength": 0,
            "n_batches": 0, **walk,
            "mass": {"decayed": 0.0, "stopped": 0.0, "absorbed": 0.0,
                     "in_transit": 0.0}}


def _selected_ids(read) -> list[str]:
    """One multi-selectize read, coerced to a list of ids.

    Two shapes have to collapse to the empty list: Shiny hands back `None`
    (not `()`) while nothing is chosen, and reading an input that does not
    exist yet — the BBN pickers live in a `@render.ui` — raises. Three call
    sites used to repeat this; keep them on this one helper so a picker
    that starts returning something new is fixed in a single place.
    """
    try:
        v = read()
    except Exception:                    # noqa: BLE001 — input not registered yet
        v = None
    return list(v) if v else []


def _build_intervention_network(
    isa: IsaData,
    impact: dict[str, dict[str, float]],
    removed_ids: list[str],
) -> Network:
    """Pyvis network: removed nodes greyed out + dashed border;
    surviving nodes coloured by abs(delta) heatmap-style."""
    net = Network(
        height="500px",
        width="100%",
        directed=True,
        bgcolor="#ffffff",
        font_color="#2c3e50",
        cdn_resources="local",
    )
    net.set_options(
        '{"physics": {"enabled": true, "stabilization": {"iterations": 200}},'
        ' "interaction": {"hover": true, "tooltipDelay": 150}}'
    )

    if not isa.elements:
        return net

    # Heatmap range from max abs delta on surviving nodes
    deltas = [abs(d["delta"]) for d in impact.values()]
    max_delta = max(deltas) if deltas else 0.0

    for el in isa.elements:
        if el.id in removed_ids:
            net.add_node(
                el.id,
                label=el.label + " (ablated)",
                title=f"{el.type}: {el.label}\nRemoved in this scenario",
                color={"background": "#cccccc", "border": "#666",
                       "highlight": {"background": "#cccccc", "border": "#666"}},
                shape="dot",
                size=20,
                opacity=0.4,
                borderDashes=[6, 4],
                font={"size": 12, "color": "#666"},
            )
            continue
        info = impact.get(el.id, {"delta": 0.0})
        delta = info["delta"]
        # Surviving-node colouring: pull toward bio-cyan if positive delta
        # (gained influence), toward coral if negative.
        if max_delta > 0:
            ratio = abs(delta) / max_delta
        else:
            ratio = 0.0
        if delta > 0:
            tint = f"rgba(0, 212, 170, {0.15 + 0.6 * ratio:.2f})"
        elif delta < 0:
            tint = f"rgba(255, 107, 107, {0.15 + 0.6 * ratio:.2f})"
        else:
            tint = ELEMENT_COLORS.get(el.type, DEFAULT_GROUP_COLOR)
        net.add_node(
            el.id,
            label=el.label,
            title=(f"{el.type}: {el.label}\n"
                   f"before: {info['before']:.4f}\n"
                   f"after:  {info['after']:.4f}\n"
                   f"Δ:      {delta:+.4f}"),
            color=tint,
            shape=ELEMENT_SHAPES.get(el.type, DEFAULT_GROUP_SHAPE),
            size=int(22 + ratio * 28),
            font={"size": 14, "multi": "html"},
            widthConstraint={"maximum": 160},
        )

    for c in isa.connections:
        edge_opacity = (
            0.25 if c.source in removed_ids or c.target in removed_ids else 1.0
        )
        net.add_edge(
            c.source, c.target,
            label=c.polarity,
            color={
                "color": EDGE_COLORS["reinforcing" if c.polarity == "+" else "opposing"],
                "opacity": edge_opacity,
            },
            arrows="to",
            width=1.5,
            **net_analysis.delay_edge_kwargs(c),
        )
    return net


@module.ui
def analysis_intervention_ui() -> ui.Tag:
    return ui.card(
        ui.card_header(t("nav.intervention")),
        ui.layout_sidebar(
            ui.sidebar(
                ui.h5(t("intervention.scenario")),
                ui.p(
                    t("intervention.about_text"),
                    class_="text-muted",
                    style="font-size: 0.85rem;",
                ),
                ui.tags.hr(),
                ui.output_ui("ablate_picker"),
                ui.input_radio_buttons(
                    "metric",
                    t("metrics.metric"),
                    {k: k.title() for k in net_analysis.CENTRALITY_METRICS},
                    selected="pagerank",
                ),
                ui.tags.hr(),
                ui.input_action_button(
                    "reset", t("intervention.reset"),
                    class_="btn btn-sm btn-outline-secondary",
                ),
                ui.tags.hr(),
                ui.h5(t("propagation.title")),
                ui.output_ui("prop_controls"),
                ui.input_radio_buttons(
                    "prop_preset", t("propagation.preset"),
                    {k: t(f"propagation.preset_{k}") for k in PRESETS},
                    selected="interactive",
                ),
                # Outside the collapsed accordion: a hidden output is suspended.
                ui.output_ui("prop_preset_note"),
                ui.accordion(
                    ui.accordion_panel(
                        t("propagation.advanced"),
                        ui.input_slider("prop_steps", t("propagation.steps"),
                                        min=2, max=20, value=8, step=1),
                        ui.input_slider("prop_decay", t("propagation.decay"),
                                        min=0, max=1, value=0.8, step=0.05),
                        ui.input_slider("prop_stop", t("propagation.stop"),
                                        min=0, max=0.5, value=0.15, step=0.05),
                        ui.input_radio_buttons(
                            "prop_transition", t("propagation.transition"),
                            {"weighted": t("propagation.transition_weighted"),
                             "equal": t("propagation.transition_equal")},
                            selected="weighted",
                        ),
                        value="prop_advanced",
                    ),
                    id="prop_advanced_acc",
                    open=False,
                ),
                ui.input_action_button(
                    "prop_run", t("propagation.run"),
                    class_="btn btn-sm btn-outline-primary mt-2",
                ),
                ui.tags.hr(),
                ui.h5(t("bbn.title")),
                ui.p(t("bbn.about_text"), class_="text-muted", style="font-size: 0.8rem;"),
                ui.output_ui("bbn_controls"),
                ui.output_ui("bbn_evidence_controls"),
                ui.input_radio_buttons(
                    "bbn_direction", t("bbn.direction"),
                    {"forward": t("bbn.forward"), "diagnostic": t("bbn.diagnostic")},
                    selected="forward",
                ),
                ui.input_checkbox("bbn_posterior", t("bbn.posterior_links"), value=False),
                ui.input_action_button(
                    "run_bbn", t("bbn.run"),
                    class_="btn btn-sm btn-outline-primary",
                ),
                width=280,
            ),
            ui.div(
                ui.h4(t("intervention.most_affected")),
                ui.output_data_frame("impact_table"),
                ui.tags.hr(),
                ui.h4(t("intervention.network_with")),
                output_pyvis_network(
                    "intervention_network",
                    height="500px",
                    show_toolbar=False, show_search=False,
                    show_layout_switcher=False, show_export=False,
                    show_status=False,
                ),
                ui.tags.hr(),
                ui.h4(t("propagation.title")),
                ui.output_ui("prop_summary"),
                ui.output_plot("prop_chart", height="260px"),
                ui.tags.hr(),
                ui.h4(t("bbn.title")),
                ui.output_ui("bbn_summary"),
                ui.output_data_frame("bbn_table"),
                ui.h5(t("bbn.paths_title"), class_="mt-3"),
                ui.p(t("bbn.paths_legend"), class_="text-muted", style="font-size: 0.8rem;"),
                ui.output_data_frame("bbn_paths"),
            ),
        ),
        class_="sespy-card sespy-card-canvas",
        full_screen=True,
    )


@module.server
def analysis_intervention_server(
    input: Inputs,
    output: Outputs,
    session: Session,
    *,
    project_data: reactive.Value[Project],
    event_bus: EventBus,
    translator: Translator | None = None,
) -> None:

    @output
    @render.ui
    def ablate_picker():
        event_bus.isa_change.get()
        choices = {el.id: f"{el.id} · {el.label}"
                   for el in project_data.get().isa_data.elements}
        return ui.input_selectize(
            "ablate", t("intervention.remove_nodes"),
            choices=choices,
            multiple=True,
            options={"plugins": ["remove_button"]},
        )

    @reactive.effect
    @reactive.event(input.reset, ignore_init=True)
    def _reset():
        ui.update_selectize("ablate", selected=[])

    @reactive.calc
    def chosen_ids() -> list[str]:
        return _selected_ids(input.ablate)

    @reactive.calc
    def impact() -> dict[str, dict[str, float]]:
        event_bus.isa_change.get()
        ids = chosen_ids()
        if not ids:
            # Empty ablation: every node has zero delta — useful baseline.
            isa = project_data.get().isa_data
            scores = net_analysis.centrality_metrics(isa)[input.metric() or "pagerank"]
            return {nid: {"before": v, "after": v, "delta": 0.0}
                    for nid, v in scores.items()}
        return net_analysis.intervention_impact(
            project_data.get().isa_data,
            ids,
            metric=input.metric() or "pagerank",
        )

    @output
    @render.data_frame
    def impact_table():
        import pandas as pd

        rows = impact()
        if not rows:
            return pd.DataFrame(columns=["id", "label", "before", "after", "delta"])
        by_id = {el.id: el for el in project_data.get().isa_data.elements}
        data = sorted(
            rows.items(),
            key=lambda kv: abs(kv[1]["delta"]),
            reverse=True,
        )
        return pd.DataFrame([
            {
                "id": nid,
                "label": (by_id[nid].label if nid in by_id else nid),
                "type":  (by_id[nid].type  if nid in by_id else ""),
                "before": round(info["before"], 4),
                "after":  round(info["after"], 4),
                "delta":  round(info["delta"], 4),
            }
            for nid, info in data[:15]
        ])

    @output(id="intervention_network")
    @render_pyvis_network(
        height="500px",
        show_toolbar=False, show_search=False,
        show_layout_switcher=False, show_export=False, show_status=False,
    )
    def _network():
        return _build_intervention_network(
            project_data.get().isa_data, impact(), chosen_ids(),
        )

    @reactive.calc
    def diffusion_isa():
        """The model the signed propagation runs on (the name predates it):
        the elements picked for removal are taken out, so the table answers
        "what spreads from here if those were gone" (the old diffusion ran on
        the full model, so removing an element changed nothing; MosaicSES
        tester report, 23 Oct 2026)."""
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        ids = chosen_ids()
        return net_analysis.remove_nodes(isa, ids) if ids else isa

    # Signed propagation state. Each run has a generation cell (plain list,
    # NOT reactive, as _bbn_gen) read by its task before it starts a thread
    # and by its observer, so a result made stale by a later change is
    # dropped. Uncertainty belongs to the run it was computed for: clearing
    # the run clears it.
    _prop_result: reactive.Value[Any] = reactive.value(None)  # None | _COMPUTING | result | {"error"}
    # The arguments of the run behind _prop_result; the uncertainty run and
    # the computing line use these, never the current controls.
    _prop_args: reactive.Value[dict | None] = reactive.value(None)
    _prop_gen = [0]
    _unc_state: reactive.Value[Any] = reactive.value(None)    # None | _COMPUTING | result | {"error"}
    _unc_gen = [0]
    # Preset last seen by the note and when it changed (monotonic seconds).
    _note_preset: list[Any] = [None, -math.inf]

    def _clear_unc() -> None:
        _unc_gen[0] += 1           # any in-flight or queued run is now stale
        _unc_state.set(None)

    def _clear_prop() -> None:
        _prop_gen[0] += 1
        _prop_result.set(None)
        _prop_args.set(None)
        _clear_unc()

    def _read(read, default=None):
        try:
            v = read()
        except Exception:          # noqa: BLE001 — input not registered yet
            return default
        return default if v is None else v

    def _walk_settings() -> dict:
        # The Advanced controls, never PRESETS: an edit there takes effect.
        transition = _read(input.prop_transition, "weighted")
        return {
            "n_steps": safe_int(_read(input.prop_steps, 8), 8),
            "decay": safe_float(_read(input.prop_decay, 0.8), 0.8),
            "stop_prob": safe_float(_read(input.prop_stop, 0.15), 0.15),
            "transition": transition if transition in ("weighted", "equal") else "weighted",
        }

    def _preset() -> str:
        p = _read(input.prop_preset, "interactive")
        return p if p in PRESETS else "interactive"

    def _signed_propagation(isa, src, kw):
        """Worker-thread body. Looks the library function up at call time so
        tests can patch it."""
        return dyn.signed_propagation(isa, src, **kw)

    def _propagation_sensitivity(isa, src, kw):
        return dyn.propagation_sensitivity(isa, src, **kw)

    @reactive.extended_task
    async def _prop_task(isa, src, kw, gen):
        # Same contract as the path robustness check (analysis_metrics):
        # queued invocations run serially, and one made stale before it
        # starts must not start a thread (cancel() stops the asyncio task,
        # not the to_thread worker). Exceptions travel with their generation.
        if gen != _prop_gen[0]:
            return (gen, None)
        try:
            result = await asyncio.to_thread(_signed_propagation, isa, src, kw)
        except Exception as exc:        # noqa: BLE001 — reported by _prop_observe
            return (gen, exc)
        return (gen, result)

    @reactive.extended_task
    async def _unc_task(isa, src, kw, gen):
        if gen != _unc_gen[0]:
            return (gen, None)
        try:
            result = await asyncio.to_thread(_propagation_sensitivity, isa, src, kw)
        except Exception as exc:        # noqa: BLE001 — reported by _unc_observe
            return (gen, exc)
        return (gen, result)

    @output
    @render.ui
    def prop_controls():
        els = diffusion_isa().elements
        if not els:
            return ui.div()
        choices = {el.id: f"{el.id} · {el.label}" for el in els}
        # Keep the user's pick across re-renders (isolate so choosing a
        # source doesn't itself re-render this block), falling back when
        # the model no longer has that element.
        with reactive.isolate():
            current = _read(input.prop_source)
        return ui.input_select(
            "prop_source", t("propagation.source"), choices,
            selected=current if current in choices else els[0].id,
        )

    @reactive.effect
    @reactive.event(input.prop_preset, ignore_init=True)
    def _apply_preset():
        p = PRESETS.get(input.prop_preset())
        if p is None:
            return
        ui.update_slider("prop_steps", value=p["n_steps"])
        ui.update_slider("prop_decay", value=p["decay"])
        ui.update_slider("prop_stop", value=p["stop_prob"])
        ui.update_radio_buttons("prop_transition", selected=p["transition"])

    @output
    @render.ui
    def prop_preset_note():
        # "Custom" once the Advanced controls no longer hold the chosen
        # preset's values; the preset itself stays as chosen (its token
        # count still applies).
        preset = _preset()
        now = time.monotonic()
        if _note_preset[0] is not None and preset != _note_preset[0]:
            _note_preset[1] = now
        _note_preset[0] = preset
        if _walk_matches_preset(preset, _walk_settings()):
            return None
        wait = _PRESET_GRACE_S - (now - _note_preset[1])
        if wait > 0:               # the preset's slider updates are in flight
            reactive.invalidate_later(wait)
            return None
        return ui.p(f"{t('propagation.preset')}: {t('propagation.preset_custom')}",
                    class_="text-muted", style="font-size: 0.8rem; margin-top: -0.5rem;")

    # Invalidators outrank the run effects (priority 0): when a debounced
    # setting and a Run click land in one flush, the invalidation runs first
    # and the click then starts from the settled inputs.
    @reactive.effect(priority=10)
    def _reset_propagation():
        event_bus.isa_change.get()
        _clear_prop()              # an in-flight run for the old model is now stale

    @reactive.effect(priority=10)
    def _invalidate_propagation():
        # Changing the removal, the source or a setting invalidates a
        # previous run and its uncertainty: a table computed for another
        # intervention point must never be read as the current one's.
        chosen_ids()               # a different removal is a different model
        for read in (input.prop_source, input.prop_preset, input.prop_steps,
                     input.prop_decay, input.prop_stop, input.prop_transition):
            _read(read)
        _clear_prop()

    @reactive.effect
    @reactive.event(input.prop_run, ignore_init=True)
    def _run_propagation():
        _clear_prop()              # first: a click makes every earlier run stale
        gen = _prop_gen[0]
        src = _read(input.prop_source)
        if not src:
            return
        walk = _walk_settings()
        n_tokens = PRESETS[_preset()]["n_tokens"]
        _prop_args.set({"source": src, "n_tokens": n_tokens, **walk})
        isa = diffusion_isa()
        if src not in {el.id for el in isa.elements}:
            # The source itself was removed: nothing can spread from it.
            _prop_result.set(_empty_propagation(src, n_tokens, walk))
            return
        _prop_result.set(_COMPUTING)
        _prop_task(isa, src, {**walk, "n_tokens": n_tokens, "seed": _PROP_SEED}, gen)

    @reactive.effect
    def _prop_observe():
        # SilentException (not yet run / running) propagates as usual; the
        # task returns every Exception with its generation.
        gen, result = _prop_task.result()
        if gen != _prop_gen[0]:
            logging.getLogger(__name__).debug(
                "dropped a stale propagation result (generation %s, current %s)",
                gen, _prop_gen[0])
            return
        if isinstance(result, BaseException):
            logging.getLogger(__name__).error(
                "intervention propagation run failed", exc_info=result)
            _prop_result.set({"error": str(result) or type(result).__name__})
            return
        _prop_result.set(result)

    @reactive.effect
    @reactive.event(input.prop_unc_run, ignore_init=True)
    def _run_uncertainty():
        _clear_unc()               # first, before any early return
        gen = _unc_gen[0]
        r, args = _prop_result.get(), _prop_args.get()
        if (r is _COMPUTING or not isinstance(r, dict) or "error" in r
                or not r["rows"] or args is None):
            return
        kw = {
            "n_runs": _UNC_N_RUNS, "base": _UNC_BASE, "seed": _UNC_SEED,
            "n_steps": args["n_steps"], "decay": args["decay"],
            "stop_prob": args["stop_prob"], "transition": args["transition"],
            # The Report preset's token count applies to the table only.
            "n_tokens": min(args["n_tokens"], UNCERTAINTY_MAX_TOKENS),
        }
        _unc_state.set(_COMPUTING)
        _unc_task(diffusion_isa(), args["source"], kw, gen)

    @reactive.effect
    def _unc_observe():
        gen, result = _unc_task.result()
        if gen != _unc_gen[0]:
            logging.getLogger(__name__).debug(
                "dropped a stale uncertainty result (generation %s, current %s)",
                gen, _unc_gen[0])
            return
        if isinstance(result, BaseException):
            logging.getLogger(__name__).error(
                "intervention propagation uncertainty failed", exc_info=result)
            _unc_state.set({"error": str(result) or type(result).__name__})
            return
        _unc_state.set(result)

    def _sens_result():
        """The uncertainty result when one is shown, else None."""
        s = _unc_state.get()
        if s is None or s is _COMPUTING or "error" in s:
            return None
        return s

    @output
    @render.ui
    def prop_summary():
        isa = diffusion_isa()
        if len(isa.elements) < 2:
            return ui.p(t("metrics.gov_gap_none"), class_="text-muted")
        r = _prop_result.get()
        small = "font-size: 0.85rem;"
        if r is None:
            return ui.p(t("propagation.hint"), class_="text-muted", style=small)
        if r is _COMPUTING:        # must precede `"error" in r`: `in` on object() raises
            args = _prop_args.get() or {}
            return ui.p(t("propagation.computing", n=args.get("n_tokens", "")),
                        class_="text-muted", style=small)
        if "error" in r:
            return ui.div(t("propagation.error", error=r["error"]),
                          class_="alert alert-danger")
        if not r["rows"]:
            return ui.p(t("propagation.none"), class_="text-muted")

        s = _unc_state.get()
        sens = _sens_result()
        joined = join_uncertainty(r, sens, t) if sens is not None else None
        cols = ["col_element", "col_reach", "col_first", "col_pos", "col_neg",
                "col_net", "col_sign"]
        if joined is not None:
            cols += ["col_reached", "col_holds"]
        header = ui.tags.tr(*(ui.tags.th(t(f"propagation.{c}")) for c in cols))
        body = []
        for row in propagation_rows(r, t):
            cells = [
                ui.tags.td(row["element"]),
                ui.tags.td(row["reach"]),
                ui.tags.td(row["first"]),
                ui.tags.td(row["pos"]),
                ui.tags.td(row["neg"]),
                ui.tags.td(row["net"]),
                ui.tags.td(ui.tags.strong(row["sign"]),
                           style=f"color: {_SIGN_COLOURS.get(row['sign'], _SIGN_COLOURS['~'])};"),
            ]
            if joined is not None:
                reached, holds = joined[row["id"]]
                cells += [ui.tags.td(reached), ui.tags.td(holds)]
            body.append(ui.tags.tr(*cells))

        lines = summary_lines(r, t)
        parts = [
            ui.p(ui.tags.strong(lines[0])),
            *(ui.p(line, class_="mb-1", style=small) for line in lines[1:]),
            ui.tags.table(ui.tags.thead(header), ui.tags.tbody(*body),
                          class_="table table-sm"),
            ui.p(t("propagation.caption"), class_="text-muted", style=small),
        ]
        if sens is not None:
            parts += [ui.p(line, class_="text-muted", style=small)
                      for line in uncertainty_lines(sens, r["n_tokens"], t)]
        elif s is _COMPUTING:
            parts.append(ui.p(t("propagation.unc_computing", n=_UNC_N_RUNS),
                              class_="text-muted", style=small))
        elif isinstance(s, dict) and "error" in s:
            # No dedicated key (the library is released): the run error text.
            parts.append(ui.div(t("propagation.error", error=s["error"]),
                                class_="alert alert-danger"))
        parts.append(ui.div(
            ui.download_button("prop_csv", t("propagation.download"),
                               class_="btn-sm btn-outline-secondary"),
            ui.input_action_button("prop_unc_run", t("propagation.unc_run"),
                                   class_="btn-sm btn-outline-primary ms-2"),
        ))
        return ui.div(*parts)

    @render.download_button(filename="propagation.csv")
    def prop_csv():
        r = _prop_result.get()
        if r is _COMPUTING or not isinstance(r, dict) or "error" in r:
            r = {"rows": [], "source": ""}
        yield propagation_csv(r, _sens_result())

    @output
    @render.plot
    def prop_chart():
        import matplotlib.pyplot as plt

        r = _prop_result.get()
        # None, _COMPUTING and an error all draw the empty (idle) figure.
        rows = (r.get("rows", [])[:12]
                if isinstance(r, dict) and r is not _COMPUTING else [])
        fig, ax = plt.subplots(figsize=(8, 2.6))
        if rows:
            x = list(range(len(rows)))
            reach = [row["reach_probability"] for row in rows]
            pos_share = [row.get("positive_share") for row in rows]
            neg_share = [row.get("negative_share") for row in rows]
            # Reach split into its positive and negative parts by the mass
            # shares; a row with no mass (shares None) is one grey bar.
            pos = [rc * p if p is not None else 0.0 for rc, p in zip(reach, pos_share)]
            neg = [rc * n if n is not None else 0.0 for rc, n in zip(reach, neg_share)]
            grey = [rc if p is None else 0.0 for rc, p in zip(reach, pos_share)]
            ax.bar(x, pos, color=_SIGN_COLOURS["+"])
            ax.bar(x, neg, bottom=pos, color=_SIGN_COLOURS["-"])
            if any(grey):
                ax.bar(x, grey, color=_SIGN_COLOURS["~"])
            ax.set_xticks(x)
            ax.set_xticklabels([element_text(row) for row in rows],
                               rotation=30, ha="right", fontsize=8)
            ax.set_ylabel("reach")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        fig.tight_layout()
        return fig

    _bbn_result = reactive.value(None)     # None | _COMPUTING | {"error": key} | query dict
    _bbn_gen = [0]                          # plain cell, NOT reactive (avoids a self-loop)

    def _bbn_work(isa, src, tgt, direction, high, low, link_mode):
        """Runs in a worker thread: the lazy pgmpy import lives here. Order
        matters: the conflict check needs only path_set_dag, so a conflict
        is reported instantly even before the engine has ever been loaded.
        link_mode ("stored" | "posterior") reaches every model built for
        this query: the cut, the joint model and the per-route chains."""
        info = bayes.path_set_dag(isa, src, tgt, link_mode=link_mode)
        if not info["nodes"]:
            return {"error": "bbn.no_path"}
        preset = {src: 1} if direction == "forward" else {tgt: 1}
        merged = bayes.merge_evidence(preset, high, low, info["nodes"])
        if merged["conflicts"]:
            return {"error": "bbn.conflict", "ids": merged["conflicts"]}
        try:
            model = bayes.model_from_dag(info, link_mode=link_mode)
        except bayes.BayesUnavailable:
            return {"error": "bbn.unavailable"}
        r = bayes.query_path_bbn(model, info, merged["evidence"])
        r["ignored"] = merged["ignored"]
        r["focus"] = bayes.focus_node(src, tgt, merged["evidence"])
        r["paths"] = (bayes.attribute_paths(info, merged["evidence"], r["focus"], link_mode=link_mode)
                      if r["focus"] else [])
        r["source"], r["target"] = src, tgt
        r["link_mode"] = link_mode
        # Edges still IN the model; an edge removed by the cycle cut is not
        # counted here (the bbn.cut line reports those).
        r["rated"] = sum(1 for _, _, c in info["edges"] if c.ratings)
        r["total"] = len(info["edges"])
        return r

    @reactive.extended_task
    async def _bbn_task(isa, src, tgt, direction, high, low, link_mode, gen):
        return (gen, await asyncio.to_thread(_bbn_work, isa, src, tgt, direction,
                                             high, low, link_mode))

    @output
    @render.ui
    def bbn_controls():
        event_bus.isa_change.get()
        els = project_data.get().isa_data.elements
        if len(els) < 2:
            return ui.div()
        choices = {el.id: f"{el.id} · {el.label}" for el in els}
        with reactive.isolate():
            try:
                cur_s = input.bbn_source()
            except Exception:
                cur_s = None
            try:
                cur_t = input.bbn_target()
            except Exception:
                cur_t = None
        return ui.div(
            ui.input_select("bbn_source", t("bbn.source"), choices,
                            selected=cur_s if cur_s in choices else els[0].id),
            ui.input_select("bbn_target", t("bbn.target"), choices,
                            selected=cur_t if cur_t in choices else els[-1].id),
        )

    @output
    @render.ui
    def bbn_evidence_controls():
        # Reacts to the pair (NOT isolated): the picker choices are the
        # path-set nodes for the current source/target. bbn_controls stays
        # isolated because it renders the very selects read here.
        event_bus.isa_change.get()
        isa = project_data.get().isa_data
        try:
            src, tgt = input.bbn_source(), input.bbn_target()
        except Exception:
            return ui.div()
        if not src or not tgt:
            return ui.div()
        # Deliberately stored mode: the node set is mode-invariant and this
        # runs in a render, so keep scipy off the UI thread.
        info = bayes.path_set_dag(isa, src, tgt)     # networkx only, ≤3 ms on shipped projects
        if not info["nodes"]:
            return ui.p(t("bbn.no_path"), class_="text-muted", style="font-size: 0.8rem;")
        by_id = {el.id: el.label for el in isa.elements}
        choices = {n: f"{n} · {by_id.get(n, n)}" for n in info["nodes"] if n not in (src, tgt)}
        with reactive.isolate():
            def _prev(read):      # keep only picks that survive the new choice set
                return [x for x in _selected_ids(read) if x in choices]
            prev_hi, prev_lo = _prev(input.bbn_high), _prev(input.bbn_low)
        return ui.div(
            ui.input_selectize("bbn_high", t("bbn.also_high"), choices,
                               multiple=True, selected=prev_hi),
            ui.input_selectize("bbn_low", t("bbn.also_low"), choices,
                               multiple=True, selected=prev_lo),
        )

    @reactive.effect
    def _invalidate_bbn():
        # Any feeding input change clears the previous result (same rule as
        # diffusion): a table computed for another pair must never be read
        # as the current one's.
        event_bus.isa_change.get()
        for read in (input.bbn_source, input.bbn_target, input.bbn_direction,
                     input.bbn_high, input.bbn_low, input.bbn_posterior):
            try:
                read()
            except Exception:
                pass
        _bbn_gen[0] += 1          # an in-flight result for the old inputs is now stale
        _bbn_result.set(None)

    @reactive.effect
    @reactive.event(input.run_bbn, ignore_init=True)
    def _run_bbn():
        try:
            src, tgt = input.bbn_source(), input.bbn_target()
        except Exception:
            return
        if not src or not tgt:
            return

        high, low = _selected_ids(input.bbn_high), _selected_ids(input.bbn_low)
        _bbn_gen[0] += 1
        _bbn_result.set(_COMPUTING)
        link_mode = "posterior" if input.bbn_posterior() else "stored"
        _bbn_task(project_data.get().isa_data, src, tgt, input.bbn_direction(),
                  high, low, link_mode, _bbn_gen[0])

    @reactive.effect
    def _bbn_observe():
        try:
            gen, r = _bbn_task.result()
        except SilentException:
            raise
        except Exception:                       # noqa: BLE001 — real task error: clear, don't crash
            logging.getLogger(__name__).exception("intervention bbn task failed")
            _bbn_result.set(None)
            return
        if gen != _bbn_gen[0]:
            return
        _bbn_result.set(r)

    @output
    @render.ui
    def bbn_summary():
        r = _bbn_result.get()
        if r is None:
            return ui.p(t("bbn.hint"), class_="text-muted", style="font-size: 0.85rem;")
        if r is _COMPUTING:       # must precede `"error" in r`: `in` on object() raises TypeError
            return ui.p(t("bbn.computing"), class_="text-muted", style="font-size: 0.85rem;")
        if "error" in r:
            cls = "text-danger" if r["error"] == "bbn.conflict" else "text-muted"
            # str.format ignores unused kwargs, so `ids` is safe on every key
            return ui.p(t(r["error"], ids=", ".join(r.get("ids", []))), class_=cls)
        by_id = {el.id: el.label for el in project_data.get().isa_data.elements}
        lines = [ui.p(ui.tags.strong(t(
            "bbn.summary", n=r["n_paths"], source=r["source"], target=r["target"],
            trunc=t("bbn.truncated") if r["truncated"] else "")))]
        # "D001 · Tourism demand high" — the same `id · label` shape the
        # pickers and the target line use, so the three agree on screen.
        items = ", ".join(f"{k} · {by_id.get(k, k)} "
                          f"{t('bbn.high') if v == 1 else t('bbn.low')}"
                          for k, v in sorted(r["evidence"].items()))
        lines.append(ui.p(t("bbn.evidence", items=items), style="font-size: 0.85rem;"))
        if r.get("link_mode") == "posterior":
            lines.append(ui.p(t("bbn.posterior_line", rated=r["rated"], total=r["total"]),
                              class_="text-muted", style="font-size: 0.85rem;"))
        focus = r.get("focus")
        if focus is not None:      # focus_node returns an id or None, never ""
            row = next(x for x in r["rows"] if x["id"] == focus)
            lines.append(ui.p(t("bbn.target_line", id=focus, label=by_id.get(focus, focus),
                                base=f"{row['baseline']:.2f}", post=f"{row['p_high']:.2f}",
                                delta=f"{row['delta']:+.2f}")))
        if r.get("ignored"):
            lines.append(ui.p(t("bbn.ignored", ids=", ".join(r["ignored"])),
                              class_="text-muted", style="font-size: 0.85rem;"))
        if r["cut_edges"]:
            lines.append(ui.p(t("bbn.cut", n=len(r["cut_edges"]),
                                edges=", ".join(f"{u}→{v}" for u, v in r["cut_edges"])),
                              class_="text-warning", style="font-size: 0.85rem;"))
        return ui.div(*lines)

    @output
    @render.data_frame
    def bbn_table():
        import pandas as pd

        r = _bbn_result.get()
        cols = ["id", "label", "type", "baseline", "posterior", "delta"]
        if not isinstance(r, dict) or "error" in r:     # None, _COMPUTING, or an error
            return pd.DataFrame(columns=cols)
        by_id = {el.id: el for el in project_data.get().isa_data.elements}
        return pd.DataFrame([{
            "id": x["id"],
            "label": by_id[x["id"]].label if x["id"] in by_id else x["id"],
            "type": by_id[x["id"]].type if x["id"] in by_id else "",
            "baseline": round(x["baseline"], 3),
            "posterior": round(x["p_high"], 3),
            "delta": round(x["delta"], 3),
        } for x in r["rows"]], columns=cols)

    @output
    @render.data_frame
    def bbn_paths():
        import pandas as pd

        r = _bbn_result.get()
        cols = ["path", "length", "polarity", "baseline", "posterior", "delta"]
        if not isinstance(r, dict) or "error" in r:     # None, _COMPUTING, or an error
            return pd.DataFrame(columns=cols)
        by_id = {el.id: el.label for el in project_data.get().isa_data.elements}
        df = pd.DataFrame([{
            "path": " → ".join(by_id.get(n, n) for n in x["path"]),
            "length": x["length"],
            "polarity": x["polarity"],
            "baseline": round(x["baseline"], 3),
            "posterior": round(x["p_high"], 3),
            "delta": round(x["delta"], 3),
        } for x in r.get("paths", [])], columns=cols)
        # Col 0 holds a label chain and needs room or it wraps to ~10 lines.
        # The three numeric headers used to read "solo baseline"/"solo
        # posterior"/"solo delta", which pushed the table to 653px inside a
        # 622px scroll container: it scrolled, but the last column sat past
        # the edge and was cut in the manual capture. Dropping the prefix is
        # what buys the width back, and it costs nothing: the heading above
        # reads "Effect per route", and the legend under it is the text that
        # actually warns these values do not add up to the joint change.
        return render.DataGrid(df, styles=[{"cols": [0], "style": {"min-width": "14rem"}}])
