"""Regenerate the paper figures from the frozen aggregate evaluation tables.

The input files are saved results, not transaction or market-data observations.
The script does not estimate confidence intervals or alter strategy outcomes.
"""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / 'results' / 'tables'


def records(filename):
    with (TABLES / filename).open(newline='', encoding='utf-8') as file:
        return list(csv.DictReader(file))


def plot_figures(output_dir):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results = records('evaluation_results.csv')
    uncertainty = records('evaluation_uncertainty.csv')

    for strategy, xlim, filename in (
        ('H1', (-8.5, 5), 'h1_returns'),
        ('H2', (-110, 125), 'h2_returns'),
    ):
        fig, ax = plt.subplots(figsize=(5.6, 2.35))
        for y, period in ((1, 'validation'), (0, 'replication')):
            row = next(r for r in results if r['strategy'] == strategy and r['partition'].endswith(period))
            interval = next(u for u in uncertainty
                            if u['strategy'] == strategy and u['partition'].endswith(period)
                            and u['metric'] == 'conditional_proxy_ROI' and u['block_calendar_days'] == '2')
            roi = 100 * float(row['ROI'])
            lower, upper = 100 * float(interval['lower_95']), 100 * float(interval['upper_95'])
            ax.plot([lower, upper], [y, y], color='#303030', lw=1.25)
            for cap in (lower, upper):
                ax.plot([cap, cap], [y - .07, y + .07], color='#303030', lw=1)
            ax.scatter(roi, y, color='#303030', s=27, zorder=5)
            ax.annotate(f'{roi:+.2f}%', (roi, y), xytext=(0, 10), textcoords='offset points', ha='center', fontsize=9)
        ax.axvline(0, lw=.8, ls='--', color='#777777')
        ax.set_xlim(*xlim)
        ax.set_ylim(-.55, 1.55)
        ax.set_yticks([1, 0], ['Validation', 'Replication'])
        ax.set_xlabel('Gross return on invested capital (%)', fontsize=9)
        ax.spines[['top', 'right', 'left']].set_visible(False)
        ax.tick_params(axis='both', length=0, labelsize=9)
        ax.grid(axis='x', alpha=.15)
        fig.tight_layout()
        fig.savefig(output_dir / f'{filename}.pdf', bbox_inches='tight')
        fig.savefig(output_dir / f'{filename}.png', dpi=170, bbox_inches='tight')
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.6, 2.05))
    for y, period in ((1, 'validation'), (0, 'replication')):
        row = next(r for r in results if r['strategy'] == 'H1' and r['partition'].endswith(period))
        signals, usable = int(row['signals']), int(row['filled_proxy_contracts'])
        ax.barh(y, usable, color='#606060', height=.36, label='Usable entry proxy' if y == 1 else None)
        ax.barh(y, signals - usable, left=usable, color='#d4d4d4', height=.36,
                label='Missing entry proxy' if y == 1 else None)
        ax.text(signals + 5, y, f'{usable}/{signals}', va='center', fontsize=9)
    ax.set_yticks([1, 0], ['Validation', 'Replication'])
    ax.set_xlim(0, 365)
    ax.set_xlabel('H1 signals', fontsize=9)
    ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.tick_params(axis='both', length=0, labelsize=9)
    ax.legend(frameon=False, ncol=2, loc='upper center', bbox_to_anchor=(.5, 1.27), fontsize=8)
    fig.tight_layout()
    fig.savefig(output_dir / 'h1_price_coverage.pdf', bbox_inches='tight')
    fig.savefig(output_dir / 'h1_price_coverage.png', dpi=170, bbox_inches='tight')
    plt.close(fig)
    return sorted(output_dir.glob('*.pdf'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'tmp/reproduced_results/figures')
    args = parser.parse_args()
    for path in plot_figures(args.output):
        print('Generated:', path.relative_to(ROOT))
