"""Tests of the research boundary, no-lookahead rule and fixed selection grid."""
import sys
import unittest
import json
import hashlib
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import weather_final_development_v1 as d

class FinalProtocolTests(unittest.TestCase):
    def test_protocol_and_partitions_remain_frozen(self):
        for name,digest in json.loads((d.OUT/'freeze_manifest.json').read_text()).items():
            self.assertEqual(hashlib.sha256((d.OUT/name).read_bytes()).hexdigest(),digest)
        p=pd.read_csv(d.OUT/'frozen_parent_partitions.csv')
        self.assertEqual(len(p),1271)
        self.assertEqual(p.groupby('event_date').partition.nunique().max(),1)
        self.assertTrue((p.loc[p.partition.eq('development'),'event_date']<='2026-03-31').all())
        self.assertFalse(p.loc[p.partition.str.startswith('retrospective'),'previously_inspected_date'].any())

    def test_grid_has_only_twelve_fixed_rules(self):
        grid=json.loads((d.OUT/'protocol.json').read_text())['candidate_grid']
        self.assertEqual(len(grid),12)
        for h in [48,24,12]:
            bands=[r for r in grid if r['horizon_hours']==h and r['band']!='all_below_10pct']
            for p in [0,.0099,.01,.0499,.05,.0999]:
                self.assertEqual(sum(r['lower']<=p<r['upper'] for r in bands),1)
            self.assertFalse(any(r['lower']<=.1<r['upper'] for r in bands))

    def test_last_trade_no_lookahead_and_freshness(self):
        trades=[dict(token_id='t',timestamp=t,price=p,size=1) for t,p in [(200,.4),(199,.3),(198,.2),(1,.1)]]
        point,status=d.last_trade(trades,'t',200,True)
        self.assertEqual(point['price'],.3)
        self.assertIsNone(d.last_trade(trades,'t',200,False)[0])
        self.assertIsNone(d.last_trade(trades,'t',2001,True)[0])
        self.assertIsNone(d.last_trade(trades,'missing',200,True)[0])

    def test_same_second_conflicts_not_resolved_arbitrarily(self):
        t=[dict(token_id='x',timestamp=9,price=p,size=1) for p in [.1,.2]]
        self.assertEqual(d.last_trade(t,'x',10,True)[1],'conflicting_prices_at_last_second')

    def test_evaluation_blocked(self):
        with self.assertRaises(AssertionError):d.fetch({'partition':'retrospective_validation'})
        with self.assertRaises(AssertionError):d.calibration(pd.DataFrame({'partition':['retrospective_validation']}))

    def test_H2_direction_and_threshold_unchanged(self):
        p=json.loads((d.OUT/'protocol.json').read_text())['H2']
        self.assertEqual((p['prior_horizon'],p['entry_horizon'],p['side']),(24,12,'BUY_YES'))
        self.assertEqual(p['prior_price_lt'],.1);self.assertEqual(p['current_price_ge'],.1)

    def test_strategy_freeze_matches_development_artifacts(self):
        freeze=json.loads((d.OUT/'H1_rule_freeze.json').read_text())
        self.assertFalse(freeze['evaluation_performance_accessed'])
        for path,key in [(d.OUT/'H1_development_candidates.csv','candidate_table_sha256'),
                         (d.DATA/'development_trade_observations.csv','observations_sha256')]:
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),freeze[key])
        candidate=pd.read_csv(d.OUT/'H1_development_candidates.csv')
        eligible=candidate[candidate.weighting.eq('equal_parent') & candidate.support_gate_passed & candidate.economic_index.gt(0)]
        expected=eligible.sort_values(['economic_index','tie_order'],ascending=[False,True]).iloc[0].candidate_id if len(eligible) else None
        self.assertEqual(freeze['selected_candidate'],expected)

if __name__=='__main__':unittest.main()

class WeightingTests(unittest.TestCase):
    def test_event_weighting_is_not_contract_weighting(self):
        base=dict(partition='development',side='Yes',status='usable_trade_proxy',horizon=48,event_date='2026-01-01',region='Pacific',inverse_inclusion_weight=1)
        data=pd.DataFrame([{**base,'event_id':'a','listed_buckets':2,'price':.02,'won':1}, {**base,'event_id':'a','listed_buckets':2,'price':.02,'won':0}, {**base,'event_id':'b','listed_buckets':1,'price':.09,'won':0}])
        table=d.calibration(data);group=table[table.candidate_id.eq('H1_48h_all_below_10pct')].set_index('weighting')
        self.assertAlmostEqual(group.loc['equal_parent','residual_y_minus_p'],.195)
        self.assertAlmostEqual(group.loc['contract','residual_y_minus_p'],.29)
        self.assertFalse(group.loc['equal_parent','support_gate_passed'])

    def test_calendar_blocks_preserve_multiplicities(self):
        from weather_final_development_uncertainty_v1 import calendar_weights
        weights=calendar_weights(20,2,draws=100)
        self.assertTrue((weights.sum(axis=1)==20).all())
        self.assertTrue((weights>1).any())
