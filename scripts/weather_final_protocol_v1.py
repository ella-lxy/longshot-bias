"""Frozen-protocol WU expansion. Source QC only; never evaluates holdout returns."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo
import pandas as pd
import weather_history_diversification as legacy
from weather_common import ROOT, read_json, write_json, sha256

OUT = ROOT / 'reports/weather_final_protocol_v1'
RAW = ROOT / 'data/raw/weather_final_protocol_v1'
DATA = ROOT / 'data/processed/weather_final_protocol_v1'

@lru_cache(maxsize=64)
def inventory(path):
    return {str(e['id']):e for e in read_json(ROOT/path)['events']}

def load_event(row):
    return inventory(row['raw_inventory'])[row['event_id']]

def configure():
    # Reuse the validated parser, but redirect every write into this version.
    legacy.RAW, legacy.DATA, legacy.OUT = RAW, DATA, OUT
    legacy.load_event = load_event

def verify_one(row, offline):
    path=DATA/'source_records'/f"{row['event_id']}.json"
    if path.exists(): return read_json(path)
    old=ROOT/'data/processed/weather_historical_diversification_v1/source_verification.json'
    cached={r['event_id']:r for r in read_json(old)}
    try:
        if row['event_id'] in cached:
            record=dict(cached[row['event_id']], reused_original_record=str(old.relative_to(ROOT)))
        else: record=legacy.verify(row,offline)
    except Exception as exc:
        record=dict(event_id=row['event_id'], externally_verified=False,
                    source_reconstructed=False,reasons=[f'{type(exc).__name__}: {exc}'])
    record.update({k:row[k] for k in ['city','event_date','station_id','region','rule_subregime','partition','inclusion_probability','inverse_inclusion_weight']})
    record['source_rule_sha256']=__import__('hashlib').sha256(load_event(row)['markets'][0].get('description','').encode()).hexdigest()
    temporary=path.with_suffix('.pending')
    write_json(temporary,record)
    temporary.replace(path)
    return record

def rows():
    sample=pd.read_csv(OUT/'frozen_parent_partitions.csv',dtype={'event_id':str})
    frame=pd.read_csv(ROOT/'data/processed/weather_historical_diversification_v1/candidate_coverage_annotations.csv',dtype={'event_id':str},keep_default_na=False)
    lookup=frame.set_index('event_id').raw_inventory
    sample['raw_inventory']=sample.event_id.map(lookup)
    sample['regime']='WeatherUnderground_daily'
    # Order fixed before retrieval, irrespective of winner, price or success.
    return sample.sort_values(['event_date','city','event_id']).to_dict('records')

def summarize():
    records=[read_json(p) for p in sorted((DATA/'source_records').glob('*.json'))]
    if not records:return
    write_json(DATA/'source_verification.json',records)
    table=pd.DataFrame([{**{k:v for k,v in r.items() if not isinstance(v,(dict,list))},'reasons':';'.join(str(x) for x in r.get('reasons',[]))} for r in records])
    table.to_csv(OUT/'source_verification_ledger.csv',index=False)
    table[table.externally_verified].to_csv(DATA/'verified_event_records.csv',index=False)
    sample=pd.read_csv(OUT/'frozen_parent_partitions.csv',dtype={'event_id':str})
    joined=sample.merge(table[['event_id','externally_verified']],on='event_id',how='left')
    joined['attempted']=joined.externally_verified.notna();joined['verified']=joined.externally_verified.eq(True)
    joined['month']=joined.event_date.str[:7]
    output=[]
    for level,keys in [('partition',['partition']),('month_region_regime',['month','region','rule_subregime']),('city',['city'])]:
        for values,g in joined.groupby(keys,dropna=False):
            if not isinstance(values,tuple):values=(values,)
            output.append(dict(level=level,**dict(zip(keys,values)),candidates=len(g),candidate_dates=g.event_date.nunique(),attempted=int(g.attempted.sum()),verified=int(g.verified.sum()),verified_dates=g.loc[g.verified,'event_date'].nunique()))
    pd.DataFrame(output).to_csv(OUT/'expansion_coverage.csv',index=False)
    # Outcome identities intentionally not used for calibration or strategy evaluation.
    write_json(OUT/'expansion_status.json',dict(updated_at_utc=datetime.now(timezone.utc).isoformat(),candidates=len(sample),attempted=len(table),verified=int(table.externally_verified.sum()),verified_dates=table.loc[table.externally_verified,'event_date'].nunique(),verified_cities=table.loc[table.externally_verified,'city'].nunique(),strategy_evaluation_run=False))
    print(read_json(OUT/'expansion_status.json'),flush=True)

def check_protected():
    original=read_json(OUT/'protected_inputs.json')
    changed=[name for name,digest in original.items() if not (ROOT/name).exists() or sha256(ROOT/name)!=digest]
    write_json(OUT/'preservation_check.json',dict(files_checked=len(original),changed=changed))
    if changed:raise AssertionError(f'Existing files changed: {changed[:10]}')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=['sources','report','check'],default='sources')
    parser.add_argument('--limit',type=int,default=0);parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--offline',action='store_true');args=parser.parse_args()
    configure()
    if args.stage=='sources':
        selected=rows();selected=selected[:args.limit] if args.limit else selected
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures=[pool.submit(verify_one,r,args.offline) for r in selected]
            for i,f in enumerate(as_completed(futures),1):
                record=f.result()
                if i%25==0 or i==len(selected):
                    print(f'Completed {i}/{len(selected)}; last {record["event_id"]}',flush=True);summarize()
        summarize()
    elif args.stage=='report':summarize()
    else:check_protected()

if __name__=='__main__':main()
