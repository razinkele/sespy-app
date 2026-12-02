"""Report Export — generates an HTML or PDF report of the current project.

Sits at the end of the workflow stepper ("Report" stage). One panel,
two download buttons, an inline preview of what the report contains.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sespy.r_kb import Snapshot

from sespy.data_structure import Project
from sespy.report import regional_context_for, render_docx, render_html, render_pdf
from shiny import Inputs, Outputs, Session, module, reactive, render, ui

from sespy_app.event_bus import EventBus
from sespy_app.i18n import Translator
from sespy_app.kb_reads import add_reads

#: The reference files the Regional Context section is built from.
_REGIONAL_READS = frozenset({"ses_knowledge_db.json", "country_governance_db.json"})


@module.ui
def report_export_ui(translator: Translator | None = None) -> ui.Tag:
    label = (translator.t("modules.report_context.include_context")
             if translator else "Include Regional Context")
    return ui.card(
        ui.card_header("Export Report"),
        ui.div(
            ui.h4("Generate a project report"),
            ui.p(
                "Bundles the project's ISA data, feedback-loop classification, "
                "centrality rankings, and leverage points into one document. "
                "HTML opens directly in a browser; PDF is print-ready.",
                class_="text-muted",
            ),
            ui.input_checkbox("include_regional_context", label, value=True),
            ui.tags.div(
                ui.download_button(
                    "download_html",
                    ui.tags.span(
                        ui.tags.i(class_="fa fa-file-code", style="margin-right: 6px;"),
                        "Download HTML",
                    ),
                    class_="btn btn-primary",
                ),
                ui.download_button(
                    "download_pdf",
                    ui.tags.span(
                        ui.tags.i(class_="fa fa-file-pdf", style="margin-right: 6px;"),
                        "Download PDF",
                    ),
                    class_="btn btn-outline-primary",
                    style="margin-left: 12px;",
                ),
                ui.download_button(
                    "download_docx",
                    ui.tags.span(
                        ui.tags.i(class_="fa fa-file-word", style="margin-right: 6px;"),
                        "Download Word",
                    ),
                    class_="btn btn-outline-primary",
                    style="margin-left: 12px;",
                ),
                style="margin: 16px 0 24px 0;",
            ),
            ui.tags.hr(),
            ui.h5("Preview"),
            ui.output_ui("report_preview"),
            style="padding: 24px;",
        ),
        class_="sespy-card",
        full_screen=False,
    )


@module.server
def report_export_server(
    input: Inputs,
    output: Outputs,
    session: Session,
    *,
    project_data: reactive.Value[Project],
    event_bus: EventBus,
    translator: Translator | None = None,
    snapshot: Snapshot | None = None,
    reference_reads: reactive.Value[frozenset[str]] | None = None,
) -> None:
    # K1: `snapshot` / `reference_reads` are the session's reference data and
    # the files it read; both optional (MosaicSES mounts this module without
    # them). The Regional Context section needs a snapshot; its files are
    # recorded in `reference_reads` only when a section is actually generated.

    if translator is not None:
        # The panel UI is built once, in the startup language, before any
        # session picks its own; set the label from the session's language
        # and again on every switch (translator.t subscribes to it).
        @reactive.effect
        def _context_label():
            ui.update_checkbox("include_regional_context",
                               label=translator.t("modules.report_context.include_context"))

    def _regional_kwargs(proj: Project) -> dict:
        with reactive.isolate():
            wanted = bool(input.include_regional_context())
        if not wanted or regional_context_for(proj, snapshot) is None:
            return {"snapshot": snapshot, "include_regional_context": False}
        add_reads(reference_reads, _REGIONAL_READS)
        return {"snapshot": snapshot, "include_regional_context": True}

    def _stamp() -> str:
        return datetime.now().strftime("%Y%m%d-%H%M%S")

    @render.download_button(filename=lambda: f"sespy-report-{_stamp()}.html")
    def download_html():
        proj = project_data.get()
        yield render_html(proj, **_regional_kwargs(proj)).encode("utf-8")

    @render.download_button(filename=lambda: f"sespy-report-{_stamp()}.pdf")
    def download_pdf():
        proj = project_data.get()
        yield render_pdf(proj, **_regional_kwargs(proj))

    @render.download_button(filename=lambda: f"sespy-report-{_stamp()}.docx")
    def download_docx():
        proj = project_data.get()
        yield render_docx(proj, **_regional_kwargs(proj))

    @output
    @render.ui
    def report_preview():
        # Subscribe so the preview re-renders when the user edits the data
        event_bus.isa_change.get()
        proj = project_data.get()
        # Read the toggle reactively (not isolated), so it re-renders.
        input.include_regional_context()
        kwargs = _regional_kwargs(proj)
        return ui.div(
            ui.tags.iframe(
                # Inline-rendered HTML, no server round-trip — gives the
                # user a clear preview of exactly what they're about to
                # download.
                srcdoc=render_html(proj, **kwargs),
                style="width: 100%; height: 600px; border: 1px solid #e0e0e0; "
                      "border-radius: 8px; background: white;",
            ),
        )
