from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which('node'), 'Node required for archive renderer checks.')
class ArchiveRendererTests(unittest.TestCase):
    def test_legacy_history_and_undefined_supplement_render_without_losing_artifacts(self):
        frontend = Path(__file__).resolve().parents[1] / 'frontend/app.js'
        script = r'''
const fs = require('node:fs');
const assert = require('node:assert/strict');
class Element {
  constructor() { this.children = []; this.style = {}; this.hidden = false; this.textContent = ''; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
}
const elements = new Map();
const $ = id => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
const document = {createElement: () => new Element()};
const currentJob = 'a'.repeat(32);
const source = fs.readFileSync(process.argv[1], 'utf8');
eval(source.slice(source.indexOf('const ARCHIVE_STAGE_LABELS ='),
                  source.indexOf('function showResult(data)')) + '; globalThis.renderArchive = showArchiveResult;');
const legacy = {
  case_id: 'xu2022_a1_rainfall', run_backend: 'external_a1_fem', history_sha256: 'b'.repeat(64),
  scientific_summary: {
    all_stages_completed: true, all_known_source_criteria_pass: false,
    criteria_evaluated_count: 12, expected_criteria_count: 12,
    known_failing_source_criteria: ['fs_protocol.blind_20_26.passed'],
    undefined_source_criteria: [], coverage_gaps: [],
  },
  software_stage_status: {fs_protocol: {status: 'ok', error: null}},
};
renderArchive(legacy);
assert.equal($('archive-analytical').hidden, true);
assert.equal($('archive-downloads').children.length, 12);
assert.match($('archive-downloads').children[0].children[0].href, /aaaa.*\/archive\/summary$/);
const current = structuredClone(legacy);
current.scientific_summary.paper_analytical_0_26 = {
  enabled: true, passed: false, n: 91, max_rel_pct: 57.709283786893515,
  rmse: 0.48737052523884783, source_sha256: 'c'.repeat(64),
};
renderArchive(current);
assert.equal($('archive-analytical').hidden, false);
assert.match($('archive-analytical').textContent, /FAILS/);
assert.match($('archive-analytical').textContent, /57\.7%/);
assert.match($('archive-analytical').textContent, /0\.487/);
current.scientific_summary.paper_analytical_0_26.passed = null;
current.scientific_summary.paper_analytical_0_26.max_rel_pct = null;
current.scientific_summary.paper_analytical_0_26.rmse = null;
current.scientific_summary.paper_analytical_0_26.source_sha256 = null;
renderArchive(current);
assert.match($('archive-analytical').textContent, /UNDEFINED/);
assert.doesNotMatch($('archive-analytical').textContent, /PASSES|FAILS/);
assert.match($('archive-analytical').textContent, /undefined/);
assert.equal($('archive-downloads').children.length, 12);
renderArchive(legacy);
assert.equal($('archive-analytical').hidden, true);
assert.equal($('archive-analytical').textContent, '');
assert.equal($('archive-analytical').style.color, '');
assert.equal($('archive-downloads').children.length, 12);
'''
        result = subprocess.run(['node', '-e', script, str(frontend)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_artifact_availability_controls_links_without_hiding_legacy_jobs(self):
        """Codex 372 item 2, corrected by Codex's 378 review: a job this
        field predates (no archive_artifact_availability at all) renders the
        ORIGINAL six artifacts as a plain link/image, unchanged from before
        this field existed -- but the four NEWER artifacts (which that same
        job necessarily predates too, since they were added after this field
        was) render as "not available" rather than a link/image that would
        404 or show a broken image. Only an entry a REAL availability
        manifest marks available:false shows the "not available" text (with
        its reason, when one is given) for the original six; for the newer
        four, "not mentioned" and "marked false" both mean unavailable."""
        frontend = Path(__file__).resolve().parents[1] / 'frontend/app.js'
        script = r'''
const fs = require('node:fs');
const assert = require('node:assert/strict');
class Element {
  constructor() { this.children = []; this.style = {}; this.hidden = false; this.textContent = ''; this.className = ''; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
}
const elements = new Map();
const $ = id => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
const document = {createElement: () => new Element()};
const currentJob = 'a'.repeat(32);
const source = fs.readFileSync(process.argv[1], 'utf8');
eval(source.slice(source.indexOf('const ARCHIVE_STAGE_LABELS ='),
                  source.indexOf('function showResult(data)')) + '; globalThis.renderArchive = showArchiveResult;');
const base = {
  case_id: 'xu2022_a1_rainfall', run_backend: 'external_a1_fem', history_sha256: 'b'.repeat(64),
  scientific_summary: {
    all_stages_completed: true, all_known_source_criteria_pass: true,
    criteria_evaluated_count: 12, expected_criteria_count: 12,
    known_failing_source_criteria: [], undefined_source_criteria: [], coverage_gaps: [],
  },
  software_stage_status: {fs_protocol: {status: 'ok', error: null}},
};
// No availability field at all (a job this field predates): the original
// six entries render as plain links, same as before this field existed --
// but the six newer ones (which that job necessarily predates too) render
// as "not available", never a link to a PNG/docx that job's own export
// never wrote.
renderArchive(base);
assert.equal($('archive-downloads').children.length, 12);
// META order (fixed in app.js): 0 summary, 1 report, 2 pressure_plot,
// 3 fs_plot, 4 pressure_csv, 5 fs_csv -- the original six, legacy-safe --
// then 6 residual_normality_plot, 7 sensor_residuals_plot, 8 metrics_plot,
// 9 parity_plot, 10 workbook, 11 docx_report -- the six added once this
// field already existed (docx_report newest of all).
const children = $('archive-downloads').children;
for (let i = 0; i <= 5; i++) {
  assert.equal(children[i].children[0].href !== undefined, true, `expected a link at legacy index ${i}`);
}
for (let i = 6; i <= 11; i++) {
  assert.equal(children[i].children[0].href, undefined, `expected no link at new index ${i}`);
  assert.match(children[i].children[0].textContent, /not available/);
  assert.equal(children[i].children[0].className, 'archive-artifact-unavailable');
}
// A real manifest marking one entry unavailable, with a reason: that one
// entry shows the text (with the reason) instead of a link; every other
// entry (available: true, or simply not mentioned) still links normally.
const withAvailability = structuredClone(base);
withAvailability.archive_artifact_availability = {
  residual_normality_plot: {available: false, reason: 'scipy is not installed, or is ABI-incompatible with numpy, on this host'},
  sensor_residuals_plot: {available: true, reason: null},
  workbook: {available: true, reason: null},
  docx_report: {available: true, reason: null},
};
renderArchive(withAvailability);
const items = $('archive-downloads').children;
const unavailableLi = items[6];  // residual_normality_plot is META entry index 6.
assert.equal(unavailableLi.children[0].href, undefined);
assert.match(unavailableLi.children[0].textContent, /not available/);
assert.match(unavailableLi.children[0].textContent, /scipy is not installed/);
assert.equal(unavailableLi.children[0].className, 'archive-artifact-unavailable');
const availableLi = items[7];  // sensor_residuals_plot, explicitly available: true.
assert.match(availableLi.children[0].href, /sensor_residuals_plot$/);
const workbookLi = items[10];  // workbook, explicitly available: true.
assert.match(workbookLi.children[0].href, /\/archive\/workbook$/);
assert.equal(workbookLi.children[0].textContent, 'Source-comparison workbook (XLSX)');
const docxLi = items[11];  // docx_report, explicitly available: true.
assert.match(docxLi.children[0].href, /\/archive\/docx_report$/);
assert.equal(docxLi.children[0].textContent, 'Narrative report (DOCX)');
// An entry marked unavailable with NO reason still gets clear text, just
// without a parenthetical -- never a fabricated reason.
const noReason = structuredClone(base);
noReason.archive_artifact_availability = {metrics_plot: {available: false, reason: null}};
renderArchive(noReason);
const metricsEntry = $('archive-downloads').children[8];  // metrics_plot is index 8.
assert.equal(metricsEntry.children[0].href, undefined);
assert.match(metricsEntry.children[0].textContent, /not available/);
assert.doesNotMatch(metricsEntry.children[0].textContent, /\(null\)|\(undefined\)/);
'''
        result = subprocess.run(['node', '-e', script, str(frontend)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_overall_aggregate_line_is_explicit_and_only_shown_when_enabled(self):
        """Codex 358: the baseline-12 line must read as explicitly scoped,
        never an unqualified blanket claim, and a separate overall line must
        appear -- combining both halves -- exactly when a supplement is
        enabled, never otherwise (so the no-supplement case is unchanged)."""
        frontend = Path(__file__).resolve().parents[1] / 'frontend/app.js'
        script = r'''
const fs = require('node:fs');
const assert = require('node:assert/strict');
class Element {
  constructor() { this.children = []; this.style = {}; this.hidden = false; this.textContent = ''; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
}
const elements = new Map();
const $ = id => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
const document = {createElement: () => new Element()};
const currentJob = 'a'.repeat(32);
const source = fs.readFileSync(process.argv[1], 'utf8');
eval(source.slice(source.indexOf('const ARCHIVE_STAGE_LABELS ='),
                  source.indexOf('function showResult(data)')) + '; globalThis.renderArchive = showArchiveResult;');
const base = {
  case_id: 'xu2022_a1_rainfall', run_backend: 'external_a1_fem', history_sha256: 'b'.repeat(64),
  scientific_summary: {
    all_stages_completed: true, all_known_source_criteria_pass: true,
    criteria_evaluated_count: 12, expected_criteria_count: 12,
    known_failing_source_criteria: [], undefined_source_criteria: [], coverage_gaps: [],
  },
  software_stage_status: {fs_protocol: {status: 'ok', error: null}},
};
// No supplement configured: baseline line explicit, overall line unshown --
// pixel-identical behavior to before this field existed.
renderArchive(base);
assert.match($('archive-scientific').textContent, /All 12 baseline source criteria pass\./);
assert.equal($('archive-overall').hidden, true);
assert.equal($('archive-overall').textContent, '');
// Codex's named scenario: baseline 12/12 True, enabled supplement False --
// the overall line must appear and say FAILS, never an unqualified pass.
const failing = structuredClone(base);
failing.scientific_summary.paper_analytical_0_26 = {enabled: true, passed: false, n: 91,
  max_rel_pct: 57.7, rmse: 0.487, source_sha256: 'c'.repeat(64)};
failing.scientific_summary.overall_pass_including_enabled_supplement = false;
renderArchive(failing);
assert.equal($('archive-overall').hidden, false);
assert.match($('archive-overall').textContent, /FAILS/);
assert.doesNotMatch($('archive-overall').textContent, /PASSES/);
assert.equal($('archive-overall').style.color, '#a4482c');
// Enabled and passing: overall says PASSES, no failure color.
const passing = structuredClone(failing);
passing.scientific_summary.paper_analytical_0_26.passed = true;
passing.scientific_summary.overall_pass_including_enabled_supplement = true;
renderArchive(passing);
assert.match($('archive-overall').textContent, /PASSES/);
assert.equal($('archive-overall').style.color, '');
// Enabled but undefined (e.g. requested, stage failed): overall says
// UNDEFINED, never fabricating a pass or a fail.
const undefined_ = structuredClone(failing);
undefined_.scientific_summary.paper_analytical_0_26.passed = null;
undefined_.scientific_summary.overall_pass_including_enabled_supplement = null;
renderArchive(undefined_);
assert.match($('archive-overall').textContent, /UNDEFINED/);
assert.doesNotMatch($('archive-overall').textContent, /PASSES|FAILS/);
// Switching back to no supplement hides and clears it again.
renderArchive(base);
assert.equal($('archive-overall').hidden, true);
assert.equal($('archive-overall').textContent, '');
assert.equal($('archive-overall').style.color, '');
'''
        result = subprocess.run(['node', '-e', script, str(frontend)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
