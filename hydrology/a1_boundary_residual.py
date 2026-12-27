"""Physical boundary residual registry: one qB per real boundary segment,
entered once into its owner cell's own storage-rate balance alongside
interior fluxes that cancel pairwise. Pure functions only; importing this
module runs no research fixture and writes no evidence file -- a driver
script does that, separately. Sign-corrected from the first draft (worker
Progress/234) after Codex's review (Progress/235_Codex_Boundary_Rate_Sign_Correction)
found boundary qB was being added while interior flux was subtracted,
the opposite physical sign under the same outward-positive convention.

Also provides a validated interior-face registry (build_interior_registry/
supply_interior/assemble_storage_rate_validated), added per Codex's own
follow-up ask in that same review: an unresolved internal face (the full
fit's own 232/249) must invalidate its two touching cells' completeness,
not silently vanish from a sum that then looks complete. The original
assemble_storage_rate (raw, unchecked interior_q_dif_by_edge list) is
kept unchanged for its own existing callers/tests.

Also provides boundary_branch (Tick CR): the finite-branch seepage/crest
law -- free head vs. a role's own cap, switching active/inactive --
fixed for defensive-programming gaps by Codex's Progress/221 review
(Tick CE, Progress/222) and since copy-pasted verbatim into at least
three separate research scripts across ticks (Progress/222, 228, 241)
because it had no single reusable home. Promoted here unchanged from
Progress/222's own fix, so future ticks import it instead of
re-pasting it."""
import math
from numbers import Integral
from collections.abc import Mapping

SEALED_ROLES = {'inclined_base_sealed', 'right_sealed'}
SEEPAGE_ROLES = {'slope_seepage', 'left_truncated_seepage'}
CREST_ROLES = {'crest_rain_with_head_cap'}
ALL_ROLES = SEALED_ROLES | SEEPAGE_ROLES | CREST_ROLES


def _cell_id(value, n_cells=None, label='cell'):
    if isinstance(value, bool) or not isinstance(value, Integral) or value < 0:
        raise ValueError(f'{label} must be a nonnegative integer, got {value!r}')
    if n_cells is not None and value >= n_cells:
        raise ValueError(f'{label} {value!r} is outside 0..{n_cells - 1}')


def _finite(value, label):
    try:
        valid = math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        valid = False
    if not valid:
        raise ValueError(f'{label} must be finite, got {value!r}')


def _assembly_inputs(n_cells, boundary, sources):
    if isinstance(n_cells, bool) or not isinstance(n_cells, Integral) or n_cells <= 0:
        raise ValueError('n_cells must be a positive integer')
    if sources is None:
        sources = {}
    if not isinstance(sources, Mapping):
        raise ValueError('cell_source must be a mapping of cell IDs to finite rates')
    for cell, rate in sources.items():
        _cell_id(cell, n_cells, 'source cell')
        _finite(rate, f'source rate at cell {cell}')
    for bid, entry in boundary.items():
        _cell_id(entry['owner'], n_cells, f'boundary {bid} owner')
        if entry['resolved']:
            _finite(entry['qB'], f'boundary {bid} flux')
    return sources


def _internal_endpoints(cells, n_cells=None):
    if len(cells) != 2 or cells[0] == cells[1]:
        raise ValueError(f'Internal face needs two distinct cells, got {cells!r}')
    for cell in cells:
        _cell_id(cell, n_cells, 'internal face endpoint')


def build_registry(mesh):
    """One entry per physical boundary segment, keyed by its own stable
    boundary_id (= index into mesh['boundary_faces']). Sealed segments
    resolve to qB=0 immediately; everything else starts unresolved."""
    registry = {}
    for bid, bf in enumerate(mesh['boundary_faces']):
        _cell_id(bf['cell'], label=f'boundary {bid} owner')
        role = bf['role']
        if role not in ALL_ROLES:
            raise ValueError(f'boundary_id {bid}: unrecognized role {role!r}')
        registry[bid] = dict(boundary_id=bid, owner=bf['cell'], role=role,
                              length_m=bf['length_m'], endpoints_m=bf['endpoints_m'],
                              qB=0.0 if role in SEALED_ROLES else None,
                              resolved=role in SEALED_ROLES,
                              source='sealed-by-definition' if role in SEALED_ROLES else None)
    return registry


