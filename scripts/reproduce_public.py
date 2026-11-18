"""Check saved aggregate outputs and reproduce the exact figures used in the paper.

This is aggregate-output validation. Full event/transaction reconstruction
requires the separately preserved research archive.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from make_figures import plot_figures

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / 'results' / 'tables'


def reproduce(output):
    output = Path(output)
    (output / 'tables').mkdir(parents=True, exist_ok=True)
    results = pd.read_csv(TABLES / 'evaluation_results.csv')
    uncertainty = pd.read_csv(TABLES / 'evaluation_uncertainty.csv')
    candidates = pd.read_csv(TABLES / 'candidate_selection_audit.csv')
    sample = pd.read_csv(TABLES / 'sample_counts.csv')

    total = sample.loc[sample.Partition.eq('Total')].iloc[0]
    assert (total['Candidate parents'], total['Verified parents'], total.Dates) == (1271, 931, 150)
    assert len(results) == 4 and len(candidates) == 12
    assert not results.duplicated(['strategy', 'partition']).any()
    np.testing.assert_allclose(results.ROI, results.gross_pnl / results.principal, rtol=0, atol=1e-12)
    assert (results.signals == results.filled_proxy_contracts + results.skipped_missing_entry + results.cap_skips).all()

    primary = uncertainty[uncertainty.metric.eq('conditional_proxy_ROI') & uncertainty.block_calendar_days.eq(2)]
    assert len(primary) == 4
    assert (primary.lower_95 <= 0).all() and (primary.upper_95 >= 0).all()
    for row in results.itertuples():
        interval = primary[primary.partition.eq(row.partition) & primary.strategy.eq(row.strategy)].iloc[0]
        np.testing.assert_allclose(interval.estimate, row.ROI, rtol=0, atol=1e-12)

    eligible = candidates[candidates.support_gate_passed & candidates.economic_index.gt(0)]
    selected = eligible.sort_values(['economic_index', 'tie_order'], ascending=[False, True]).iloc[0].candidate_id
    saved_rule = json.loads((ROOT / 'results/provenance/H1_rule_freeze.json').read_text())
    assert selected == saved_rule['selected_candidate'] == 'H1_24h_all_below_10pct'

    cols = ['strategy', 'partition', 'signals', 'filled_proxy_contracts', 'principal', 'gross_pnl', 'ROI']
    results[cols].to_csv(output / 'tables/reproduced_evaluation.csv', index=False)
    figures = plot_figures(output / 'figures')
    print(f'Aggregate accounting and H1 selection checks passed; {len(figures)} paper figures generated.')
    print('These checks use aggregate inputs; historical fills and bootstrap samples were not reconstructed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'tmp/reproduced_results')
    reproduce(parser.parse_args().output)
