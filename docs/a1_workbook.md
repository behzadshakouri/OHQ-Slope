# A1 source-comparison workbook service

`validation.a1_workbook.write_validation_workbook(output, report)` writes one
`validation_data.xlsx` from an already-completed shared archived-workflow report.
The caller opts in to this optional `openpyxl` export. Importing the module needs
no spreadsheet package; a requested export fails explicitly if it is unavailable.

The workbook contains `Info`, `Parameters`, `Pressure_timeseries`,
`Pressure_statistics`, `Criterion_15pct`, `Onset_peak_final`, `FS_timeseries`,
`FS_statistics` and `Charts`. Four pressure charts and one FS chart are native
Excel scatter charts referencing numeric worksheet cells, with measured/reference,
full-fit and split-calibrated series. These are editable charts, not embedded PNGs.

The writer independently checks the current registered case/history identity,
requires the A1 quarter-hour grid, refuses overwrite or source/output overlap,
keeps numeric values numeric and escapes formula-like text metadata. Statistics,
confidence intervals, criterion failures, undefined-value reasons, onset values
and parameters come from the existing accepted reports. Pooled RMSE values are
aggregated from their existing per-sensor sample counts/RMSE and explicitly labelled
in kPa; the original source workbook's percentage-column ambiguity is not copied.
Parameter units follow the supplied `richards2d.py` documentation/equations.

If an analytical comparison is enabled, its original CSV is reread with the
reported expected digest and interpolated on the full workbook time grid using the
source's constant endpoint holding. This is a display/reference series; the
analytical scoring window remains 3.4–26 h and is recorded separately. The export
does not refit parameters, bootstrap statistics, run a solver or qualify physical
FS/UQ predictions. Raw signed pressure diagnostics remain separate from the
registered clipped-pressure comparison.

The complete workbook service and its cell/chart-range tests are available.
Wiring it behind the strict optional workflow flag, adding the fixed workbook
artifact/availability/UI download, and final CLI/API/browser verification are still
in progress. The existing standalone pressure/FS miniworkbook helpers are not the
complete nine-sheet export.
