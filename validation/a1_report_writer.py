"""The public A1 narrative-report writer: binds a trusted archived-
workflow report to its verified inputs, then builds the Word document
from them -- never from loose, self-declared statistics.

This is deliberately a THIRD, separate module from its two halves:
validation.a1_report_context (provenance verification; its own
docstring says explicitly "No Word/... output... is invoked here") and
validation.a1_narrative_report (Word rendering from already-resolved/
supplied inputs; it has no notion of a "workflow report" at all). Each
keeps its own single responsibility; this module is only the glue.

Wired into a1_archived_workflow.build_and_save_report, the CLI, the
shared API and the portal (Codex's own 404/414 review's step 4,
closed): python-docx is now a lazily-probed optional dependency in
a1_report_lib.py (require_docx, mirroring case_report._load_openpyxl's
own pattern for openpyxl/xlsx), so importing this module -- and the
rest of its chain, up to backend.server -- never requires python-docx
to be installed; only actually calling write_public_report does.
"""
from validation.a1_narrative_report import build_report
from validation.a1_report_context import load_report_context


def write_public_report(report, output_dir, date=None):
    """Verify `report` (one already-completed a1_archived_workflow.
    run_workflow result) via load_report_context, then build the
    narrative Word report from its detached, verified fields alone.

    `pooled` is deliberately left for build_report's own default (a
    fresh pooled_rmse_statistics(history_rows) call) rather than
    derived from the verified hydrology_protocol's by_sensor values:
    that function's own docstring explicitly warns RMSE does not
    average linearly and must never be recomputed "from the by_sensor
    values" -- pooled_rmse_statistics has no seed/candidate to diverge
    over (a pure, deterministic aggregation of the SAME already-
    hash-verified history_rows load_report_context returned), so
    calling it is not the silent rescoring this project's protocols
    (which DO carry seed/config state) must never be subjected to.

    `source` is the verified run directory (context['run']), so the
    new report subdirectory is refused if it would overlap it, the
    same containment build_and_save_report already gives every other
    per-stage export.

    context['scientific_summary'] (captured by load_report_context
    since it was added, but never read by any writer until now) is
    passed straight through to build_report's own scientific_summary=
    parameter, which renders its already-computed bottom-line
    acceptance verdict as a frontmatter notice before the Abstract --
    Codex's own "root FAIL frontmatter" item. See that parameter's own
    docstring in a1_narrative_report.py.

    context['parameters'] (likewise captured but previously discarded
    here, leaving Table 2/Section 3.1 to build_report's own CALIBRATED_
    PARAMETERS constant) is now passed through too -- load_report_
    context has already independently verified this exact snapshot
    (hash, candidate_u, parameters_match), which is a stronger
    provenance basis than the constant's own history-identity check
    alone. Per Codex's 17:15 review.
    """
    context = load_report_context(report)
    return build_report(context['history_rows'], output_dir, source=context['run'], date=date,
                         protocol=context['hydrology_protocol'], fs_protocol=context['fs_protocol'],
                         scientific_summary=context['scientific_summary'], parameters=context['parameters'])
