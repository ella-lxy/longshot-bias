"""Collect evaluation trades only after completed development audit and rule freeze."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,date,time,timedelta,timezone
from zoneinfo import ZoneInfo
import pandas as pd
import weather_final_protocol_v1 as source
from weather_final_development_v1 import last_trade
from weather_frozen_development_audit_v1 import OUT,DATA,RAW,OLD,INPUT
from weather_common import ROOT,read_json,write_json,request_file,array,utc,sha256

def guard():
    audit=read_json(OUT/'development_audit_completed.json');freeze=read_json(OLD/'H1_rule_freeze.json')
    assert audit['original_H1_freeze_sha256']==sha256(OLD/'H1_rule_freeze.json')
    assert freeze['selected_candidate']=='H1_24h_all_below_10pct'
    assert sha256(INPUT/'development_trade_observations.csv')==freeze['observations_sha256']
    path=OUT/'evaluation_access_started.json'
    if not path.exists():write_json(path,dict(started_at_utc=datetime.now(timezone.utc).isoformat(),audit_completed_at=audit['completed_at_utc'],execution_record_sha256=sha256(OUT/'evaluation_measurement_record.md'),H1_freeze_sha256=sha256(OLD/'H1_rule_freeze.json')))

def fetch(row,offline=False):
    assert row['partition'] in ['retrospective_validation','retrospective_replication']
    eid=row['event_id'];output=DATA/'evaluation_trades'/f'{eid}.json'
    if output.exists():return read_json(output)
    event=source.load_event(row);markets=event['markets']
    if len(markets)>20:raise ValueError('More than20 conditions requires explicit splitting')
    conditions=[m['conditionId'] for m in markets];tokens={str(t) for m in markets for t in array(m['clobTokenIds'])}
    ref=datetime.combine(date.fromisoformat(row['event_date'])+timedelta(days=1),time(),ZoneInfo(source.legacy.CITY[row['city']][1])).timestamp()
    floor=ref-48*3600-1800;trades=[];pages=[];cursor=None;seen=set();complete=False;floor_reached=False;problem=None
    for page in range(1,21):
        params={'condition':','.join(conditions),'limit':500}
        if cursor:params['cursor']=cursor
        meta=request_file('https://data-api.polymarket.com/v2/trades',params,RAW/'trades'/eid/f'page{page}.json',offline);pages.append(meta)
        if not meta['ok']:problem=meta.get('error','request_failed');break
        body=read_json(ROOT/meta['body_path']);batch=body.get('data',[]);trades.extend(batch);times=[t['timestamp'] for t in trades]
        if any(t.get('condition_id') not in conditions or str(t.get('token_id')) not in tokens for t in batch):problem='filter_mismatch';break
        if any(a<b for a,b in zip(times,times[1:])):problem='not_newest_first';break
        if body.get('pagination',{}).get('has_more') is False:complete=True;break
        if batch and min(times)<floor:floor_reached=True;break
        cursor=body.get('pagination',{}).get('next_cursor')
        if not cursor or cursor in seen:problem='missing_or_repeated_cursor';break
        seen.add(cursor)
    if not complete and not floor_reached and not problem:problem='20_page_bound_reached'
    times=[t['timestamp'] for t in trades];points=[]
    winner=read_json(INPUT/'source_records'/f'{eid}.json')['source_winning_market_id']
    closure=[]
    for m in markets:
        try:closure.append(utc(m['closedTime']).timestamp())
        except (KeyError,ValueError,TypeError):closure.append(None)
    release=max(closure) if all(t is not None for t in closure) else None
    for m in markets:
        labels=array(m['outcomes']);ids=array(m['clobTokenIds'])
        for side in ['Yes','No']:
            token=str(ids[labels.index(side)])
            for horizon in [48,24,12]:
                target=ref-horizon*3600
                covered=not problem and (complete or bool(times) and min(times)<target-1800)
                point,status=last_trade(trades,token,target,covered)
                if target<utc(m['createdAt']).timestamp():point,status=None,'market_not_created'
                points.append(dict(event_id=eid,market_id=str(m['id']),token_id=token,side=side,bucket_label=m.get('groupItemTitle'),city=row['city'],region=row['region'],event_date=row['event_date'],partition=row['partition'],rule_subregime=row['rule_subregime'],inverse_inclusion_weight=row['inverse_inclusion_weight'],listed_buckets=len(markets),horizon=horizon,target_epoch=target,reference_epoch=ref,won=int(str(m['id'])==winner),price=float(point['price']) if point else None,price_epoch=point['timestamp'] if point else None,age_seconds=target-point['timestamp'] if point else None,status=status,window_retrieved=covered,executable_quote=False,capital_release_proxy_epoch=release,official_settlement_verified=False))
    result=dict(event_id=eid,partition=row['partition'],records_retrieved=len(trades),pages=pages,full_history_complete=complete,earliest_window_reached=floor_reached,problem=problem,points=points)
    temporary=output.with_suffix('.pending');write_json(temporary,result);temporary.replace(output);return result

def report():
    records=[read_json(p) for p in sorted((DATA/'evaluation_trades').glob('*.json'))]
    if not records:return
    pd.DataFrame([p for r in records for p in r['points']]).to_csv(DATA/'evaluation_trade_observations.csv',index=False)
    pd.DataFrame([{k:r[k] for k in ['event_id','partition','records_retrieved','full_history_complete','earliest_window_reached','problem']}|{'pages':len(r['pages'])} for r in records]).to_csv(OUT/'evaluation_retrieval_ledger.csv',index=False)
    write_json(OUT/'evaluation_retrieval_status.json',dict(completed_parents=len(records),records=sum(r['records_retrieved'] for r in records),bounded_or_failed=sum(bool(r['problem']) for r in records),updated_at_utc=datetime.now(timezone.utc).isoformat()))

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--offline',action='store_true');parser.add_argument('--workers',type=int,default=4);parser.add_argument('--limit',type=int,default=0);args=parser.parse_args()
    guard();source.configure()
    verified={r['event_id'] for r in read_json(INPUT/'source_verification.json') if r.get('externally_verified')}
    selected=[r for r in source.rows() if r['partition'].startswith('retrospective_') and r['event_id'] in verified]
    if args.limit:selected=selected[:args.limit]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(fetch,r,args.offline) for r in selected]
        for i,f in enumerate(as_completed(futures),1):
            r=f.result()
            if i%40==0 or i==len(futures):print('Evaluation retrieval',i,'/',len(futures),r['event_id'],flush=True)
    report()
if __name__=='__main__':main()
