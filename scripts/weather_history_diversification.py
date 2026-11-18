"""Bounded historical-source and price-estimand feasibility; no strategies."""
import argparse
import hashlib
import json
import re
from datetime import date,datetime,time,timedelta
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
from urllib.parse import urlparse,parse_qs,urlencode
import numpy as np
import pandas as pd
from weather_common import ROOT,read_json,write_json,request_file,array,utc,iso,sha256
from weather_v3_catalog import source_from_rules,station
from weather_extract import parse_bucket,exhaustive_buckets

OUT=ROOT/'reports/weather_historical_diversification_v1'
RAW=ROOT/'data/raw/weather_historical_diversification_v1'
DATA=ROOT/'data/processed/weather_historical_diversification_v1'
FRAME=ROOT/'reports/weather_research_v3/event_sampling_frame.csv'
CITY={
 'NYC':('Northeast','America/New_York'),'DC':('Northeast','America/New_York'),
 'Atlanta':('South Atlantic','America/New_York'),'Miami':('South Atlantic','America/New_York'),
 'Chicago':('Midwest','America/Chicago'),'Denver':('Mountain','America/Denver'),
 'Dallas':('South Central','America/Chicago'),'Houston':('South Central','America/Chicago'),'Austin':('South Central','America/Chicago'),
 'Seattle':('Pacific','America/Los_Angeles'),'Los Angeles':('Pacific','America/Los_Angeles'),'San Francisco':('Pacific','America/Los_Angeles'),
 'Phoenix':('Southwest','America/Phoenix')}
SLOTS=[('WeatherUnderground_daily','2025-02','NYC'),('WeatherUnderground_daily','2025-08','NYC'),
 ('WeatherUnderground_daily','2026-01','Seattle'),('WeatherUnderground_daily','2026-02','Atlanta'),
 ('WeatherUnderground_daily','2026-04','Los Angeles'),('WeatherUnderground_daily','2026-04','Denver'),
 ('WeatherUnderground_daily','2026-06','Chicago'),('WeatherUnderground_daily','2026-08','Miami'),
 ('NOAA_hourly_Temp_table_F','2026-08','Atlanta'),('NOAA_hourly_Temp_table_F','2026-09','NYC'),
 ('NOAA_hourly_Temp_table_F','2026-10','Denver'),('NOAA_hourly_Temp_table_F','2026-10','Seattle')]

class WeatherHTML(HTMLParser):
    """Extract the actual original-source table, date and station attributes."""
    def __init__(self):
        super().__init__();self.metadata={};self.table=False;self.row=None;self.cell=None;self.rows=[];self.text=[];self.hide=0
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='airport-body':self.metadata=attrs
        if tag=='table' and 'observations-table' in attrs.get('class',''):self.table=True
        if self.table and tag=='tr':self.row=[]
        if self.table and tag in ['td','th']:self.cell=[]
        if tag in ['script','style']:self.hide+=1
    def handle_endtag(self,tag):
        if self.table and tag in ['td','th'] and self.cell is not None:
            self.row.append(' '.join(self.cell).strip());self.cell=None
        if self.table and tag=='tr' and self.row:
            self.rows.append(self.row);self.row=None
        if tag=='table':self.table=False
        if tag in ['script','style']:self.hide=max(0,self.hide-1)
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data.strip())
        if not self.hide and data.strip():self.text.append(data.strip())

def parse_wu(text):
    p=WeatherHTML();p.feed(text);temps=[];observations=[]
    for row in p.rows:
        if len(row)<2:continue
        match=re.fullmatch(r'(-?\d+(?:\.\d+)?)\s*°\s*F',row[1])
        if match:
            value=float(match[1]);temps.append(value);observations.append(dict(local_time=row[0],temperature_f=value,cells=row))
    summary=re.search(r'<div class="high-low-item high">.*?<div class="value">\s*(-?\d+(?:\.\d+)?)\s*°F',text,re.S)
    return dict(metadata=p.metadata,observations=observations,table_max_f=max(temps) if temps else None,
        summary_max_f=float(summary[1]) if summary else None,text_excerpt='\n'.join(p.text[-650:]))

def bounds(markets):
    rows=[]
    for m in markets:
        label=m.get('groupItemTitle','');single=re.fullmatch(r'(-?\d+)°F',label)
        low,high=(int(single[1]),int(single[1])) if single else parse_bucket(label)
        rows.append(dict(market_id=str(m['id']),bucket_label=label,bucket_low_f=low,bucket_high_f=high))
    if not exhaustive_buckets(rows):raise ValueError('nonexhaustive_or_overlapping_buckets')
    return rows

def winning_bucket(rows,value):
    selected=[r['market_id'] for r in rows if (r['bucket_low_f'] is None or value>=r['bucket_low_f']) and (r['bucket_high_f'] is None or value<=r['bucket_high_f'])]
    if len(selected)!=1:raise ValueError('source_value_not_in_unique_bucket')
    return selected[0]

def protect():
    path=OUT/'protected_inputs.json'
    if not path.exists():
        names=[p for folder in ['data','reports','docs','scripts','tests','config'] for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in str(p) and 'weather_historical_diversification' not in str(p) and p.name!='weather_history_diversification.py']
        write_json(path,{str(p.relative_to(ROOT)):sha256(p) for p in names})

def select_pilot(frame):
    path=OUT/'frozen_pilot.json'
    if path.exists():return read_json(path)
    rng=np.random.default_rng(20261114);rows=[]
    for regime,month,city in SLOTS:
        pool=frame[frame.version.eq('v1')&frame.source_regime.eq(regime)&frame.event_date.str.startswith(month)&frame.city.eq(city)&frame.closed.eq(True)&frame.all_children_uma_resolved.eq(True)&frame.Gamma_unique_winner.eq(True)&frame.mutually_exclusive_exhaustive_F.eq(True)&frame.duplicate_group_size.eq(1)].sort_values('event_id',key=lambda x:x.astype(int))
        if pool.empty:rows.append(dict(regime=regime,month=month,city=city,slot_missing=True));continue
        row=pool.iloc[int(rng.integers(len(pool)))].to_dict()
        rows.append(dict(regime=regime,month=month,city=city,event_id=row['event_id'],event_date=row['event_date'],station_id=row['station_id'],raw_inventory=row['raw_inventory'],slot_population=len(pool),conditional_slot_probability=1/len(pool)))
    obj=dict(seed=20261114,selection='Uniform random one per predeclared regime/month/city slot; no prices, temperatures, winning-bucket identities or profits used. Structural resolved/unique-payout checks only.',
        slot_policy='Missing strata stay missing; no post-outcome substitutions.',slots=rows,
        price_sampling='Full YES bucket sets for archive probes. Full-parent trade scan only first selected WU event and first selected NOAA event; others one middle child by bucket order. Twelve-page/6,000-record cap per scan, incomplete flagged.',
        precision_regimes=['5m_strict','30m_strict','3h_strict_end_freshness','3h_aggregate_lag_feature'],
        no_strategy_selection_or_returns=True)
    write_json(path,obj);return obj

def load_event(row):
    return next(e for e in read_json(ROOT/row['raw_inventory'])['events'] if str(e['id'])==row['event_id'])

