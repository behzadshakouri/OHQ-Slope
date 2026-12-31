"""Render the paper's workflow schematic (Manuscript_Figure_and_Table_Plan.md).

A static box-and-arrow diagram distinguishing what is actually complete
(native seepage solve, numerical controls, independent C01 replay) from what
is proposed only and has not been run (the ML surrogate / conformal-prediction
stage). No computation -- purely a diagram of already-documented pipeline
stages and their claim/evidence status from Manuscript_Claims_and_Evidence.md.
"""
import argparse
import textwrap
from pathlib import Path

DONE = '#08658e'      # completed, verified work
DATA = '#a76324'      # data-intake / experimental inputs
PROPOSED = '#b0373d'  # proposed only, not yet run
PROPOSED_FILL = '#fbeaea'
DONE_FILL = '#eaf3f6'
DATA_FILL = '#f7efe6'


def box(ax, xy, w, h, text, edge, fill, fontsize=9, style='round,pad=0.06,rounding_size=0.08'):
    import matplotlib.patches as mpatches

    x, y = xy
    patch = mpatches.FancyBboxPatch(
        (x, y), w, h, boxstyle=style, linewidth=1.6,
        edgecolor=edge, facecolor=fill)
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha='center', va='center',
            fontsize=fontsize, color='#222222', wrap=True)
    return x, y, w, h


def arrow(ax, p0, p1, color='#333333', style='-|>', lw=1.6, ls='-'):
    import matplotlib.patches as mpatches

    ax.add_patch(mpatches.FancyArrowPatch(
        p0, p1, arrowstyle=style, mutation_scale=14, linewidth=lw,
        color=color, linestyle=ls, shrinkA=2, shrinkB=2))


def plot(out):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    plt.rcParams.update({'font.size': 9, 'pdf.fonttype': 42})
    fig, ax = plt.subplots(figsize=(11, 6.4), layout='constrained')
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 6.4)
    ax.axis('off')
    fig.suptitle('OHQ-Slope workflow: verified stages vs. the proposed (not yet run) ML/CP stage',
                 fontsize=13.5, fontweight='bold', x=.01, ha='left')

    w, h = 2.35, 1.05

    b_archive = box(ax, (0.3, 4.9), w, h,
                     'Archived GeoStudio\nseepage solution\n(reproduction target)',
                     DONE, DONE_FILL)
    b_native = box(ax, (3.0, 4.9), w, h,
                    'Native OHQ transient\nseepage solve: staircase\nmesh, van Genuchten-\nMualem (Sec. 2.1)',
                    DONE, DONE_FILL)
    b_transfer = box(ax, (5.7, 4.9), w, h,
                      'Pressure transfer, 2 conventions:\n'
                      'inf.-slope: clipped u\u208a=9.81\u00b7max(h,0)\n'
                      'Bishop-family: signed u\u209b=9.807\u00b7h',
                      DONE, DONE_FILL, fontsize=7.6)
    b_stability = box(ax, (8.4, 4.9), w + 0.1, h,
                       'Stability calc:\ninfinite-slope FS(t) [u\u208a, no suction]\n'
                       'OR Bishop [u\u209b, own suction term]',
                       DONE, DONE_FILL, fontsize=8.1)

    arrow(ax, (b_archive[0] + w, b_archive[1] + h / 2), (b_native[0], b_native[1] + h / 2))
    arrow(ax, (b_native[0] + w, b_native[1] + h / 2), (b_transfer[0], b_transfer[1] + h / 2))
    arrow(ax, (b_transfer[0] + w, b_transfer[1] + h / 2), (b_stability[0], b_stability[1] + h / 2))

    b_controls = box(ax, (3.0, 3.0), w, h,
                      'Numerical controls:\nmesh / time / lateral-K /\ngeometry sensitivity screens\n(Clusters 2\u20134, 7)',
                      DONE, DONE_FILL, fontsize=8.3)
    b_c01 = box(ax, (8.4, 3.0), w + 0.1, h,
                 'Independent native C01\nBishop replay, fixed\n12 kN/m\u00b3, same-input\ncheck only (Cluster 1)',
                 DONE, DONE_FILL, fontsize=8.3)

    arrow(ax, (b_native[0] + w / 2, b_native[1]), (b_controls[0] + w / 2, b_controls[1] + h))
    arrow(ax, (b_stability[0] + (w + 0.1) / 2, b_stability[1]), (b_c01[0] + (w + 0.1) / 2, b_c01[1] + h))

    b_exp = box(ax, (0.3, 1.0), 4.6, h,
                 '245-pt PWP workbook + digitized PWP/VWC figures (Cluster 6);\n'
                 'sensor positions (Cluster 9); rainfall timing unresolved (Sec. 2.3)',
                 DATA, DATA_FILL, fontsize=8.3)
    b_ml = box(ax, (5.7, 1.0), 4.8, h,
                'PROPOSED, NOT RUN: quantile ML surrogate + scenario-wise\n'
                'conformal calibration \u2192 FS(t) prediction intervals (Sec. 2.4/3.6)',
                PROPOSED, PROPOSED_FILL, fontsize=8.6)

    arrow(ax, (b_exp[0] + 4.6, b_exp[1] + h / 2), (b_ml[0], b_ml[1] + h / 2),
          color=PROPOSED, ls=(0, (4, 3)))
    arrow(ax, (b_stability[0] + 1.0, b_stability[1]), (b_ml[0] + 4.8 - 1.0, b_ml[1] + h),
          color=PROPOSED, ls=(0, (4, 3)))
    ax.text(9.55, 2.35, 'target variable\n(not yet evaluated)', fontsize=7.3,
            color=PROPOSED, ha='left', va='center', style='italic')

    legend_y = 0.15
    for i, (color, fill, label) in enumerate([
            (DONE, DONE_FILL, 'Complete, verified (claims audit, 13/13 clusters)'),
            (DATA, DATA_FILL, 'Experimental-paper data intake (not a model result)'),
            (PROPOSED, PROPOSED_FILL, 'Proposed only -- no result exists yet')]):
        box(ax, (0.3 + i * 3.6, legend_y), 0.3, 0.3, '', color, fill, style='round,pad=0.015,rounding_size=0.04')
        ax.text(0.7 + i * 3.6, legend_y + 0.15, label, fontsize=7.8, va='center')

    caption = textwrap.fill(
        'Static pipeline diagram, not a new computation. Boxes and claim '
        'numbers reflect Manuscript_Claims_and_Evidence.md (13 clusters, '
        'work-order item 1) and Manuscript_Figure_and_Table_Plan.md.', width=110)
    fig.text(0.01, -0.03, caption, fontsize=7.3, color='#666666', ha='left', va='top')

    fig.savefig(out, dpi=200, bbox_inches='tight')
    print('Wrote', out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    plot(args.out)


if __name__ == '__main__':
    main()
