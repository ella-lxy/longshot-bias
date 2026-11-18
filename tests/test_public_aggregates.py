"""Verify the public tables agree with the reported sample and strategy summaries."""
import csv
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / 'results' / 'tables'


def rows(name):
    with (TABLES / name).open(newline='', encoding='utf-8') as file:
        return list(csv.DictReader(file))


class PublicAggregateTests(unittest.TestCase):
    def test_sample_and_candidate_grid(self):
        total = next(r for r in rows('sample_counts.csv') if r['Partition'] == 'Total')
        self.assertEqual((int(total['Candidate parents']), int(total['Verified parents']), int(total['Dates'])),
                         (1271, 931, 150))
        self.assertEqual(len(rows('candidate_selection_audit.csv')), 12)

    def test_saved_returns_and_entry_coverage(self):
        result = {(r['partition'], r['strategy']): r for r in rows('evaluation_results.csv')}
        expected = {('retrospective_validation', 'H1'): (.007667089604235085, 322, 179),
                    ('retrospective_replication', 'H1'): (-.015716984094515087, 188, 102),
                    ('retrospective_validation', 'H2'): (-.5467834893672696, 15, 15),
                    ('retrospective_replication', 'H2'): (-.25529578157175103, 20, 20)}
        self.assertEqual(set(result), set(expected))
        for key, (roi, signals, fills) in expected.items():
            r = result[key]
            self.assertAlmostEqual(float(r['ROI']), roi, places=11)
            self.assertAlmostEqual(float(r['ROI']), float(r['gross_pnl']) / float(r['principal']), places=11)
            self.assertEqual((int(r['signals']), int(r['filled_proxy_contracts'])), (signals, fills))
            self.assertEqual(int(r['signals']), int(r['filled_proxy_contracts']) + int(r['skipped_missing_entry']) + int(r['cap_skips']))

    def test_primary_uncertainty_matches_saved_returns(self):
        estimates = {(r['partition'], r['strategy']): float(r['ROI']) for r in rows('evaluation_results.csv')}
        uncertainty = [r for r in rows('evaluation_uncertainty.csv')
                       if r['metric'] == 'conditional_proxy_ROI' and r['block_calendar_days'] == '2']
        self.assertEqual(len(uncertainty), 4)
        for r in uncertainty:
            self.assertAlmostEqual(float(r['estimate']), estimates[(r['partition'], r['strategy'])], places=11)
            self.assertLessEqual(float(r['lower_95']), 0)
            self.assertGreaterEqual(float(r['upper_95']), 0)


if __name__ == '__main__':
    unittest.main()
