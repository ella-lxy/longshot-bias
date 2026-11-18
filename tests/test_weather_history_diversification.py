"""Original-source interpretation and older-price measurement safeguards."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from weather_history_diversification import parse_wu,pick,bounds,winning_bucket,rule_subregime

class HistoricalPilotTests(unittest.TestCase):
    def test_table_and_summary_kept_separate(self):
        html='''<airport-body data-icao-code="KLGA" data-date="2025-2-27" data-time-zone="America/New_York">
        <div class="high-low-item high"><div class="value">55°F</div></div>
        <table class="observations-table"><tr><th>Time</th><th>Temperature</th></tr>
        <tr><td>12:51 AM</td><td>48 °F</td></tr><tr><td>1:51 PM</td><td>54 °F</td></tr></table></airport-body>'''
        p=parse_wu(html)
        self.assertEqual(p['table_max_f'],54);self.assertEqual(p['summary_max_f'],55)
        self.assertEqual(p['metadata']['data-icao-code'],'KLGA');self.assertEqual(len(p['observations']),2)

    def test_no_table_is_unknown_not_zero_temperature(self):
        self.assertIsNone(parse_wu('<html>Loading...</html>')['table_max_f'])
        self.assertFalse(parse_wu('<table class="observations-table"><tr><td>12 PM</td><td>20°C</td></tr></table>')['observations'])

    def test_bucket_disagreement_cannot_be_resolved_by_gamma(self):
        rows=bounds([{'id':1,'groupItemTitle':'49°F or below'},{'id':2,'groupItemTitle':'50-51°F'},{'id':3,'groupItemTitle':'52°F or higher'}])
        self.assertNotEqual(winning_bucket(rows,51),winning_bucket(rows,52))
        self.assertEqual(winning_bucket(rows,73),winning_bucket(rows,77))

    def test_overlapping_or_incomplete_outcomes_rejected(self):
        with self.assertRaises(ValueError):bounds([{'id':1,'groupItemTitle':'49°F or below'},{'id':2,'groupItemTitle':'49°F or higher'}])

    def test_future_aggregate_is_not_available_yet(self):
        future={'timestamp':800,'resolution_seconds':300,'price':.4}
        self.assertIsNone(pick([future],1000,300,30))
        closed={'timestamp':700,'resolution_seconds':300,'price':.3}
        self.assertEqual(pick([future,closed],1000,300,30),closed)

    def test_three_hour_feature_does_not_admit_stale_exact_ticks(self):
        stale={'timestamp':0,'resolution_seconds':0,'price':.2}
        self.assertIsNone(pick([stale],10800,10800,180))
        aggregate={'timestamp':0,'resolution_seconds':10800,'price':.3}
        self.assertEqual(pick([aggregate],14400,10800,180),aggregate)
        self.assertIsNone(pick([aggregate],14400,10800,30))

    def test_zero_price_is_real_missing_is_not_forward_filled(self):
        self.assertIsNone(pick([],1000,1800,30))
        p={'timestamp':900,'resolution_seconds':0,'price':0}
        self.assertEqual(pick([p],1000,300,30)['price'],0)

    def test_rule_cutoff_versions_remain_distinct(self):
        a=rule_subregime('in degrees Fahrenheit on date once information is finalized')
        b=rule_subregime('in degrees Fahrenheit on date first data point on following day')
        self.assertNotEqual(a,b)

if __name__=='__main__':unittest.main()
