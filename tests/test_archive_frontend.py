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
assert.equal($('archive-downloads').children.length, 6);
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
assert.equal($('archive-downloads').children.length, 6);
renderArchive(legacy);
assert.equal($('archive-analytical').hidden, true);
assert.equal($('archive-analytical').textContent, '');
assert.equal($('archive-analytical').style.color, '');
assert.equal($('archive-downloads').children.length, 6);
'''
        result = subprocess.run(['node', '-e', script, str(frontend)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
