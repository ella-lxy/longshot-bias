"""Recompute frozen evaluation from local derived observations, without overwrites.

This requires non-public archived inputs. It does not collect data, reselect H1,
change H2, or repeat external weather verification. Outputs go only under tmp/.
"""
from pathlib import Path
import shutil
import pandas as pd
import weather_frozen_evaluation_analysis_v1 as analysis
from weather_common import ROOT


def main():
    original = analysis.OUT
    required = [analysis.INPUT / 'verified_event_records.csv',
                analysis.DATA / 'evaluation_trade_observations.csv',
                analysis.OLD / 'H1_rule_freeze.json',
                original / 'evaluation_access_started.json']
    missing = [str(p.relative_to(ROOT)) for p in required if not p.is_file()]
    if missing:
        raise SystemExit('Local archive required (not in public Git):\n' + '\n'.join(missing))
    output = ROOT / 'tmp/archive_reproduction'
    output.mkdir(parents=True, exist_ok=True)
    shutil.copy2(original / 'evaluation_access_started.json', output / 'evaluation_access_started.json')
    # Redirect output only; invoke the unchanged research implementation.
    analysis.OUT = output
    analysis.main()
    for name in ['evaluation_results.csv', 'evaluation_uncertainty.csv',
                 'conditional_portfolio_ledger.csv', 'cost_sensitivity.csv']:
        expected = pd.read_csv(original / name)
        actual = pd.read_csv(output / name)
        pd.testing.assert_frame_equal(actual, expected, check_exact=False, rtol=1e-10, atol=1e-12)
    print('Original portfolio, ROI, cost and uncertainty tables reproduced within numerical tolerance.')


if __name__ == '__main__':
    main()