def supply(registry, bid, qB, source):
    """Explicitly supply a qB value for one boundary segment -- a labeled
    test fixture or a real computed value, never a silent reuse of an
    interior edge's own trace and never a default."""
    if bid not in registry:
        raise ValueError(f'boundary_id {bid} is not registered (valid range 0..{len(registry) - 1})')
    entry = registry[bid]
    if entry['role'] in SEALED_ROLES:
        raise ValueError(f'boundary_id {bid} is sealed; qB=0 by definition, not supplied')
    if entry['resolved']:
        raise ValueError(f"boundary_id {bid} already has a supplied value ({entry['qB']!r} from {entry['source']!r}) -- no silent overwrite/duplicate")
    if not math.isfinite(qB):
        raise ValueError(f'boundary_id {bid}: supplied qB is not finite: {qB!r}')
    entry['qB'] = qB
    entry['resolved'] = True
    entry['source'] = source


def assemble_storage_rate(n_cells, registry, interior_q_dif_by_edge, cell_source=None):
    """Per-cell storage rate dW_i/dt = -sum_interior_outward - sum_boundary_qB
    (qB positive outward from the owner cell, same convention as q_dif) +
    source_i. interior_q_dif_by_edge is a list of (i, j, q_dif) with the
    same sign convention balanced_flux uses (q_dif = flux from i to j): it
    is added to cell j and subtracted from cell i, so summing over all
    cells cancels every interior term identically (Progress/232's proof),
    while boundary terms never cancel (Progress/233/234's correction) --
    this is a storage RATE, not the matrix-assembly equation residual
    F_i = dW_i/dt + sum_interior + sum_boundary - source_i (future step,
    zero at a solution; kept a separate definition on purpose, per
    Codex's Progress/235 review). A cell owning any unresolved boundary
    segment gets rate=None (explicit unresolved), never a partial number
    that looks complete."""
    cell_source = _assembly_inputs(n_cells, registry, cell_source)
    dW = [0.0] * n_cells
    unresolved_cells = set()
    for i, j, q_dif in interior_q_dif_by_edge:
        _internal_endpoints((i, j), n_cells)
        _finite(q_dif, 'internal flux')
        dW[i] -= q_dif
        dW[j] += q_dif
    boundary_owner = {i: [] for i in range(n_cells)}
    for bid, entry in registry.items():
        boundary_owner[entry['owner']].append(bid)
    for i in range(n_cells):
        for bid in boundary_owner[i]:
            entry = registry[bid]
            if not entry['resolved']:
                unresolved_cells.add(i)
            else:
                dW[i] -= entry['qB']
        dW[i] += cell_source.get(i, 0.0)
    for i, value in enumerate(dW):
        _finite(value, f'accumulated storage rate at cell {i}')
    rate = [None if i in unresolved_cells else dW[i] for i in range(n_cells)]
    return rate, unresolved_cells


def build_interior_registry(faces):
    """One entry per internal face, keyed by its own stable face_id (=
    index into the mesh's own face list, e.g. basis['faces']). Every
    face starts unresolved -- unlike a boundary, no internal face is
    ever trivially known. Rejects a face with fewer than two distinct
    owner cells (a malformed/degenerate entry, not a real internal
    face)."""
    registry = {}
    for face_id, f in enumerate(faces):
        cells = tuple(f['cells'])
        _internal_endpoints(cells)
        registry[face_id] = dict(face_id=face_id, cells=cells, q_dif=None, resolved=False, source=None)
    return registry


def supply_interior(registry, face_id, q_dif, source):
    """Explicitly supply a q_dif value (flux from cells[0] to cells[1])
    for one internal face -- never a silent reuse or a default. Supplying
    the same physical face from its reversed pair is the same face_id,
    not a second entry, so there is no separate "equal and opposite"
    face to reconcile -- only one resolution is ever accepted per id."""
    if face_id not in registry:
        raise ValueError(f'face_id {face_id} is not registered (valid range 0..{len(registry) - 1})')
    entry = registry[face_id]
    if entry['resolved']:
        raise ValueError(f"face_id {face_id} already has a supplied value ({entry['q_dif']!r} from {entry['source']!r}) -- no silent overwrite/duplicate")
    if not math.isfinite(q_dif):
        raise ValueError(f'face_id {face_id}: supplied q_dif is not finite: {q_dif!r}')
    entry['q_dif'] = q_dif
    entry['resolved'] = True
    entry['source'] = source


