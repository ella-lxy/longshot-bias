"""Development-only matched-trade feasibility and frozen H1 selection.

No evaluation prices or returns are read. Trades are price proxies, not quotes.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import weather_final_protocol_v1 as source
from weather_common import ROOT, read_json, write_json, request_file, array, utc, sha256
OUT,RAW,DATA=source.OUT,source.RAW,source.DATA

def last_trade(trades,token,target,covered):
    if not covered:return None,'window_not_proven_complete'
    eligible=[t for t in trades if str(t.get('token_id'))==token and target-1800<=t['timestamp']<target and 0<float(t.get('size',0)) and 0<=float(t['price'])<=1]
    if not eligible:return None,'no_recent_trade'
    latest=max(t['timestamp'] for t in eligible)
    tail=[t for t in eligible if t['timestamp']==latest]
    if len({float(t['price']) for t in tail})!=1:return None,'conflicting_prices_at_last_second'
    return tail[0],'usable_trade_proxy'

def fetch(row,offline=False):
    assert row['partition']=='development','Evaluation access is prohibited in this script'
    eid=row['event_id']; output=DATA/'development_trades'/f'{eid}.json'
    if output.exists():return read_json(output)
    event=source.load_event(row);markets=event['markets']
    if len(markets)>20:raise ValueError('Condition filter supports at most 20; explicit split needed')
    conditions=[m['conditionId'] for m in markets]
    tokens={str(t) for m in markets for t in array(m['clobTokenIds'])}
    ref=datetime.combine(date.fromisoformat(row['event_date'])+timedelta(days=1),time(),ZoneInfo(source.legacy.CITY[row['city']][1])).timestamp()
    floor=ref-48*3600-1800
    trades=[];pages=[];cursor=None;seen=set();complete=False;floor_reached=False;problem=None
    for page in range(1,21):
        params={'condition':','.join(conditions),'limit':500}
        if cursor:params['cursor']=cursor
        meta=request_file('https://data-api.polymarket.com/v2/trades',params,RAW/'development_trades'/eid/f'page{page}.json',offline)
        pages.append(meta)
        if not meta['ok']:problem=meta.get('error','request_failed');break
        body=read_json(ROOT/meta['body_path']);batch=body.get('data',[]);trades.extend(batch)
        times=[t['timestamp'] for t in trades]
        if any(t.get('condition_id') not in conditions or str(t.get('token_id')) not in tokens for t in batch):problem='filter_mismatch';break
        if any(a<b for a,b in zip(times,times[1:])):problem='not_newest_first';break
        if body.get('pagination',{}).get('has_more') is False:complete=True;break
        if batch and min(times)<floor:floor_reached=True;break
        cursor=body.get('pagination',{}).get('next_cursor')
        if not cursor or cursor in seen:problem='missing_or_repeated_cursor';break
        seen.add(cursor)
    if not complete and not floor_reached and not problem:problem='20_page_bound_reached'
    times=[t['timestamp'] for t in trades];points=[]
    winner=read_json(DATA/'source_records'/f'{eid}.json')['source_winning_market_id']
    for m in markets:
        labels=array(m['outcomes']);ids=array(m['clobTokenIds'])
        for side in ['Yes','No']:
            token=str(ids[labels.index(side)])
            for horizon in [48,24,12]:
                target=ref-horizon*3600
                covered=not problem and (complete or bool(times) and min(times)<target-1800)
                point,status=last_trade(trades,token,target,covered)
                if target<utc(m['createdAt']).timestamp():point,status=None,'market_not_created'
                points.append(dict(event_id=eid,market_id=str(m['id']),token_id=token,side=side,bucket_label=m.get('groupItemTitle'),city=row['city'],region=row['region'],event_date=row['event_date'],partition='development',rule_subregime=row['rule_subregime'],inverse_inclusion_weight=row['inverse_inclusion_weight'],listed_buckets=len(markets),horizon=horizon,target_epoch=target,reference_epoch=ref,won=int(str(m['id'])==winner),price=float(point['price']) if point else None,price_epoch=point['timestamp'] if point else None,age_seconds=target-point['timestamp'] if point else None,status=status,window_retrieved=covered,executable_quote=False))
    record=dict(event_id=eid,partition='development',records_retrieved=len(trades),pages=pages,full_history_complete=complete,earliest_window_reached=floor_reached,problem=problem,points=points)
    write_json(output,record);return record

def calibration(points):
    """Primary available-contract/event weighting; complete vectors sensitivity."""
    assert set(points.partition)=={'development'}
    yes=points[points.side.eq('Yes')].copy()
    yes['usable']=yes.status.eq('usable_trade_proxy')
    vectors=yes.groupby(['event_id','horizon']).agg(usable=('usable','sum'),listed=('listed_buckets','first'))
    complete=set(vectors.index[vectors.usable.eq(vectors.listed)])
    yes['complete_parent_vector']=[(r.event_id,r.horizon) in complete for r in yes.itertuples()]
    data=yes[yes.usable].copy(); results=[]
    for candidate in read_json(OUT/'protocol.json')['candidate_grid']:
        group=data[data.horizon.eq(candidate['horizon_hours'])&data.price.ge(candidate['lower'])&data.price.lt(candidate['upper'])].copy()
        group['residual']=group.won-group.price;group['economic_index']=(group.price-group.won)/(1-group.price)
        for weighting in ['equal_parent','contract','inverse_inclusion_parent','complete_vector_equal_parent']:
            g=group[group.complete_parent_vector] if weighting.startswith('complete') else group
            p=g.groupby('event_id').agg(price=('price','mean'),won=('won','mean'),residual=('residual','mean'),economic=('economic_index','mean'),design_weight=('inverse_inclusion_weight','first'))
            if weighting=='contract':values=[g.price.mean(),g.won.mean(),g.residual.mean(),g.economic_index.mean()]
            elif weighting=='inverse_inclusion_parent' and len(p):values=[np.average(p[c],weights=p.design_weight) for c in ['price','won','residual','economic']]
            else:values=[p[c].mean() for c in ['price','won','residual','economic']]
            winners=g[g.won.eq(1)]
            supported=(g.event_date.nunique()>=30 and g.event_id.nunique()>=100 and g.region.nunique()>=3 and len(winners)>=5 and winners.event_date.nunique()>=3)
            results.append(dict(candidate_id=candidate['candidate_id'],horizon=candidate['horizon_hours'],band=candidate['band'],tie_order=candidate['tie_order'],weighting=weighting,contracts=len(g),parents=g.event_id.nunique(),dates=g.event_date.nunique(),regions=g.region.nunique(),winning_YES_contracts=len(winners),winner_dates=winners.event_date.nunique(),mean_price=values[0],win_frequency=values[1],residual_y_minus_p=values[2],economic_index=values[3],support_gate_passed=supported))
    return pd.DataFrame(results)

def report():
    records=[read_json(p) for p in sorted((DATA/'development_trades').glob('*.json'))]
    if not records:return
    points=pd.DataFrame([r for record in records for r in record['points']]);points.to_csv(DATA/'development_trade_observations.csv',index=False)
    cal=calibration(points);cal.to_csv(OUT/'H1_development_candidates.csv',index=False)
    points.groupby(['horizon','side','status']).agg(contracts=('token_id','size'),parents=('event_id','nunique'),dates=('event_date','nunique')).reset_index().to_csv(OUT/'development_trade_coverage.csv',index=False)
    write_json(OUT/'development_retrieval_status.json',dict(parents=len(records),dates=points.event_date.nunique(),retrieved_trades=sum(r['records_retrieved'] for r in records),bounded_or_failed=sum(bool(r['problem']) for r in records),evaluation_performance_accessed=False))
    return cal

def freeze_selection(cal):
    verified=pd.read_csv(DATA/'verified_event_records.csv',dtype={'event_id':str})
    expected=set(verified.loc[verified.partition.eq('development'),'event_id'])
    finished={p.stem for p in (DATA/'development_trades').glob('*.json')}
    if expected-finished:raise ValueError('All verified development parents must be attempted before selection')
    primary=cal[cal.weighting.eq('equal_parent')]
    supported=primary[primary.support_gate_passed & primary.economic_index.gt(0)].sort_values(['economic_index','tie_order'],ascending=[False,True])
    rule=None if supported.empty else supported.iloc[0].candidate_id
    path=OUT/'H1_rule_freeze.json'
    if path.exists():raise ValueError('An existing strategy freeze must never be silently rewritten')
    write_json(path,dict(frozen_at_utc=datetime.now(timezone.utc).isoformat(),selected_candidate=rule,status='selected_development_only' if rule else 'no_candidate_selected_insufficient_support_or_positive_evidence',development_parents_attempted=len(expected),candidate_table_sha256=sha256(OUT/'H1_development_candidates.csv'),observations_sha256=sha256(DATA/'development_trade_observations.csv'),protocol_sha256=sha256(OUT/'protocol.json'),evaluation_performance_accessed=False,entry_quote_verified=False))
    print(read_json(path),flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=['retrieve','report','freeze'],default='retrieve');parser.add_argument('--limit',type=int,default=0);parser.add_argument('--workers',type=int,default=3);parser.add_argument('--offline',action='store_true');args=parser.parse_args()
    source.configure()
    if args.stage=='retrieve':
        verified={r['event_id'] for r in read_json(DATA/'source_verification.json') if r.get('externally_verified')}
        selected=[r for r in source.rows() if r['partition']=='development' and r['event_id'] in verified]
        if args.limit:selected=selected[:args.limit]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            jobs=[pool.submit(fetch,r,args.offline) for r in selected]
            for i,f in enumerate(as_completed(jobs),1):
                r=f.result()
                if i%20==0 or i==len(jobs):print('Development trade scan',i,'/',len(jobs),r['event_id'],flush=True)
        report()
    elif args.stage=='report':report()
    else:freeze_selection(report())
if __name__=='__main__':main()
