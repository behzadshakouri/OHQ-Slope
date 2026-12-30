"""The public A1 narrative-report writer: binds a trusted archived-
workflow report to its verified inputs, then builds the Word document
from them -- never from loose, self-declared statistics.

This is deliberately a THIRD, separate module from its two halves:
validation.a1_report_context (provenance verification; its own
docstring says explicitly "No Word/... output... is invoked here") and
validation.a1_narrative_report (Word rendering from already-resolved/
supplied inputs; it has no notion of a "workflow report" at all). Each
keeps its own single responsibility; this module is only the glue.

NOT YET wired into a1_archived_workflow.build_and_save_report, the
CLI, the shared API or the portal -- that is a separate, larger bounded
task (Codex's own 404/414 review's step 4), gated on a genuine
prerequisite this module does not resolve: a1_report_lib.py currently
imports python-docx eagerly, documented in its own docstring as safe
only because "nothing on backend.server's own import chain reaches
this module today." The moment write_public_report is imported from
a1_archived_workflow.py (which backend.server does import), that
assumption breaks, and python-docx must become a lazily-probed optional
dependency there first, exactly as openpyxl already is for the xlsx
export (case_report._load_openpyxl's own pattern) -- left for that
later tick, not attempted here.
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
    """
    context = load_report_context(report)
    return build_report(context['history_rows'], output_dir, source=context['run'], date=date,
                         protocol=context['hydrology_protocol'], fs_protocol=context['fs_protocol'])
