# Guarded A1 boundary wiring research driver

`scripts/research_a1_boundary_wiring.py` exposes read-only `evaluate(research_root)` and an explicit CLI writing only a NEW output directory. Importing it performs no research run, evidence write or stdout output. Existing output paths are rejected before evaluation. Results remain in the research folder, outside Git.

The driver reuses attributed preserved worker230 definitions through the accepted233source snapshot, proposed240fullprecision physical boundary coefficients, accepted243local-trace reference records and current pure boundary residual helpers. It requires these historical research artifacts and their original local project dependencies; it is not a standalone production solver. Those source definitions are AST-loaded without their original top-level writers. Refactoring geometry into a standalone library remains future work.

```sh
python3 scripts/research_a1_boundary_wiring.py --research-root "$RESEARCH_ROOT" --output-dir "$RESEARCH_ROOT/Progress/new_wiring_run"
```

This evaluates four synthetic states for the explicit canonical-support variant. Sealed local reconstruction is retained; nonsealed internal supports use the proposed canonical boundary head. Full unknown internal faces0/232/249 and incomplete cells0/1/127/136/137; split unknownface0 and incompletecells0/1. Physical boundary1remains unknown, global_completefalse. It retains182head/rate records,80physical boundary IDs and complete324internal face statuses. No unknown is defaulted0. Physical rain/cap/area/corner inputs come from registration and actual rainfall assignment.

Verified run reproduces Codex249JSONobjects exactly; import is inert and existing output rejection precedes evaluation. Initial wrapper test found and fixed a Path/string mismatch before this successful run. No native engine, transient solve or physical validation. Antisymmetry/raw reconstruction controls are implementation evidence only. Local-trace243reference and this canonical-support variant have different rate/mask behavior; neither inherits full-method qualification from conservation.