def verify(row,offline):
    event=load_event(row);markets=event['markets'];source,origin=source_from_rules(markets[0].get('resolutionSource'),markets[0].get('description',''))
    record=dict(event_id=row['event_id'],city=row['city'],event_date=row['event_date'],regime=row['regime'],station_id=row['station_id'],source_url=source,source_origin=origin,
        externally_verified=False,source_reconstructed=False,publication_state_verified=False,reasons=[],candidate_source_winners=[])
    b=bounds(markets);rule=markets[0].get('description','');write_json(RAW/'rules'/f"{row['event_id']}.json",dict(event_id=row['event_id'],rules=rule,source_url=source,buckets=b))
    all_sources={source_from_rules(m.get('resolutionSource'),m.get('description',''))[0] for m in markets}
    if len(all_sources)!=1 or len({m.get('description','') for m in markets})!=1:
        record['reasons'].append('inconsistent_child_rules_or_sources');return record
    if row['regime']=='WeatherUnderground_daily':
        source=source.rstrip('/')
        d=date.fromisoformat(row['event_date'])
        url=re.sub(r'/date/[^/?]+','',source)+f'/date/{d.year}-{d.month}-{d.day}'
        meta=request_file(url,None,RAW/'weather'/f"{row['event_id']}_WU.html",offline)
        record['request']=meta
        if not meta['ok']:record['reasons'].append(meta.get('error'));return record
        parsed=parse_wu((ROOT/meta['body_path']).read_text());write_json(DATA/'source_tables'/f"{row['event_id']}.json",parsed)
        attrs=parsed['metadata'];record.update(table_max_f=parsed['table_max_f'],summary_max_f=parsed['summary_max_f'],observations=len(parsed['observations']),timezone=attrs.get('data-time-zone'),page_date=attrs.get('data-date'),page_station=attrs.get('data-icao-code'))
        try:page_date=date(*map(int,attrs.get('data-date','').split('-')))
        except (ValueError,TypeError):page_date=None
        if page_date!=d:record['reasons'].append('page_date_unverified_or_mismatch')
        if attrs.get('data-icao-code')!=row['station_id']:record['reasons'].append('page_station_mismatch')
        if attrs.get('data-time-zone')!=CITY[row['city']][1]:record['reasons'].append('page_timezone_mismatch')
        if parsed['table_max_f'] is None:record['reasons'].append('no_original_source_temperature_table')
        if not parsed['observations']:return record
        if any(x['temperature_f']%1 for x in parsed['observations']):record['reasons'].append('noninteger_source_temperature_under_whole_F_rule')
        times=[datetime.strptime(x['local_time'],'%I:%M %p').time() for x in parsed['observations']]
        if min(times).hour>2 or max(times).hour<21:record['reasons'].append('table_does_not_cover_day_edges')
        # Do not choose a source statistic to agree with Gamma. Explicit table
        # rules take the table; generic all-times rules must agree at bucket
        # level across table and summary, otherwise remain ambiguous.
        table_specific='Daily Observations' in rule
        values=[parsed['table_max_f']]
        if not table_specific:
            if parsed['summary_max_f'] is None:record['reasons'].append('generic_rule_daily_summary_not_available')
            else:values.append(parsed['summary_max_f'])
        record['source_interpretation']='explicit_Daily_Observations_table' if table_specific else 'generic_rule_table_and_summary_bucket_agreement'
        winners={winning_bucket(b,value) for value in values};record['candidate_source_winners']=sorted(winners)
        if len(winners)==1:
            record['source_winning_market_id']=next(iter(winners))
            record['source_winning_bucket_label']=next(x['bucket_label'] for x in b if x['market_id']==record['source_winning_market_id'])
        if len(winners)!=1:record['reasons'].append('table_summary_imply_different_winning_buckets')
        record['source_reconstructed']=not record['reasons']
        record['temperature_statistic_discrepancy']=parsed['summary_max_f'] is not None and parsed['summary_max_f']!=parsed['table_max_f']
        # Matching is evaluated only AFTER the rule/source reconstruction is fixed.
        gamma=[str(m['id']) for m in markets if float(array(m['outcomePrices'])[array(m['outcomes']).index('Yes')])==1]
        record['Gamma_winner']=gamma[0] if len(gamma)==1 else None
        if record['source_reconstructed'] and list(winners)!=gamma:record['reasons'].append('independent_source_does_not_match_Gamma')
        record['externally_verified']=not record['reasons']
    else:
        d=date.fromisoformat(row['event_date']);query=parse_qs(urlparse(source).query);query={k:v[0] for k,v in query.items()}
        query.update(history='yes',start=d.strftime('%Y%m%d'),end=d.strftime('%Y%m%d'),hourly='true',units='english_k')
        meta=request_file(source.split('?')[0],query,RAW/'weather'/f"{row['event_id']}_NOAA.html",offline)
        record['request']=meta;record['reasons'].append('original_hourly_table_data_not_available_in_static_HTML' if meta['ok'] else meta.get('error'))
        record['requires_browser_rendering_or_authorized_source_API']=True
    return record

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--offline',action='store_true');parser.add_argument('--stage',choices=['sources','prices','report'],default='sources');args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True);DATA.mkdir(parents=True,exist_ok=True)
    if args.stage=='sources':
        protect();frame=pd.read_csv(FRAME,dtype={'event_id':str},keep_default_na=False);pilot=select_pilot(frame);records=[]
        for row in pilot['slots']:
            if row.get('slot_missing'):continue
            try:record=verify(row,args.offline)
            except Exception as exc:record=dict(event_id=row['event_id'],regime=row['regime'],city=row['city'],event_date=row['event_date'],externally_verified=False,reasons=[str(exc)])
            records.append(record);write_json(DATA/'source_verification.json',records)
            print(row['event_id'],row['city'],row['event_date'],record['externally_verified'],record['reasons'],flush=True)
    elif args.stage=='prices':prices(args.offline)
    else:report()

def get_history(token,start,end,width,path,offline):
    points=[];cursor=None;seen=set();pages=[];complete=False
    for page in range(1,5):
        query=dict(token_id=token,start=start,end=end)
        if width:query['bucket_seconds']=width
        if cursor:query['cursor']=cursor
        meta=request_file('https://data-api.polymarket.com/v2/prices-history',query,path/f'page{page}.json',offline)
        pages.append(meta)
        if not meta['ok']:break
        body=read_json(ROOT/meta['body_path']);points.extend(body.get('data',[]));cursor=body.get('pagination',{}).get('next_cursor')
        if body.get('pagination',{}).get('has_more') is False:complete=True;break
        if not cursor or cursor in seen:break
        seen.add(cursor)
    return points,dict(token_id=token,start=start,end=end,requested_resolution=width,pages=pages,pagination_complete=complete,points=len(points),actual_resolutions=sorted({p['resolution_seconds'] for p in points}))

def pick(points,target,cap,age_minutes):
    eligible=[p for p in points if 0<=p['price']<=1 and 0<=p['resolution_seconds']<=cap and
        p['timestamp']+p['resolution_seconds']<=target and
        0<=target-p['timestamp']-p['resolution_seconds']<=
        (age_minutes if p['resolution_seconds']==10800 else min(age_minutes,30))*60]
    return max(eligible,key=lambda p:(p['timestamp']+p['resolution_seconds'],-p['resolution_seconds'])) if eligible else None

