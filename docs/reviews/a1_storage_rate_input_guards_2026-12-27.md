# Storage-rate input validation

The rate assembler previously accepted a negative internal endpoint, which Python interpreted as the last cell; an infinite source returned an infinite rate, and a source keyed to an unknown cell was silently ignored. These concrete probes are preserved in research261.

Pure functions now reject invalid cell counts/endpoints/owners/source keys, nonfinite rates and accumulation overflow. The validated assembler optionally accepts canonical expected_interior_ids: a deleted face entry raises, while a present unresolved face continues to mask both cells as None. The guarded research driver supplies the canonical324IDset. Callers omitting that optional expected set cannot detect an entirely deleted trailing face from a registry alone.

45 targeted tests pass, including10 new regression controls. The bounded four-state/two-fit research driver reproduces251records exactly after validation. No material, flux, branch, tolerance or production engine change. Physicalcorner1/full232249 remain unresolved; this patch prevents invalid inputs from masquerading as numeric rates, not physical validation.