def assemble_storage_rate_validated(n_cells, boundary_registry, interior_registry,
                                    cell_source=None, *, expected_interior_ids=None):
    """Like assemble_storage_rate, but interior fluxes come from a
    validated interior_registry (build_interior_registry/supply_interior)
    instead of a raw, unchecked list: a cell touching ANY unresolved
    internal face is marked unresolved exactly as a cell touching an
    unresolved boundary is -- a missing interior term must invalidate
    that cell's own completeness, never silently present a partial sum
    as if it were the real rate (Codex's Progress/235 follow-up ask,
    directly after the sign fix: the full fit's own faces 232/249, both
    touching cell 136, must propagate as unresolved, not as a number
    that happens to omit them). Pass expected_interior_ids from the
    canonical mesh to also detect registry entries that were deleted
    entirely; unresolved entries must remain present in the registry."""
    cell_source = _assembly_inputs(n_cells, boundary_registry, cell_source)
    if expected_interior_ids is not None:
        expected = set(expected_interior_ids)
        actual = set(interior_registry)
        if actual != expected:
            raise ValueError(f'Internal registry ID mismatch: missing={sorted(expected - actual)}, '
                             f'unexpected={sorted(actual - expected)}')
    dW = [0.0] * n_cells
    unresolved_cells = set()
    for face_id, entry in interior_registry.items():
        i, j = entry['cells']
        _internal_endpoints((i, j), n_cells)
        if not entry['resolved']:
            unresolved_cells.add(i)
            unresolved_cells.add(j)
        else:
            _finite(entry['q_dif'], f'internal face {face_id} flux')
            dW[i] -= entry['q_dif']
            dW[j] += entry['q_dif']
    boundary_owner = {i: [] for i in range(n_cells)}
    for bid, entry in boundary_registry.items():
        boundary_owner[entry['owner']].append(bid)
    for i in range(n_cells):
        for bid in boundary_owner[i]:
            entry = boundary_registry[bid]
            if not entry['resolved']:
                unresolved_cells.add(i)
            else:
                dW[i] -= entry['qB']
        dW[i] += cell_source.get(i, 0.0)
    for i, value in enumerate(dW):
        _finite(value, f'accumulated storage rate at cell {i}')
    rate = [None if i in unresolved_cells else dW[i] for i in range(n_cells)]
    return rate, unresolved_cells


def boundary_branch(HP, HQ, R, a_prime, b_prime, AB, cap):
    """The finite seepage/crest branch law: compare the unconstrained
    free head against the role's own cap (elevation for seepage, head
    cap for crest). Below cap: inactive, qB=-R (all of R infiltrates).
    At or above: active, HB clamped to cap, excess E=R+G*(B-cap)
    drains out, qB=E-R.

    R must be >=0 and every input/intermediate (G, B, free head, HB, E,
    qB) is checked finite immediately, raising ValueError rather than
    letting a silent inf/nan reach the caller -- Codex's Progress/221
    review of the first draft found finite inputs could still produce
    a non-finite output undetected. No caps or tolerance added beyond
    the role's own cap; every new check is a hard rejection."""
    for name, v in dict(HP=HP, HQ=HQ, R=R, a_prime=a_prime, b_prime=b_prime, AB=AB, cap=cap).items():
        if not math.isfinite(v):
            raise ValueError(f'{name} is not finite: {v!r}')
    if R < 0:
        raise ValueError(f'R (prescribed rain rate) must be nonnegative, got {R!r}')
    if AB <= 0:
        raise ValueError(f'face area AB must be positive, got {AB!r}')
    G = AB * b_prime
    if not (G > 0 and math.isfinite(G)):
        raise ValueError(f'conductance G=AB*b_prime must be positive and finite, got {G!r} (b_prime={b_prime!r})')
    delta = HP - HQ
    B = HP + (a_prime / b_prime) * delta
    if not math.isfinite(B):
        raise ValueError(f'B=HP+(a_prime/b_prime)*delta is not finite: {B!r}')
    free_head = B + R / G
    if not math.isfinite(free_head):
        raise ValueError(f'free head B+R/G is not finite: {free_head!r}')
    HB = min(free_head, cap)
    E = max(R + G * (B - cap), 0.0)
    qB = E - R
    for name, v in dict(HB=HB, E=E, qB=qB).items():
        if not math.isfinite(v):
            raise ValueError(f'output {name} is not finite: {v!r} (inputs HP={HP!r},HQ={HQ!r},R={R!r},'
                              f'a_prime={a_prime!r},b_prime={b_prime!r},AB={AB!r},cap={cap!r})')
    return dict(B=B, G=G, HB=HB, E=E, qB=qB)
