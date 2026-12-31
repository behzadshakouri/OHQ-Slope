"""Plot the native C01 fixed-12 Bishop FS replay against the archived FS.

Reads the verified fs_comparison.csv from the fixed-12 C01 control
(Progress/04_Stability_comparisons/Milad_C01_Fixed12_Verification_2026-12-08/)
and plots native vs. replayed FS across all 25 states, with the absolute
difference on a secondary axis. Does not recompute or alter any value.
"""
import argparse
import csv
import textwrap
from pathlib import Path


def load(csv_path):
    with open(csv_path, newline='') as handle:
        rows = list(csv.DictReader(handle))
    return rows


def plot(rows, out):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        'font.size': 10, 'axes.spines.top': False,
        'axes.spines.right': False, 'pdf.fonttype': 42,
    })
    time_min = [float(r['time_min']) for r in rows]
    native = [float(r['native_fs']) for r in rows]
    replayed = [float(r['replayed_fs']) for r in rows]
    diff = [float(r['difference']) for r in rows]

    fig, (ax_fs, ax_diff) = plt.subplots(
        2, 1, figsize=(7.2, 6.0), layout='constrained',
        gridspec_kw={'height_ratios': [2.2, 1]}, sharex=True)
    fig.suptitle('Native C01 fixed-12 kN/m\u00b3 Bishop FS replay', fontsize=14,
                 fontweight='bold', x=.02, ha='left')

    ax_fs.plot(time_min, native, 'k.--', lw=1.1, ms=5, label='Archived native FS')
    ax_fs.plot(time_min, replayed, '-', color='#08658e', lw=1.8,
               label='Same-input independent replay')
    ax_fs.set_ylabel('Factor of safety')
    ax_fs.legend(loc='center right', frameon=False)
    ax_fs.set_title(
        'Simplified Bishop, 1,500 slices \u00d7 25 states; FS \u2248 10.66, far from FS = 1',
        fontsize=9.5, color='#444444', loc='left')

    ax_diff.plot(time_min, diff, '-', color='#a76324', lw=1.6)
    ax_diff.axhline(0.000606129751, color='#a76324', ls=':', lw=1,
                     label='Maximum absolute difference, all states\n(0.000606129751)')
    ax_diff.set(xlabel='Elapsed time (min)', ylabel='|Replay \u2212 native| FS')
    ax_diff.legend(loc='center right', frameon=False, fontsize=8.5)
    ax_diff.ticklabel_format(axis='y', style='sci', scilimits=(0, 0))

    caption = textwrap.fill(
        'Source: Progress/04_Stability_comparisons/Milad_C01_Fixed12_'
        'Verification_2026-12-08/fs_comparison.csv. Numerical reproduction '
        'check only -- same geometry, weights and pressures as the archive; '
        'does not establish a physical failure probability.', width=78)
    fig.text(0.02, -0.02, caption, fontsize=7.5, color='#666666', ha='left', va='top')

    fig.savefig(out, dpi=200, bbox_inches='tight')
    print('Wrote', out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv_path', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    plot(load(args.csv_path), args.out)


if __name__ == '__main__':
    main()
