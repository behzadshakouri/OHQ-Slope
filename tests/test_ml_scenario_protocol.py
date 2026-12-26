import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import validation.ml_scenario_protocol as protocol
from validation.ml_scenario_protocol import (
    build_scenario_set, assert_frozen_protocol_unchanged,
    assert_configuration_matches_frozen_manifest,
    assert_canonical_design_unchanged, assert_is_canonical_study_design,
    export_canonical_design, PARAMETER_RANGES, PARAMETER_ORDER)


class ScenarioProtocolTests(unittest.TestCase):
    def test_same_seed_reproduces_the_same_scenario_set(self):
        a = build_scenario_set(n_scenarios=50, seed=1)
        b = build_scenario_set(n_scenarios=50, seed=1)
        self.assertTrue(np.array_equal(a.params, b.params))
        self.assertTrue(assert_frozen_protocol_unchanged(a))

    def test_different_seed_gives_different_params(self):
        a = build_scenario_set(n_scenarios=50, seed=1)
        b = build_scenario_set(n_scenarios=50, seed=2)
        self.assertFalse(np.array_equal(a.params, b.params))

    def test_splits_partition_every_scenario_exactly_once(self):
        s = build_scenario_set(n_scenarios=80, seed=3)
        counts = {k: int((s.split == k).sum()) for k in ('train', 'calibration', 'test')}
        self.assertEqual(sum(counts.values()), 80)
        self.assertEqual(counts['train'], 40)
        self.assertEqual(counts['calibration'], 20)
        self.assertEqual(counts['test'], 20)

    def test_params_stay_within_declared_ranges(self):
        s = build_scenario_set(n_scenarios=300, seed=4)
        for j, key in enumerate(PARAMETER_ORDER):
            lo, hi = PARAMETER_RANGES[key]
            self.assertGreaterEqual(s.params[:, j].min(), lo)
            self.assertLessEqual(s.params[:, j].max(), hi)

    def test_tampered_scenario_set_is_rejected(self):
        s = build_scenario_set(n_scenarios=20, seed=5)
        s.params[0, 0] += 1.0
        with self.assertRaises(AssertionError):
            assert_frozen_protocol_unchanged(s)

    def test_split_membership_swap_is_rejected_even_though_counts_match(self):
        # Codex phase113 review: swapping one 'train' and one 'calibration'
        # label preserves every category count, so a counts-only check
        # passes it undetected. Membership must be compared directly.
        s = build_scenario_set(n_scenarios=40, seed=17)
        i = np.flatnonzero(s.split == 'train')[0]
        j = np.flatnonzero(s.split == 'calibration')[0]
        original = s.split.copy()
        s.split[i], s.split[j] = s.split[j], s.split[i]
        self.assertFalse(np.array_equal(s.split, original))  # the swap did something
        with self.assertRaises(AssertionError):
            assert_frozen_protocol_unchanged(s)

    def test_configuration_matches_the_persisted_frozen_manifest(self):
        self.assertTrue(assert_configuration_matches_frozen_manifest())

    def test_silently_edited_configuration_is_rejected_even_though_regeneration_agrees_with_itself(self):
        # Codex follow-up review (Progress/116_Codex_ML_Correction_Review_2026-12-26):
        # mutating PARAMETER_RANGES and then building a new scenario set
        # under the mutated config previously passed
        # assert_frozen_protocol_unchanged, because the "fresh" regeneration
        # inside that check uses the same (already-mutated) live config and
        # so trivially agrees with the set being checked. The persisted
        # manifest comparison must catch this even though scenario-level
        # regeneration cannot.
        original = protocol.PARAMETER_RANGES['ksat_m_day']
        protocol.PARAMETER_RANGES['ksat_m_day'] = (original[0], original[1] + 0.1)
        try:
            new = protocol.build_scenario_set(n_scenarios=40, seed=17)
            with self.assertRaises(AssertionError):
                assert_frozen_protocol_unchanged(new)
            with self.assertRaises(AssertionError):
                assert_configuration_matches_frozen_manifest()
        finally:
            protocol.PARAMETER_RANGES['ksat_m_day'] = original
        # configuration restored: the normal case must pass again
        s = protocol.build_scenario_set(n_scenarios=40, seed=17)
        self.assertTrue(assert_frozen_protocol_unchanged(s))


