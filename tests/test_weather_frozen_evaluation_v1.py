"""Independent examples for frozen signals, portfolio accounting and audit invariants."""
import sys
import unittest
import json
import hashlib
from pathlib import Path
import pandas as pd
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from weather_frozen_evaluation_analysis_v1 import proxy_portfolio,make_signals,matches
from weather_frozen_development_audit_v1 import OUT,OLD,INPUT

class FrozenEvaluationTests(unittest.TestCase):
    def signal(self,eid,token,price,won=0,time=100,release=200,strategy='H1'):
        return dict(partition='retrospective_validation',strategy=strategy,event_id=eid,token_id=token,entry_price=price,won=won,target_epoch=time,capital_release_proxy_epoch=release)

    def test_missing_entry_does_not_reallocate(self):
        ledger=proxy_portfolio(pd.DataFrame([self.signal('1','a',.8),self.signal('1','b',np.nan)]))
        self.assertEqual(ledger.principal.sum(),50)
        self.assertEqual(ledger.earmarked_capital.sum(),100)
        self.assertAlmostEqual(ledger.gross_pnl.sum(),12.5)
        self.assertEqual(ledger.loc[ledger.token_id.eq('b'),'principal'].iloc[0],0)

    def test_cap_remains_separate_by_strategy(self):
        rows=[self.signal(str(i),str(i),.8,time=i,release=1000) for i in range(51)]
        ledger=proxy_portfolio(pd.DataFrame(rows))
        self.assertEqual(ledger.principal.sum(),5000)
        self.assertEqual(ledger.entry_status.eq('portfolio_cap_skip').sum(),1)
        rows.append(self.signal('h2','h2',.2,time=100,strategy='H2'))
        ledger=proxy_portfolio(pd.DataFrame(rows))
        self.assertEqual(ledger[ledger.strategy.eq('H2')].principal.sum(),100)

    def test_release_proxy_frees_only_prior_positions(self):
        rows=[self.signal(str(i),str(i),.8,time=i,release=i+1) for i in range(100)]
        ledger=proxy_portfolio(pd.DataFrame(rows))
        self.assertEqual(ledger.entry_status.eq('portfolio_cap_skip').sum(),0)

    def test_index_identity_requires_complement_entries_and_all_earmarks(self):
        p=np.array([.02,.08]);y=np.array([0,1]);a=1-p
        ledger=proxy_portfolio(pd.DataFrame([self.signal('e',str(i),a[i],y[i]) for i in range(2)]))
        self.assertAlmostEqual(ledger.gross_pnl.sum()/ledger.principal.sum(),np.mean((p-y)/(1-p)))
        ledger2=proxy_portfolio(pd.DataFrame([self.signal('e',str(i),a[i]-.01,y[i]) for i in range(2)]))
        self.assertNotAlmostEqual(ledger2.gross_pnl.sum()/ledger2.principal.sum(),np.mean((p-y)/(1-p)))

    def test_zero_price_cannot_create_infinite_shares(self):
        row=proxy_portfolio(pd.DataFrame([self.signal('e','t',0)])).iloc[0]
        self.assertEqual(row.principal,0);self.assertEqual(row.shares,0)

    def test_matching_respects_caliper_and_no_replacement(self):
        base=dict(partition='retrospective_validation',event_date='2026-04-02',city='NYC',event_id='e',won=0)
        rows=[dict(base,token_id=t,price=p,crossing=c) for t,p,c in [('a',.12,True),('b',.13,True),('c',.125,False),('d',.9,False)]]
        result=matches(pd.DataFrame(rows))
        self.assertEqual(result.matched.sum(),1)
        self.assertEqual(result.loc[result.matched,'control_token_id'].iloc[0],'c')

    def test_frozen_threshold_boundaries_and_entry_side(self):
        rows=[]
        for market,prior,current in [('a',.09,.10),('b',.10,.20),('c',.09,.099)]:
            for side,h,p in [('Yes',24,prior),('Yes',12,current),('No',24,.92)]:
                rows.append(dict(event_id='e',market_id=market,token_id=market+side,
                                 side=side,horizon=h,price=p,price_epoch=10,
                                 status='usable_trade_proxy',listed_buckets=3,won=0))
        signals,paired,yes,vectors=make_signals(pd.DataFrame(rows))
        self.assertEqual(set(signals.loc[signals.strategy.eq('H1'),'market_id']),{'a','c'})
        self.assertEqual(set(signals.loc[signals.strategy.eq('H2'),'market_id']),{'a'})
        self.assertTrue(signals.loc[signals.strategy.eq('H1'),'entry_price'].eq(.92).all())
        self.assertTrue(signals.loc[signals.strategy.eq('H1'),'entry_token_id'].str.endswith('No').all())

    def test_audit_precedes_evaluation_and_preserves_freeze(self):
        audit=json.loads((OUT/'development_audit_completed.json').read_text())
        access=json.loads((OUT/'evaluation_access_started.json').read_text())
        self.assertLess(audit['completed_at_utc'],access['started_at_utc'])
        self.assertEqual(access['H1_freeze_sha256'],hashlib.sha256((OLD/'H1_rule_freeze.json').read_bytes()).hexdigest())
        freeze=json.loads((OLD/'H1_rule_freeze.json').read_text())
        self.assertEqual(freeze['observations_sha256'],hashlib.sha256((INPUT/'development_trade_observations.csv').read_bytes()).hexdigest())

if __name__=='__main__':unittest.main()
