# A1 spatial options after native derivative confirmation

The current tangent-corrected operator preserves constants, conserved water and
exact layer-compatible face fields. It fails the discrete maximum-principle
screen on all twelve mesh/fit combinations; the original finest/full operator
also has a positive mode confirmed by native Full derivatives. This is a spatial
method issue, not an unverified engine Jacobian or a time-step selection issue.

## What the completed evidence permits

| Option | Established benefit | Remaining failure | Decision |
|---|---|---|---|
| Current correction on original grids | Exact manufactured tensor/interface flux and conservation | All fail sign gate; finest/full has positive mode | Diagnostic baseline only |
| Current correction on conservative agglomeration | Preserves volumes/materials/boundaries; tested finest/full loses positive mode | All still fail sign gate; skew worsens | Keep as a comparison mesh, no forward promotion |
| Suppress tangent correction | Positive normal conductances give a conservative two-point graph | Frozen exact-field error reaches 1.991 m³/day | Do not adopt as a silent repair |
| Reduce time step or use complete water derivatives | Helps resolve/solve the selected semidiscrete equations | Cannot remove its positive continuous-time eigenvalue | Neither is a spatial repair |
| Further mesh changes or a consistent multipoint/nonlinear flux | Potential numerical-method work | No qualified implementation/evidence yet | Separate bounded design and verification required |

These decisions reuse N3b/N3c/N3d results. No new matrix suite, mesh sweep or
transient solve was run for this assessment. None of the options is being
claimed to reproduce the supplied FEM discretization exactly.

## Why a scalar two-point replacement cannot retain the face-field gate

For a face connecting centroids with resistance-coordinate displacement
`d=(delta_x,delta_r)`, take the exact field `H=a*x+b*r+c`.
The two-point flux `T*(H_s-H_e)` is `-T*(a*delta_x+b*delta_r)`.
The required physical normal flux is

`-area*Ks_base*(Ka*M*a*n_x+b*n_z)`.

Matching both independent coefficients for every `(a,b)` requires the vector
identity

`T*(delta_x,delta_r) = area*Ks_base*(Ka*M*n_x,n_z)`.

On a horizontal face, a nonzero `delta_x` contradicts this identity for positive
`T`; on a vertical face, a nonzero `delta_r` does likewise. Adjusting one scalar
normal conductance cannot fix centroid skew while retaining this exact-field
gate. The N3c uncorrected-flux error is the numerical counterpart of this fact.
This argument concerns a local scalar two-point replacement, not every possible
multipoint or nonlinear finite-volume method.

## Work that can proceed independently

Native layer-coordinate point-pressure reconstruction and separate source-style
clipping can be qualified without applying the unstable flow operator. Rainfall
source support, crest cap/ponding and one-way inclined seepage accounting can
also be tested on bounded controls. Keep these as component qualifications;
none removes the spatial gate on full-case histories or FS UQ.

The next spatial plan must state the numerical method or mesh change, retain
physical volumes/material interfaces/boundary loads, test conservation and the
chosen consistency criterion explicitly, and recheck spectrum and extrema
before any long native case. A diagnostic method change must not alter the
production app or engine pin automatically.

The [source-compatible P1 assessment](a1_elements.md) now passes source matrix
parity and energy/spectrum screens, but all six cases still fail the extremum
sign gate. It is a source-reproduction candidate rather than a validated repair;
triangle-centroid material-area errors are also retained explicitly.
