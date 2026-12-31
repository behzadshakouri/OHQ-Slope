"""Plot wetting-phase pressure-head RMSE vs. mesh density for the flume case.

Reads the verified mesh-refinement comparison (Table 1 in the manuscript;
Progress/03_Native_2D/OHQ_Mesh_and_Intake/README.md and
OHQ_First_Wetting_Drainage/README.md) and plots crest/toe RMSE against total
grid cells (columns x layers) on a log x-axis, so the nonmonotonic toe
behaviour is visible at a glance. Does not recompute or alter any value --
the four (mesh, crest RMSE, toe RMSE) rows are hardcoded from the two
already-verified primary sources (Cluster 7 of Manuscript_Claims_and_Evidence.md).
"""
import argparse
import textwrap
from pathlib import Path

# (label, columns, layers, crest wetting RMSE m, toe wetting RMSE m), 60 s max step.
# Full-precision values from OHQ_Fine_Mesh_Time_Control_2026-12-07/README.md's
# "Spatial context and interpretation" table; Table 1 in the manuscript rounds
# these to 3 decimals.
ROWS = [
    ('8 \u00d7 14', 8, 14, 0.135624, 0.197943),
    ('12 \u00d7 21', 12, 21, 0.130919, 0.130015),
    ('16 \u00d7 28', 16, 28, 0.103677, 0.121690),
    ('20 \u00d7 35', 20, 35, 0.092362, 0.085110),
]


def plot(out):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        'font.size': 10, 'axes.spines.top': False,
        'axes.spines.right': False, 'pdf.fonttype': 42,
    })
    cells = [cols * layers for _, cols, layers, _, _ in ROWS]
    crest = [c for *_, c, _ in ROWS]
    toe = [t for *_, _, t in ROWS]
    labels = [label for label, *_ in ROWS]

    fig, ax = plt.subplots(figsize=(6.6, 4.6), layout='constrained')
    fig.suptitle('Mesh-refinement sensitivity, wetting-phase RMSE vs. SEEP/W',
                 fontsize=13, fontweight='bold', x=.02, ha='left')
    ax.plot(cells, crest, 'o-', color='#08658e', lw=1.8, ms=6, label='Crest')
    ax.plot(cells, toe, 's-', color='#a76324', lw=1.8, ms=6, label='Toe')
    ax.set_xscale('log')
    ax.set_xticks(cells)
    ax.set_xticklabels(labels)
    ax.minorticks_off()
    ax.set(ylabel='Wetting-phase RMSE (m)',
           xlabel='Mesh (grid cells = columns \u00d7 layers, log-spaced)')
    ax.set_ylim(0, 0.22)
    ax.legend(frameon=False, loc='upper right')
    ax.text(0.02, 0.03,
            'RMSE against the archived solution decreases monotonically here at\n'
            'both probes, but the mesh changes staircase geometry as well as grid\n'
            'spacing, and the *mesh-to-mesh* difference (not plotted) grows from\n'
            '0.076 m (12\u00d721\u219216\u00d728) to 0.095 m (16\u00d728\u219220\u00d735) at the toe --\n'
            'spatial convergence is not established.',
            transform=ax.transAxes, fontsize=8.5, color='#444444', va='bottom')

    caption = textwrap.fill(
        'Source: Progress/03_Native_2D/OHQ_Mesh_and_Intake/README.md and '
        'OHQ_Fine_Mesh_Time_Control_2026-12-07/README.md (Table 1 in the '
        'manuscript). 60 s maximum time step on each mesh.', width=90)
    fig.text(0.02, -0.03, caption, fontsize=7.5, color='#666666', ha='left', va='top')

    fig.savefig(out, dpi=200, bbox_inches='tight')
    print('Wrote', out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    plot(args.out)


if __name__ == '__main__':
    main()
