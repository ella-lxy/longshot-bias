"""Offline traceability and accounting checks, independent of result generation."""
import math
import pandas as pd
from weather_common import ROOT,read_json,write_json,sha256
from weather_frozen_development_audit_v1 import OUT,DATA,OLD,INPUT

def main():
    registry=pd.read_csv(INPUT/'verified_market_registry.csv',dtype={'event_id':str,'market_id':str,'yes_token_id':str,'no_token_id':str}).set_index(['event_id','market_id'])
    checked_points=0;checked_pages=0;events=0
    for path in sorted((DATA/'evaluation_trades').glob('*.json')):
        r=read_json(path);trades=[]
        for meta in r['pages']:
            if not meta['ok']:continue
            body=ROOT/meta['body_path'];assert sha256(body)==meta['body_sha256']
            trades.extend(read_json(body)['data']);checked_pages+=1
        bytoken={}
        for t in trades:bytoken.setdefault(str(t['token_id']),[]).append(t)
        for p in r['points']:
            source=registry.loc[(p['event_id'],p['market_id'])]
            assert p['token_id']==source['yes_token_id' if p['side']=='Yes' else 'no_token_id']
            assert p['won']==source.won
            if p['status']!='usable_trade_proxy':continue
            eligible=[t for t in bytoken.get(p['token_id'],[]) if p['target_epoch']-1800<=t['timestamp']<p['target_epoch'] and float(t['size'])>0 and 0<=float(t['price'])<=1]
            assert eligible
            latest=max(t['timestamp'] for t in eligible);prices={float(t['price']) for t in eligible if t['timestamp']==latest}
            assert len(prices)==1 and p['price_epoch']==latest and p['price']==next(iter(prices))
            assert p['window_retrieved'] and not r['problem']
            assert r['full_history_complete'] or min(t['timestamp'] for t in trades)<p['target_epoch']-1800
            checked_points+=1
        events+=1
    ledger=pd.read_csv(OUT/'conditional_portfolio_ledger.csv',dtype={'event_id':str,'market_id':str,'token_id':str,'entry_token_id':str})
    signals=pd.read_csv(OUT/'evaluation_signal_ledger.csv',dtype={'event_id':str,'market_id':str,'token_id':str})
    counts=signals.groupby(['partition','strategy','event_id']).size()
    for row in ledger.itertuples():
        n=counts.loc[(row.partition,row.strategy,row.event_id)]
        assert abs(row.earmarked_capital-100/n)<1e-10
        if row.principal:
            assert abs(row.principal-row.earmarked_capital)<1e-10
            assert abs(row.shares-row.principal/row.entry_price)<1e-8
            payout=1-row.won if row.strategy=='H1' else row.won
            assert abs(row.gross_pnl-(row.shares*payout-row.principal))<1e-8
            source=registry.loc[(row.event_id,row.market_id)]
            assert row.entry_token_id==source['no_token_id' if row.strategy=='H1' else 'yes_token_id']
        else:assert row.shares==0 and row.gross_pnl==0
    results=pd.read_csv(OUT/'evaluation_results.csv')
    for row in results.itertuples():
        g=ledger[ledger.partition.eq(row.partition)&ledger.strategy.eq(row.strategy)]
        assert abs(g.gross_pnl.sum()-row.gross_pnl)<1e-8
        assert abs(g.principal.sum()-row.principal)<1e-8
        assert abs(row.ROI-row.gross_pnl/row.principal)<1e-10
    originals=read_json(OUT/'protected_inputs.json')
    changed=[name for name,digest in originals.items() if not (ROOT/name).exists() or sha256(ROOT/name)!=digest]
    assert not changed,changed[:10]
    write_json(OUT/'independent_validation.json',dict(evaluation_parents_checked=events,raw_pages_hash_checked=checked_pages,selected_price_points_checked=checked_points,portfolio_signal_rows_checked=len(ledger),token_outcome_joins_verified=True,last_eligible_trade_recomputed=True,earmarks_and_pnl_independently_recomputed=True,protected_original_files=len(originals),changed_original_files=changed,original_H1_freeze_sha256=sha256(OLD/'H1_rule_freeze.json'),executable_prices_verified=False))
    print(read_json(OUT/'independent_validation.json'),flush=True)
if __name__=='__main__':main()
