"""Physical boundary residual registry: one qB per real boundary segment,
entered once into its owner cell's own storage-rate balance alongside
interior fluxes that cancel pairwise. Pure functions only; importing this
module runs no research fixture and writes no evidence file -- a driver
script does that, separately. Sign-corrected from the first draft (worker
Progress/234) after Codex's review (Progress/235_Codex_Boundary_Rate_Sign_Correction)
found boundary qB was being added while interior flux was subtracted,
the opposite physical sign under the same outward-positive convention."""
import math

SEALED_ROLES = {'inclined_base_sealed', 'right_sealed'}
SEEPAGE_ROLES = {'slope_seepage', 'left_truncated_seepage'}
CREST_ROLES = {'crest_rain_with_head_cap'}
ALL_ROLES = SEALED_ROLES | SEEPAGE_ROLES | CREST_ROLES


def build_registry(mesh):
    """One entry per physical boundary segment, keyed by its own stable
    boundary_id (= index into mesh['boundary_faces']). Sealed segments
    resolve to qB=0 immediately; everything else starts unresolved."""
    registry = {}
    for bid, bf in enumerate(mesh['boundary_faces']):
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
    cell_source = cell_source or {}
    dW = [0.0] * n_cells
    unresolved_cells = set()
    for i, j, q_dif in interior_q_dif_by_edge:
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
    rate = [None if i in unresolved_cells else dW[i] for i in range(n_cells)]
    return rate, unresolved_cells