class CanonicalStudyDesignTests(unittest.TestCase):
    """Codex review, Progress/117_Codex_PWP_v2_Review_2026-12-26: complete
    the phase116 task with a persisted, versioned export of the actual
    canonical design (not just abstract configuration), a strict verifier
    that rejects a non-canonical scenario_set outright, and roundtrip/
    drift tests -- distinct from the generic assert_frozen_protocol_unchanged
    helper, which deliberately accepts any self-consistent seed/size.
    """

    def test_the_persisted_canonical_design_matches_its_digest_and_live_regeneration(self):
        self.assertTrue(assert_canonical_design_unchanged())

    def test_canonical_scenario_set_passes_the_strict_canonical_check(self):
        canonical = build_scenario_set(n_scenarios=500, seed=20261226)
        self.assertTrue(assert_is_canonical_study_design(canonical))

    def test_noncanonical_seed_and_size_is_rejected_by_the_strict_canonical_check(self):
        # Codex's own probe: a 40-row, seed=17 design is internally
        # self-consistent (assert_frozen_protocol_unchanged rightly
        # accepts it) but must NOT be accepted as the canonical study.
        noncanonical = build_scenario_set(n_scenarios=40, seed=17)
        self.assertTrue(assert_frozen_protocol_unchanged(noncanonical))
        with self.assertRaises(AssertionError):
            assert_is_canonical_study_design(noncanonical)

    def test_export_canonical_design_roundtrips_through_csv_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'export.csv'
            digest = export_canonical_design(path=path, n_scenarios=60, seed=99)
            reread = protocol._read_canonical_csv(path)
            fresh = protocol._canonical_rows(build_scenario_set(n_scenarios=60, seed=99))
            self.assertEqual(reread, fresh)
            self.assertEqual(len(reread), 60)
            self.assertEqual(digest, protocol.hashlib.sha256(path.read_bytes()).hexdigest())

    def test_tampering_with_the_persisted_csv_is_rejected_by_digest(self):
        # Uses a throwaway manifest+CSV pair, never the real project files.
        # assert_configuration_matches_frozen_manifest always checks
        # against the live code's actual configuration (Codex review,
        # Progress/118_Codex_Canonical_Manifest_Review_2026-12-26: "Validate
        # the actual supplied configuration"), so a custom manifest can only
        # pass that layer by recording the real configuration -- this test
        # isolates the CSV-digest check, not the configuration check.
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / 'canonical.csv'
            manifest_path = Path(tmp) / 'manifest.json'
            digest = export_canonical_design(
                path=csv_path, n_scenarios=protocol.N_SCENARIOS, seed=protocol.SEED)
            manifest_path.write_text(protocol.json.dumps(dict(
                canonical_design_path=csv_path.name,
                canonical_design_sha256=digest,
                configuration=protocol._current_configuration(),
            )))
            self.assertTrue(assert_canonical_design_unchanged(manifest_path=manifest_path))
            text = csv_path.read_text()
            tampered = text.replace('train', 'calibration', 1)
            self.assertNotEqual(text, tampered)
            csv_path.write_text(tampered)
            with self.assertRaises(AssertionError):
                assert_canonical_design_unchanged(manifest_path=manifest_path)

    def test_custom_manifest_with_wrong_version_or_units_is_rejected_not_silently_passed(self):
        # Codex's exact phase118 probe: copy the real manifest+CSV, mutate
        # only protocol_version and one parameter's unit, and confirm this
        # is REJECTED -- an earlier version of assert_canonical_design_unchanged
        # validated the repository's default configuration instead of the
        # supplied manifest_path, so this wrongly passed.
        real_manifest = json.loads(protocol.FROZEN_MANIFEST_PATH.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            csv_name = real_manifest['canonical_design_path']
            (t / csv_name).write_bytes(protocol.CANONICAL_DESIGN_PATH.read_bytes())
            cfg = dict(real_manifest)
            cfg['configuration'] = dict(cfg['configuration'])
            cfg['configuration']['parameter_units'] = dict(cfg['configuration']['parameter_units'])
            cfg['configuration']['parameter_units']['ksat_m_day'] = 'incorrect unit'
            cfg['configuration']['protocol_version'] = 'incorrect-version'
            manifest_path = t / 'manifest.json'
            manifest_path.write_text(json.dumps(cfg))
            canonical = build_scenario_set(n_scenarios=500, seed=20261226)
            with self.assertRaises(AssertionError):
                assert_is_canonical_study_design(canonical, manifest_path=manifest_path)

    def test_export_refuses_to_silently_overwrite_a_different_existing_design(self):
        # Codex's exact phase118 probe: exporting a different design to an
        # existing path must not silently replace it.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'design.csv'
            original_digest = export_canonical_design(path=path, n_scenarios=25, seed=11)
            original_bytes = path.read_bytes()
            with self.assertRaises(FileExistsError):
                export_canonical_design(path=path, n_scenarios=40, seed=17)
            self.assertEqual(path.read_bytes(), original_bytes)  # refusal must not mutate the file
            # re-exporting the SAME design is a harmless, proven no-op
            same_digest = export_canonical_design(path=path, n_scenarios=25, seed=11)
            self.assertEqual(same_digest, original_digest)
            # an explicit overwrite=True still allows a genuine replacement
            new_digest = export_canonical_design(path=path, n_scenarios=40, seed=17, overwrite=True)
            self.assertNotEqual(new_digest, original_digest)
            self.assertEqual(len(protocol._read_canonical_csv(path)), 40)

    def test_silent_algorithm_change_is_rejected_even_with_configuration_unchanged(self):
        # A change to latin_hypercube itself, not to any configuration
        # constant, must still be caught -- this is the gap a live-
        # regeneration-vs-live-regeneration check alone cannot close.
        original = protocol.latin_hypercube

        def tweaked(n, d, rng):
            out = original(n, d, rng)
            out[0, 0] += 1e-6
            return out

        protocol.latin_hypercube = tweaked
        try:
            with self.assertRaises(AssertionError):
                assert_canonical_design_unchanged()
        finally:
            protocol.latin_hypercube = original
        self.assertTrue(assert_canonical_design_unchanged())


if __name__ == '__main__':
    unittest.main()