def prices(offline):
    from concurrent.futures import ThreadPoolExecutor
    slots=[r for r in read_json(OUT/'frozen_pilot.json')['slots'] if not r.get('slot_missing')]
    verified={r['event_id']:r['externally_verified'] for r in read_json(DATA/'source_verification.json')}
    histories=[];observations=[];tradeinfo=[];manifests=[]
    full_ids={next(r['event_id'] for r in slots if r['regime']==reg) for reg in ['WeatherUnderground_daily','NOAA_hourly_Temp_table_F']}
    regimes=[('5m_strict','300',300,30),('30m_strict','1800',1800,30),('3h_strict_end_freshness','10800',10800,30),('3h_aggregate_lag_feature','10800',10800,180),('default_grid_diagnostic','default',10800,180)]
    for row in slots:
        event=load_event(row);b=bounds(event['markets']);lookup={str(m['id']):m for m in event['markets']}
        b=sorted(b,key=lambda r:float('-inf') if r['bucket_low_f'] is None else r['bucket_low_f'])
        reference=datetime.combine(date.fromisoformat(row['event_date'])+timedelta(days=1),time(),ZoneInfo(CITY[row['city']][1])).timestamp()
        requests=[]
        for bucket in b:
            market=lookup[bucket['market_id']];labels=array(market['outcomes']);token=str(array(market['clobTokenIds'])[labels.index('Yes')])
            start=int(utc(market['createdAt']).timestamp())-300;end=int(utc(market['closedTime']).timestamp())+3600
            for name,width in [('default',None),('300',300),('1800',1800),('10800',10800)]:requests.append((bucket,token,market,start,end,name,width))
        def fetch(job):
            bucket,token,market,start,end,name,width=job
            points,meta=get_history(token,start,end,width,RAW/'prices'/row['event_id']/token/name,offline)
            return job,points,meta
        series={};complete_series={}
        with ThreadPoolExecutor(max_workers=3) as pool:
            for job,points,meta in pool.map(fetch,requests):
                bucket,token,market,start,end,name,width=job;series[(token,name)]=points
                complete_series[(token,name)]=meta['pagination_complete']
                manifests.append(dict(event_id=row['event_id'],market_id=bucket['market_id'],**meta))
                for p in points:histories.append(dict(event_id=row['event_id'],market_id=bucket['market_id'],token_id=token,request_mode=name,**p))
                if name!='default':continue
                # Requests are all complete before horizon selection below.
        for bucket in b:
            market=lookup[bucket['market_id']];labels=array(market['outcomes']);token=str(array(market['clobTokenIds'])[labels.index('Yes')]);created=utc(market['createdAt']).timestamp()
            for h in [48,24,12]:
                target=reference-h*3600
                for name,mode,cap,age in regimes:
                    point=pick(series[(token,mode)],target,cap,age) if target>=created and complete_series[(token,mode)] else None
                    status='usable_forecast_statistic' if point else 'market_not_created' if target<created else 'history_pagination_incomplete' if not complete_series[(token,mode)] else 'no_eligible_retained_observation'
                    observations.append(dict(event_id=row['event_id'],market_id=bucket['market_id'],token_id=token,city=row['city'],event_date=row['event_date'],source_regime=row['regime'],outcome_verified=verified.get(row['event_id'],False),
                        method=name,horizon=h,target_epoch=target,market_created_epoch=created,reference_epoch=reference,listed_buckets=len(b),status=status,
                        price=point['price'] if point else None,price_epoch=point['timestamp'] if point else None,resolution_seconds=point['resolution_seconds'] if point else None,
                        window_end_epoch=point['timestamp']+point['resolution_seconds'] if point else None,
                        window_end_age_minutes=(target-point['timestamp']-point['resolution_seconds'])/60 if point else None,
                        effective_window_end_horizon=(reference-point['timestamp']-point['resolution_seconds'])/3600 if point else None,
                        executable_quote=False))
        subset=b if row['event_id'] in full_ids else [b[len(b)//2]]
        conditions=[lookup[x['market_id']]['conditionId'] for x in subset]
        tokens={str(t) for x in subset for t in array(lookup[x['market_id']]['clobTokenIds'])}
        trades=[];cursor=None;pages=[];seen=set();complete=False
        for page in range(1,13):
            query=dict(condition=','.join(conditions),limit=500)
            if cursor:query['cursor']=cursor
            meta=request_file('https://data-api.polymarket.com/v2/trades',query,RAW/'trades'/f"{row['event_id']}_page{page}.json",offline);pages.append(meta)
            if not meta['ok']:break
            body=read_json(ROOT/meta['body_path']);trades.extend(body.get('data',[]));cursor=body.get('pagination',{}).get('next_cursor')
            if body.get('pagination',{}).get('has_more') is False:complete=True;break
            if not cursor or cursor in seen:break
            seen.add(cursor)
        mismatch=any(t.get('condition_id') not in conditions or str(t.get('token_id')) not in tokens for t in trades)
        epochs=[t['timestamp'] for t in trades];ordered=all(a>=b for a,b in zip(epochs,epochs[1:]))
        tradeinfo.append(dict(event_id=row['event_id'],source_regime=row['regime'],city=row['city'],event_date=row['event_date'],full_parent_scan=row['event_id'] in full_ids,children_scanned=len(subset),listed_buckets=len(b),records=len(trades),pages=len(pages),pagination_complete=complete,
            filter_mismatch=mismatch,newest_first_verified=ordered,earliest_epoch=min(epochs) if epochs else None))
        for bucket in subset:
            market=lookup[bucket['market_id']];labels=array(market['outcomes']);token=str(array(market['clobTokenIds'])[labels.index('Yes')])
            created=utc(market['createdAt']).timestamp()
            for h in [48,24,12]:
                target=reference-h*3600
                for method in ['last_trade_30m','trade_VWAP_30m','trade_VWAP_3h']:
                    width=10800 if method=='trade_VWAP_3h' else 1800
                    covered=(complete or bool(epochs) and ordered and min(epochs)<=target-width) and not mismatch
                    window=[t for t in trades if str(t.get('token_id'))==token and target-width<=t['timestamp']<target and 0<=float(t.get('price',-1))<=1 and float(t.get('size',0))>0] if covered and target>=created else []
                    point=None;tie=False
                    if window:
                        latest=max(t['timestamp'] for t in window);tail=[t for t in window if t['timestamp']==latest]
                        tie=len({float(t['price']) for t in tail})>1
                        if method=='last_trade_30m' and not tie:point=float(tail[0]['price'])
                        elif method.startswith('trade_VWAP'):point=sum(float(t['price'])*float(t['size']) for t in window)/sum(float(t['size']) for t in window)
                    status='usable_forecast_statistic' if point is not None else 'market_not_created' if target<created else 'trade_window_not_fully_retrieved' if not covered else 'ambiguous_last_trade_second' if tie and method=='last_trade_30m' else 'no_recent_YES_trade'
                    observations.append(dict(event_id=row['event_id'],market_id=bucket['market_id'],token_id=token,city=row['city'],event_date=row['event_date'],source_regime=row['regime'],outcome_verified=verified.get(row['event_id'],False),method=method,horizon=h,target_epoch=target,reference_epoch=reference,
                        market_created_epoch=created,listed_buckets=len(b),status=status,price=point,price_epoch=latest if point is not None else None,resolution_seconds=0 if method=='last_trade_30m' else width,
                        measurement_window_start=target-width,measurement_window_end=target,
                        trade_window_complete=covered,trades_in_window=len(window),full_parent_trade_scan=row['event_id'] in full_ids,executable_quote=False))
        write_json(DATA/'history_manifest.json',manifests);pd.DataFrame(tradeinfo).to_csv(OUT/'trade_scan_coverage.csv',index=False)
        pd.DataFrame(observations).to_csv(DATA/'price_horizon_observations.csv',index=False)
        print('Price pilot',row['event_id'],row['event_date'],'history requests',len(requests),'trades',len(trades),'complete',complete,flush=True)
    import gzip
    with gzip.open(DATA/'pilot_history.csv.gz','wt') as handle:pd.DataFrame(histories).to_csv(handle,index=False)

def md(frame):
    rows=[list(frame.columns)]+frame.astype(str).values.tolist()
    return '\n'.join(['| '+' | '.join(rows[0])+' |','| '+' | '.join(['---']*len(rows[0]))+' |']+['| '+' | '.join(r)+' |' for r in rows[1:]])

def rule_subregime(text):
    unit='F' if re.search(r'in degrees Fahrenheit on|range in whole degrees Fahrenheit',text) else 'C' if re.search(r'in degrees Celsius on|range in whole degrees Celsius',text) else 'unit_unparsed'
    selector='NOAA_hourly_table' if 'Show Hourly Data' in text else 'routine_METAR_Tremark' if 'hourly temperature remark' in text else 'explicit_daily_observations' if 'Daily Observations' in text else 'generic_daily_max'
    cutoff='first_nextday' if re.search(r'first (?:data ?point|METAR observation)',text,re.I) else 'source_finalized' if 'finalized' in text else 'cutoff_unparsed'
    return '/'.join([selector,unit,cutoff,'7day_exception' if 'seven (7)' in text else 'ordinary_corrections'])

def coverage(frame,verification,obs):
    f=frame.copy();f['in_frozen_date_scope']=f.event_date.ne('')&f.event_date.le('2026-11-12')
    rules={}
    for chunk in pd.read_csv(ROOT/'data/processed/weather_research_v3/market_sampling_frame.csv',usecols=['event_id','rules'],dtype=str,keep_default_na=False,chunksize=20000):
        for eid,text in chunk.drop_duplicates('event_id')[['event_id','rules']].itertuples(index=False,name=None):
            if eid not in rules:rules[eid]=rule_subregime(text)
    f['rule_subregime']=f.event_id.map(rules).fillna('unparsed')
    f['year']=f.event_date.str[:4].where(f.event_date.ne(''),'unknown')
    f['month']=f.event_date.str[:7].where(f.event_date.ne(''),'unknown')
    def season(s):
        if not s:return 'unknown'
        month=int(s[5:7]);return 'DJF' if month in [12,1,2] else 'MAM' if month<=5 else 'JJA' if month<=8 else 'SON'
    f['quarter']=f.event_date.map(season);f['region']=f.city.map(lambda x:CITY.get(x,('international_unvalidated',''))[0])
    f['season_year']=f.event_date.map(lambda s:str(int(s[:4])+(s[5:7]=='12')) if s else 'unknown')
    f['station_known']=f.station_id.ne('');f['date_known']=f.event_date.ne('')
    structural=f.version.eq('v1')&f.in_frozen_date_scope&f.city.isin(CITY)&f.closed.eq(True)&f.all_children_uma_resolved.eq(True)&f.Gamma_unique_winner.eq(True)&f.mutually_exclusive_exhaustive_F.eq(True)&f.duplicate_group_size.eq(1)&~f.exclusion_reasons.str.contains('inconsistent_child_rules_or_sources',regex=False)
    f['US_structural_candidate']=structural
    passed={r['event_id'] for r in verification if r.get('externally_verified')}
    f['new_pilot_verified']=f.event_id.isin(passed)
    f['prior_verified']=f.externally_verified.eq(True)
    f['prior_full_5m_parent']=f.price_coverage_status.eq('complete_independent_YES_NO_at_48_24_12')
    probed=set(obs.event_id.astype(str));f['pilot_price_probed']=f.event_id.isin(probed)
    old_probes=pd.read_csv(ROOT/'reports/weather_research_v3/historical_age_probes.csv',dtype={'event_id':str})
    f['prior_token_probe']=f.event_id.isin(old_probes.event_id)
    coarse=set(old_probes.loc[old_probes.returned_resolutions_json.map(lambda s:any(x>300 for x in json.loads(s))),'event_id'])
    fine=set(old_probes.loc[old_probes.returned_resolutions_json.map(lambda s:any(0<x<=300 for x in json.loads(s))),'event_id'])
    f['coarse_token_probe']=f.event_id.isin(coarse);f['fine_token_probe']=f.event_id.isin(fine)
    f['price_unprobed']=~(f.prior_full_5m_parent|f.pilot_price_probed|f.price_coverage_status.eq('cached')|f.prior_token_probe)
    full=obs.assign(usable=obs.status.eq('usable_forecast_statistic')).groupby(['event_id','method','horizon']).agg(usable=('usable','sum'),listed=('listed_buckets','first')).reset_index()
    for method,field in [('5m_strict','pilot_complete_5m_any_horizon'),('30m_strict','pilot_complete_30m_any_horizon'),('3h_strict_end_freshness','pilot_complete_3h_strict_any_horizon'),('3h_aggregate_lag_feature','pilot_complete_3h_lag_feature_any_horizon')]:
        ids=set(full.loc[full.method.eq(method)&full.usable.eq(full.listed),'event_id'].astype(str));f[field]=f.event_id.isin(ids)
    levels=[('month_region_regime',['month','region','source_regime','rule_subregime','version','in_frozen_date_scope']),('year_season_regime',['season_year','quarter','source_regime','rule_subregime','version','in_frozen_date_scope']),('month_city_station',['month','city','station_id','source_regime','rule_subregime','version','in_frozen_date_scope'])]
    tables=[]
    for level,keys in levels:
        group=f.groupby(keys,dropna=False)
        t=group.agg(available_parent_events=('event_id','size'),distinct_dates=('event_date',lambda x:x[x.ne('')].nunique()),cities=('city','nunique'),known_stations=('station_id',lambda x:x[x.ne('')].nunique()),
            missing_station_parent_events=('station_known',lambda x:(~x).sum()),structurally_eligible_US=('US_structural_candidate','sum'),prior_verified_outcomes=('prior_verified','sum'),new_pilot_verified_outcomes=('new_pilot_verified','sum'),
            prior_full_5m_parents=('prior_full_5m_parent','sum'),pilot_price_probed_parents=('pilot_price_probed','sum'),unprobed_price_parents=('price_unprobed','sum'),
            prior_fine_token_probe_parents=('fine_token_probe','sum'),prior_coarse_token_probe_parents=('coarse_token_probe','sum'),
            pilot_complete_5m_any_horizon=('pilot_complete_5m_any_horizon','sum'),pilot_complete_30m_any_horizon=('pilot_complete_30m_any_horizon','sum'),
            pilot_complete_3h_strict_any_horizon=('pilot_complete_3h_strict_any_horizon','sum'),pilot_complete_3h_lag_feature_any_horizon=('pilot_complete_3h_lag_feature_any_horizon','sum')).reset_index()
        t['aggregation_level']=level;tables.append(t)
    pd.concat(tables,ignore_index=True).to_csv(OUT/'historical_coverage_matrix.csv',index=False)
    f.to_csv(DATA/'candidate_coverage_annotations.csv',index=False)
    potential=f[structural].groupby('source_regime').agg(parent_events=('event_id','size'),distinct_dates=('event_date','nunique'),cities=('city','nunique'),first=('event_date','min'),last=('event_date','max')).reset_index()
    potential.to_csv(OUT/'US_candidate_upper_bounds.csv',index=False)
    months=f[f.in_frozen_date_scope].groupby(['month','source_regime','version']).agg(parent_events=('event_id','size'),distinct_dates=('event_date','nunique'),cities=('city','nunique'),prior_verified=('prior_verified','sum')).reset_index()
    months.to_csv(OUT/'monthly_source_summary.csv',index=False)
    return f,potential,full

def no_trade_diagnostic():
    scans=pd.read_csv(OUT/'trade_scan_coverage.csv',dtype={'event_id':str});slots={r['event_id']:r for r in read_json(OUT/'frozen_pilot.json')['slots'] if not r.get('slot_missing')};records=[]
    for _,scan in scans.iterrows():
        row=slots[scan.event_id];event=load_event(row);b=sorted(bounds(event['markets']),key=lambda x:float('-inf') if x['bucket_low_f'] is None else x['bucket_low_f']);subset=b if scan.full_parent_scan else [b[len(b)//2]]
        trades=[]
        paths=[p for p in (RAW/'trades').glob(scan.event_id+'_page*.json') if re.fullmatch(scan.event_id+r'_page\d+',p.stem)]
        for path in sorted(paths,key=lambda p:int(p.stem.split('page')[-1])):trades.extend(read_json(path).get('data',[]))
        reference=datetime.combine(date.fromisoformat(row['event_date'])+timedelta(days=1),time(),ZoneInfo(CITY[row['city']][1])).timestamp()
        for bucket in subset:
            market=next(m for m in event['markets'] if str(m['id'])==bucket['market_id']);labels=array(market['outcomes']);token=str(array(market['clobTokenIds'])[labels.index('No')])
            for horizon in [48,24,12]:
                target=reference-horizon*3600;covered=(scan.pagination_complete or scan.newest_first_verified and pd.notna(scan.earliest_epoch) and scan.earliest_epoch<=target-1800) and not scan.filter_mismatch
                available=[t for t in trades if str(t.get('token_id'))==token and target-1800<=t['timestamp']<target] if covered else []
                records.append(dict(event_id=scan.event_id,market_id=bucket['market_id'],token_id=token,horizon=horizon,full_parent_scan=scan.full_parent_scan,listed_buckets=scan.listed_buckets,window_retrieved=covered,recent_NO_trades=len(available),usable_NO_trade_statistic=bool(available),executable_quote=False))
    pd.DataFrame(records).to_csv(OUT/'NO_trade_feasibility.csv',index=False)

def report():
    frame=pd.read_csv(FRAME,dtype={'event_id':str},keep_default_na=False)
    verification=read_json(DATA/'source_verification.json');obs=pd.read_csv(DATA/'price_horizon_observations.csv',dtype={'event_id':str,'token_id':str,'market_id':str})
    f,potential,full=coverage(frame,verification,obs);no_trade_diagnostic()
    usable=obs.status.eq('usable_forecast_statistic');obs['usable']=usable
    summaries=[]
    for (regime,method,h),g in obs.groupby(['source_regime','method','horizon']):
        grouped=g.groupby('event_id').agg(usable=('usable','sum'),listed=('listed_buckets','first'),verified=('outcome_verified','first'))
        complete=grouped.usable.eq(grouped.listed)
        summaries.append(dict(source_regime=regime,method=method,horizon=h,parents_probed=g.event_id.nunique(),any_price_parents=int(grouped.usable.gt(0).sum()),complete_parent_vectors=int(complete.sum()),verified_and_complete=int((complete&grouped.verified).sum()),usable_contracts=int(g.usable.sum())))
    summary=pd.DataFrame(summaries);summary.to_csv(OUT/'price_feasibility_summary.csv',index=False)
    # Price-source effects only: Delta(y-p)=-Delta p for the same contract.
    # No trading signal, return, PnL or cohort is selected/evaluated.
    wide=obs[usable].pivot(index=['event_id','market_id','token_id','horizon'],columns='method',values='price');diff=[]
    for first,last in [('5m_strict','30m_strict'),('30m_strict','3h_aggregate_lag_feature'),('default_grid_diagnostic','3h_aggregate_lag_feature'),('30m_strict','last_trade_30m'),('last_trade_30m','trade_VWAP_30m')]:
        if first not in wide or last not in wide:continue
        pair=wide[[first,last]].dropna();delta=pair[last]-pair[first]
        diff.append(dict(first=first,second=last,matched_contract_horizons=len(pair),parents=pair.index.get_level_values('event_id').nunique(),mean_price_delta=delta.mean(),median_absolute_delta=delta.abs().median(),maximum_absolute_delta=delta.abs().max(),mean_residual_delta=-delta.mean()))
    diffs=pd.DataFrame(diff);diffs.to_csv(OUT/'price_source_measurement_differences.csv',index=False)
    vectors=obs[usable&obs.method.isin(['5m_strict','30m_strict','3h_strict_end_freshness','3h_aggregate_lag_feature'])].groupby(['event_id','method','horizon']).agg(n=('price','size'),listed=('listed_buckets','first'),sum_YES=('price','sum'),min_window_end=('window_end_epoch','min'),max_window_end=('window_end_epoch','max'),max_effective_horizon=('effective_window_end_horizon','max')).reset_index()
    vectors['complete']=vectors.n.eq(vectors.listed);vectors['same_window_end']=vectors.max_window_end.eq(vectors.min_window_end)
    vectors.to_csv(OUT/'parent_vector_diagnostics.csv',index=False)
    rows=[]
    for r in verification:
        row={k:v for k,v in r.items() if k!='request'};row['reasons']=';'.join(r.get('reasons',[]));row['candidate_source_winners']=';'.join(r.get('candidate_source_winners',[]));rows.append(row)
    pd.DataFrame(rows).to_csv(OUT/'source_verification_ledger.csv',index=False)
    pd.DataFrame([r for r in rows if r['externally_verified']]).to_csv(DATA/'verified_historical_event_records.csv',index=False)
    write_reports(f,potential,verification,summary,diffs,obs,vectors)
    archived=obs[usable&~obs.method.str.startswith(('last_trade','trade_VWAP'))]
    assert (archived.price_epoch+archived.resolution_seconds<=archived.target_epoch).all()
    assert archived[archived.resolution_seconds.lt(10800)].window_end_age_minutes.le(30).all()
    assert archived.window_end_age_minutes.between(0,180).all()
    traded=obs[usable&obs.method.str.startswith(('last_trade','trade_VWAP'))]
    assert traded.price_epoch.lt(traded.target_epoch).all() and traded.trade_window_complete.eq(True).all()
    before=read_json(OUT/'protected_inputs.json');changed=[name for name,digest in before.items() if not (ROOT/name).exists() or sha256(ROOT/name)!=digest]
    if changed:raise RuntimeError(f'Original inputs changed: {changed[:5]}')
    write_json(OUT/'validation.json',dict(original_files_unchanged=True,protected_files=len(before),pilot_parents=len(verification),verified_parents=sum(r['externally_verified'] for r in verification),
        no_strategy_run=True,no_main_panel_modified=True,no_lookahead_and_no_stale_tick_checks_passed=True,
        source_verification_scope='retrospective original-source bucket agreement, not historical publication/correction state',
        output_hashes={p.name:sha256(p) for p in OUT.iterdir() if p.suffix in ['.md','.csv']}))
    print('Coverage, pilot, pricing and expansion reports written; original files unchanged.',flush=True)

def write_reports(f,potential,verification,summary,diffs,obs,vectors):
    us=f[f.US_structural_candidate];wu=us[us.source_regime.eq('WeatherUnderground_daily')]
    daily=wu.groupby('event_date').region.nunique();diverse=set(daily[daily.ge(3)].index)
    multi=wu[wu.event_date.isin(diverse)]
    # Freeze a concrete, outcome-independent 150-date fallback. No downloads.
    dates=pd.DataFrame({'event_date':sorted(diverse)})
    dates['month']=dates.event_date.str[:7]
    counts=dates.groupby('month').size();budget=min(150,len(dates));ideal=counts*budget/len(dates);allocation=np.floor(ideal).astype(int)
    ranking=pd.DataFrame({'remainder':ideal-allocation,'month':counts.index}).reset_index(drop=True).sort_values(['remainder','month'],ascending=[False,True])
    for month in ranking['month'].iloc[:budget-int(allocation.sum())]:allocation.loc[month]+=1
    rng=np.random.default_rng(20261114);chosen=[]
    for month,g in dates.groupby('month',sort=True):
        indices=rng.choice(g.index,size=int(allocation.loc[month]),replace=False)
        selected=g.loc[indices].copy();selected['eligible_dates_in_month']=int(counts.loc[month]);selected['sampled_dates_in_month']=int(allocation.loc[month]);selected['inclusion_probability']=allocation.loc[month]/counts.loc[month];chosen.append(selected)
    selected_dates=pd.concat(chosen).sort_values('event_date')
    inspected={r['event_date'] for r in verification}|set(pd.read_csv(ROOT/'reports/weather_research_v3/historical_age_probes.csv').event_date)
    selected_dates['inspected_feasibility_date']=selected_dates.event_date.isin(inspected)
    selected_dates.to_csv(OUT/'proposed_150_date_sample.csv',index=False)
    selected_parents=multi.merge(selected_dates,on='event_date',validate='many_to_one',suffixes=('','_sampling'))
    selected_parents['inverse_inclusion_weight']=1/selected_parents.inclusion_probability
    selected_parents[['event_id','event_date','city','station_id','region','rule_subregime','inclusion_probability','inverse_inclusion_weight','inspected_feasibility_date']].to_csv(OUT/'proposed_parent_sample.csv',index=False)
    details=[]
    for r in verification:
        details.append(dict(event_id=r['event_id'],city=r['city'],date=r['event_date'],regime=r['regime'],station=r.get('station_id',''),
            table_F=r.get('table_max_f',''),summary_F=r.get('summary_max_f',''),verified=r['externally_verified'],reason=';'.join(r.get('reasons',[])) or 'passed'))
    detail=pd.DataFrame(details)
    feasibility=[]
    for regime in ['WeatherUnderground_daily','NOAA_hourly_Temp_table_F']:
        group=[r for r in verification if r['regime']==regime];passed={r['event_id'] for r in group if r['externally_verified']}
        complete=summary[summary.source_regime.eq(regime)]
        vector_ids={method:set(vectors.loc[vectors.event_id.isin({r['event_id'] for r in group})&vectors.method.eq(method)&vectors.complete,'event_id']) for method in ['5m_strict','30m_strict','3h_aggregate_lag_feature']}
        feasibility.append(dict(source=regime,examined=len(group),verified=len(passed),full_5m_any_h=len(vector_ids['5m_strict']),full_30m_any_h=len(vector_ids['30m_strict']),full_3h_lag_any_h=len(vector_ids['3h_aggregate_lag_feature']),verified_and_full_3h_any_h=len(passed&vector_ids['3h_aggregate_lag_feature'])))
    feasible=pd.DataFrame(feasibility);feasible.to_csv(OUT/'source_regime_feasibility.csv',index=False)
    (OUT/'diversified_sampling_plan.md').write_text(f'''# Diversified historical sampling plan — 14 November 2026

## Frame and estimands

Reuse the immutable 13,781-parent V3 inventory, ending the historical collection period on 12 November 2026. The original 147-event study remains unchanged. Census completion applies to the documented title-filtered keyset query, not every conceivable legacy naming convention. Six candidates have ambiguous/missing dates and remain in the frame. Calendar seasons are DJF/MAM/JJA/SON; these are not global summer/winter labels. Our initial verification pilot is US-only.

The structurally eligible US upper bounds are:

{md(potential)}

Structural means V1, dated, resolved child statuses, complete disjoint Fahrenheit buckets, unique binary reported payout, explicit station and no unresolved duplicate-parent ambiguity. It does **not** mean externally verified or usable prices. Winning bucket identity, residual, trading profit, historical price availability and winning-longshot counts do not determine which candidates are attempted.

## Preferred collection: source verification census first

Within the Weather Underground family there are {len(wu):,} structurally eligible US parents on {wu.event_date.nunique()} dates. There are **{len(diverse)} dates with at least three US regions**, containing {len(multi):,} candidate parents. Attempt every source page in that diversified stratum before selecting on prices. Retain a separate long NYC time series outside those multi-region dates. Keep source finalization versus first-next-day cutoffs, station changes, generic versus explicit-table rules and correction clauses as sub-regime fields. A shared website does not prove identical rules.

This multi-city window primarily covers winter, spring and summer. Earlier US autumn coverage is geographically concentrated, and later multi-city autumn uses different NOAA/METAR rules. Do not claim a balanced four-season experiment or attribute source-era changes to seasons. A source-stable multi-city study plus a separate longer single-station seasonal comparison is more defensible than silently pooling them.

## If a census is too costly

Freeze a budget of 150 calendar dates, sampled without replacement across year-month strata with seed 20261114, after listing eligible dates and without using outcome/performance values in selection. Pilot outcomes have already been inspected and are flagged. Allocate proportionally to eligible date counts, recording N_month and n_month and each date's inclusion probability n_month/N_month. Take **all eligible parents/cities** on a sampled date; every parent inherits the date inclusion probability. If equal-month allocation is preferred, document unequal probabilities and use design weights for population summaries. This is a date-cluster sample, not independent random buckets. No replacement for source failures, missing histories or unprofitable results.

The fallback selection is now concretely saved: **{len(selected_dates)} dates and {len(selected_parents):,} parent candidates**, with probabilities and inverse weights. Allocation uses proportional largest remainders with calendar-month tie-breaking; sampled dates are then drawn without replacement. No records in that proposed sample were newly downloaded here. Inspected feasibility dates remain flagged across all cities and cannot be called untouched evaluation dates.

Sampling weights correct the planned date draw, not source-verification failures or nonrandom missing-price selection. Keep those nonresponse denominators and do not treat inverse inclusion weights as a remedy for archive attrition.

## Development, validation and replication

Proposed chronological development ends 31 March 2026; validation is April–May; retrospective replication is June–22 August. Keep complete parents and all same-date cities in one partition, including all horizons and YES/NO contracts. Entire feasibility-pilot dates and previous price-probe dates are marked inspected across every city and excluded from claims of uninspected evaluation. Historical replication is not a pristine final holdout: later October–November data and existing literature already motivated the hypotheses. Genuine prospective confirmation requires a separately frozen future period and contemporaneous quotes. Adjacent November collection is not the main expansion route.

## Bounded pilot actually frozen and run

`frozen_pilot.json` selected eight Weather Underground and four NOAA slots by uniform random event within the predeclared source/month/city strata. There were no substitutions. Conditional slot probabilities are saved; these are not population inclusion probabilities for all US events because the feasibility strata themselves were chosen deliberately. Source verification was attempted before price retrieval; prices were examined for all twelve, including failures. No trading rule, strategy return or model was run to choose dates, stations, source eras or price regimes.
''')
    (OUT/'older_source_verification_pilot.md').write_text(f'''# Original-source verification pilot

The public Weather Underground history URL returns a server-rendered observation table, station/date/timezone attributes and daily high/low summary **without an API key**. This succeeds where the previous audit stopped. We save the original HTML and request metadata, parsed source table, rule text, bucket definitions and decision reasons. These historical records remain separate from the original V3 panel.

{md(detail)}

Six of eight WU events pass a conservative retrospective source check. These six dates span 2025–2026, five stations/US regions, and northern winter/spring/summer. Station, date, timezone, Fahrenheit units, rule-defined buckets and reported winner were checked. Source interpretation is fixed before comparison with Gamma. Generic all-times wording must yield the same bucket from both the observation-table maximum and the displayed daily high; an explicitly named table would use that table. A source field is never selected because it agrees with Gamma.

Los Angeles April 2 has matching table/summary high but the table ends at 20:53 local. It fails the predeclared conservative day-edge guard, which is a verification policy rather than a clause in the market rule. It remains excluded, not called a proven bad resolution. Miami August 5 shows 89°F in the table and 90°F in the summary, implying different buckets; we do not resolve the ambiguity by selecting Gamma's answer. Denver April 12 uses **KBKF**, not KDEN; table 73°F and summary 77°F both imply the same upper-tail bucket, so its bucket is robust to that discrepancy even though its exact daily maximum is not established by the table alone. Sparse tables and disagreements remain flagged.

No NOAA event is verified in this run. All four original hourly-viewer pages return static HTML without the historical observation table. The actual viewer's JavaScript, cached in V3, shows historical requests, Fahrenheit rounding and ASOS/METAR/SPECI selection that differ from the routine-METAR validator. Current client code does not prove historical behavior. A rendered historical hourly table/export or properly authorized source access is needed; the available browser tool reported no browsers. We do not harvest embedded tokens or substitute IEM/METAR data and declare it equivalent to the named NOAA table.

All passes mean **present-day original-source historical bucket agreement**, not reconstruction of source publication/correction state at the original settlement cutoff. WU rules themselves differ between source-finalized and first-next-day-report eras. Historical GUI changes, omitted reports and revisions remain limitations. Exact knowability/reporting times and on-chain settlement are unverified. Station-local midnight remains a pre-specified calendar reference, not an inferred first-knowability time.

Per-regime source/price gates:

{md(feasible)}

The price columns count complete YES bucket sets at **at least one** candidate horizon. They do not imply all three horizons, NO-side coverage, executable asks or net-return feasibility. Unsupported candidates are preserved in the source ledger and original frame; only the six passing records appear in `verified_historical_event_records.csv`.

Expected yield is not reliably estimable from these small, deliberately chosen feasibility strata. Treat six source passes as a measured lower bound and the candidate counts as upper bounds, not as a success-rate extrapolation. WU is worth expanding; NOAA is worth a separate source-table retrieval effort but should not delay WU collection or enter the verified panel yet.
''')
    brief=summary[summary.method.isin(['5m_strict','30m_strict','3h_strict_end_freshness','3h_aggregate_lag_feature'])].copy()
    delta=diffs.copy()
    for col in ['mean_price_delta','median_absolute_delta','maximum_absolute_delta','mean_residual_delta']:
        if col in delta:delta[col]=(100*delta[col]).round(4)
    (OUT/'historical_price_feasibility.md').write_text(f'''# Historical price reconstruction and alternative estimands

All YES buckets in the twelve frozen parents were queried using default, explicit 300-, 1,800- and 10,800-second histories. Default coarsening is not proof fine data are absent: explicit five-minute requests recover eligible grids in three recent NOAA pilots. Their outcomes still are not source-verified. Successful pagination is distinct from retained fidelity. Requests, empty bodies, actual resolution and full retrieved series are preserved.

## Four distinct archived-price regimes

1. **5m_strict:** explicit 300-second request; window <=300 seconds and at most 30 minutes since its conservative end.
2. **30m_strict:** explicit 1,800-second request; window <=1,800 seconds, same 30-minute end-age guard. This is a wider-window forecast statistic, not the old five-minute observation.
3. **3h_strict_end_freshness:** closed <=3h window with the original <=30-minute end-age guard. UTC grid alignment makes coverage city/timezone dependent.
4. **3h_aggregate_lag_feature:** a closed three-hour window ending no more than three hours before the nominal checkpoint. Record the actual window and effective time to local midnight. **This is a lagged aggregate feature, not a contemporaneous checkpoint quote or fill.** Zero-resolution ticks/finer points must still be <=30 minutes old; we never allow a stale exact tick merely because a three-hour aggregate is permitted.

Always require timestamp + resolution <= target. No future window, interpolation, automatic YES normalization or stale last-price fill is used. Five-minute outcomes and coarse-feature outcomes remain separate. The provider's exact archive-price statistic and publication latency are not established. A complete vector can still have different window ends across tokens; `parent_vector_diagnostics.csv` flags common-window alignment and sums. A complete vector does not automatically mean a coherent probability distribution.

In this pilot all 23 complete coarse vectors share a common window end within the parent, but their summed YES prices range from 0.844 to 1.1705. Across selected three-hour features the median window-end lag is one hour, with range zero to three hours. These are reported measurement/quality diagnostics, not automatic exclusions or executable-arbitrage claims.

{md(brief)}

## Timestamped trades

All scans completed within the pilot's twelve-page cap. The first frozen WU and NOAA event were scanned across all child conditions; the other ten probe one middle bucket, selected by bucket order, not price or outcome. Filter membership and newest-first ordering are checked. A window is eligible only when the complete scan or ordered pagination establishes retrieval through its lower bound.

Last-trade prices require a YES execution strictly before the target and within 30 minutes. Tied latest-second prices are marked ambiguous. Separately calculate share-weighted VWAP over the past 30 minutes and an exploratory past-three-hour window. VWAP is a **window statistic**, never an instantaneous executable price. The three-hour VWAP diagnostic was added to assess aggregation without stale-price substitution, not because any strategy succeeded. Sparse recent trades limit full-parent vectors; spot checks are not counted as complete parent coverage. NO trade-window availability is reported separately. No NO asks are inferred from YES prices.

The oldest frozen pilot, **27 February 2025**, has independently matched WU outcome data and complete lag-aware coarse archive vectors. Some contracts also have recent matched executions, but a full checkpoint YES/NO trading portfolio is not established there. Old archive gaps are not inactivity: for example, the Seattle January pilot has recent trades despite failing archived-vector coverage. This is evidence for trade reconstruction, not permission to fill absent contracts with old quotes.

For the two full-parent trade scans, recent NO executions at the 12h target cover only 3/7 buckets in the February NYC event and 6/11 in the August Atlanta event. The other ten are spot checks, not full scans. Therefore **no oldest complete fresh-trade YES/NO strategy panel has been demonstrated**. Outcome verification and coarse YES-feature availability reach February 2025; historical execution-aware profitability remains unestablished in every period.

## Quantified measurement sensitivity, not a strategy search

For matched token/horizon records, the table below reports second minus first price. All differences are percentage points. For fixed outcome y, the residual difference is exactly negative price difference. The same identity would describe a one-share YES gross-payoff difference **if** those prices were assumed as entries; it is not an observed return or an executable backtest. No signals, profitable dates or winning sources were selected. Parent counts and repeated contract-horizon counts are reported to prevent false independence.

{md(delta)}

These comparisons differ in information window, grid phase and trade weighting. We do not interpret a difference as evidence that one source is more calibrated. An actual backtest comparison would need a predeclared signal, common support, separate NO prices and identical cost assumptions; historical executable net profitability remains unestablished in every period. The pilot therefore does not report strategy returns.

UTC grid phase and daylight-saving changes make coarse window lags vary across cities and seasons. Use recorded effective hours, or separately studied local-reference-aligned trade windows, rather than treating every nominal 12h label as the same information time. A coarse archive feature can be available at a later decision time without its value being an available entry price at that time.

Official references: [price history and retention](https://docs.polymarket.com/market-data/prices-order-books), [public trade records](https://docs.polymarket.com/market-data/public-analytics). Raw API timestamps/resolutions, not requested labels, determine eligibility.
''')
    (OUT/'recommended_expansion_path.md').write_text(f'''# Recommended expansion path

**Hundreds of geographically diverse, independently dated outcome-verified events now look realistically achievable through Weather Underground. Hundreds of complete, precisely timed trading observations are not yet demonstrated.** The earlier five-minute-only/source-access assessment was too restrictive: original WU tables are publicly retrievable and three-hour archive features survive back to 2025 in this pilot.

## Evidence and bounds

- WU: {len(wu):,} structurally eligible US parents on {wu.event_date.nunique()} dates. {len(diverse)} dates have >=3 regions, containing {len(multi):,} parent candidates. Six of eight sampled outcomes pass strict retrospective verification; four of those six have a complete coarse archive vector at some horizon. These selected strata are too small/nonrepresentative to turn 6/8 or 4/8 into a population success rate or power calculation. The verified lower bound is six new events on six dates; the structural upper bound is not a promised usable sample.
- NOAA hourly table: 660 US structural candidates on 60 dates; zero of four source attempts verified, although their price archives are often adequate. A feasible verified yield cannot currently be estimated. Hold this regime outside the verified panel until original historical tables can be obtained and parsed correctly. It cannot alone supply 100–200 dates.
- Existing routine-METAR cohort: preserve it as a recent distinct regime. Adding adjacent November dates or same-date cities is not our main path to seasonal evidence.

## Next collection stage, after review of this pilot

Prefer a **source-page census of the diversified WU stratum**, recording every failure, sub-regime, station and source discrepancy before expensive price collection. The concrete fallback is {len(selected_dates)} stratified calendar dates and {len(selected_parents):,} parent candidates, with saved probabilities. That is the source-attempt budget, not a promise of usable portfolios. Do not backfill failures or choose dates with winning longshots. Maintain both source-only and joint source/price denominators.

For the long historical analysis, predeclare the closed-window three-hour feature as a separate estimand and retain actual horizons; use 30-minute and five-minute cohorts where measured support exists. Add transaction-window reconstruction for the same frozen events, reporting recent-trade selection and missing tails. Do not widen last-trade freshness until a desired result appears. Test a common-window parent vector or a clearly conditional traded-contract panel rather than quietly treating incomplete vectors as complete.

Use the long NYC series to study additional seasons within one station; use the multi-city WU period for geography and winter/spring/summer. Autumn/source-era confounding remains unresolved and must not be presented as a clean four-season comparison. NOAA is worth a separate retrieval effort because it could add a distinct autumn regime, but is not the fastest first route to hundreds of dates.

No bulk collection, new model, trading-strategy evaluation, regression, figure or decomposition was performed in this pilot. The original V3 sample, reports and scripts remain unchanged. Retrospective original-source agreement does not prove exact historical publication state, and archived/trade prices do not establish executable asks or net returns.
''')
    (OUT/'README.md').write_text('''# Reproduce the historical diversification pilot

From the repository root:

```bash
source .venv/bin/activate
python scripts/weather_history_diversification.py --stage sources --offline
python scripts/weather_history_diversification.py --stage prices --offline
python scripts/weather_history_diversification.py --stage report
python -m unittest discover -s tests
```

Omit --offline only for missing pilot caches. The frozen twelve-event selection is not expanded automatically. Raw source HTML, API response bodies (including empty pages), exact request metadata and rule evidence are separate from processed tables. The original V3 sampling frame is read-only. `historical_coverage_matrix.csv` has three aggregation levels; do not sum across levels. Future/unknown-date candidates remain separately labeled by in_frozen_date_scope. Parsed station identifiers are not automatically validated stations. Quarter labels are calendar DJF/MAM/JJA/SON, not globally comparable meteorological seasons. December belongs to the following season_year for the DJF grouping.

The matrix separates existing verified/fine-price parents, new source passes, complete-parent pilot price coverage and prior single-token probes. Unprobed means unknown, not missing/inactive. Pilot coverage at one horizon does not imply all horizons or NO-side/executable coverage. Parent/date relationships and same-day city dependence remain intact. No strategy returns were evaluated, and six newly verified source records are not appended to the existing research panel.
''')

if __name__=='__main__':main()
