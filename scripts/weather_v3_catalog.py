"""Exhaustive keyset discovery and an explicit, non-performance-based ledger."""
import argparse
import hashlib
import json
import re
from datetime import datetime
from urllib.parse import urlparse,parse_qs
import pandas as pd
from weather_common import ROOT,GAMMA,read_json,write_json,request_file,array
from weather_validate_observations import supported_rules
from weather_extract import parse_bucket,exhaustive_buckets

OUT=ROOT/'reports/weather_research_v3'
RAW=ROOT/'data/raw/weather_research_v3'
DATA=ROOT/'data/processed/weather_research_v3'
END='2026-11-12'
STATIONS={'NYC':('KLGA','America/New_York'),'Miami':('KMIA','America/New_York'),
 'Chicago':('KORD','America/Chicago'),'Denver':('KDEN','America/Denver'),
 'Seattle':('KSEA','America/Los_Angeles'),'Los Angeles':('KLAX','America/Los_Angeles'),
 'Atlanta':('KATL','America/New_York'),'Dallas':('KDFW','America/Chicago'),
 'Phoenix':('KPHX','America/Phoenix')}

def regime(source,rules):
    if urlparse(source).hostname=='aviationweather.gov' and supported_rules(rules):return 'routine_METAR_F_explicit'
    if 'weather.gov/wrh/timeseries' in source and 'Show Hourly Data' in rules:return 'NOAA_hourly_Temp_table_F'
    if 'wunderground.com' in source:return 'WeatherUnderground_daily'
    return 'unimplemented_or_other'

def source_from_rules(field,rules):
    if field:return field,'resolutionSource_field'
    urls=re.findall(r'https?://(?:www\.)?(?:wunderground\.com|weather\.gov|aviationweather\.gov)/[^\s<>]+',rules)
    urls=list(dict.fromkeys(u.rstrip('.,;)') for u in urls))
    return (urls[0],'explicit_rule_URL') if len(urls)==1 else ('','missing_or_ambiguous_rule_URL')

def date_from_rules(event_date,rules):
    found=set()
    for text in rules:
        for value in re.findall(r'\b[A-Z][a-z]+ \d{1,2}, 20\d{2}\b',text):
            for fmt in ['%B %d, %Y','%b %d, %Y']:
                try:found.add(datetime.strptime(value,fmt).date().isoformat());break
                except ValueError:pass
        for value in re.findall(r"\b\d{1,2} [A-Z][a-z]{2} '\d{2}\b",text):
            try:found.add(datetime.strptime(value,"%d %b '%y").date().isoformat())
            except ValueError:pass
    if event_date:return event_date,'Gamma_eventDate',bool(found and found!={event_date})
    return (next(iter(found)),'explicit_rule_date',False) if len(found)==1 else ('','missing_or_ambiguous_rule_date',False)

def station(source):
    q=parse_qs(urlparse(source).query)
    value=(q.get('ids') or q.get('site') or [''])[0].upper()
    if not value and 'wunderground.com' in source:
        match=re.search(r'/([A-Z]{4})(?:/|$)',urlparse(source).path)
        if match:value=match[1]
    return value

def fetch_all(version,offline):
    records=[];cursor=None;seen=set();page=0
    while True:
        page+=1
        params=dict(version=version,title_search='Highest temperature',limit=100,order='id',ascending='true')
        if cursor:params['after_cursor']=cursor
        path=RAW/'discovery'/f'{version}_page{page:05}.json'
        meta=request_file(GAMMA+'/events/keyset',params,path,offline)
        if not meta['ok']:raise RuntimeError(f'Discovery incomplete at {version}/{page}: {meta.get("error")}')
        payload=read_json(path)
        if not isinstance(payload.get('events'),list):raise ValueError('Missing events array')
        records.extend((e,str(path.relative_to(ROOT))) for e in payload['events'])
        cursor=payload.get('next_cursor')
        write_json(OUT/f'discovery_{version}_progress.json',dict(pages=page,raw_rows=len(records),next_cursor=cursor,complete=not bool(cursor)))
        if page%10==0 or not cursor:print(f'{version}: pages={page}, rows={len(records)}, complete={not bool(cursor)}',flush=True)
        if not cursor:break
        if cursor in seen:raise ValueError('Repeated cursor: frame not complete')
        seen.add(cursor)
    return records

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--offline',action='store_true');args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True);DATA.mkdir(parents=True,exist_ok=True)
    plan=dict(observation_date_start='earliest discoverable; no lower bound',observation_date_end=END,
        discover_versions=['v1','v2'],closed_filter='omitted: open and closed',title_filter='Highest temperature',
        discovery_scope='Exhaustive cursor traversal of the title-filtered Gamma inventory, not every possible historical naming convention.',
        sampling='Census, inclusion probability 1 within completed query scope; performance never determines eligibility.',
        primary_protocol='v1',city_station_pairs={k:list(v) for k,v in STATIONS.items()},
        international_policy='Catalog only until independently validated units/timezones/stations/rules.',
        duplicate_policy='Identical market-ID sets are aliases: canonical minimum numeric parent ID; different parent sets on same physical city/station/date are quarantined, not earliest-created selected.',
        initial_new_batch_dates=['2026-11-10','2026-11-11','2026-11-12'],initial_city_policy='All supported explicit-METAR US city slots, no replacement for failed verification.',
        split_policy='All previously inspected dates including probe dates are development. New compatible Nov10-12 batch is validation feasibility only. No historical test set is designated after examining its outcomes; prospective dates after freeze are reserved test candidates.',
        primary_rules=['H1_NO_48_24_12','H2_YES_upcross_24_to_12','H3_NO_downcross_24_to_12'],seed=20261113)
    path=OUT/'sampling_plan.json'
    if path.exists():assert read_json(path)==plan
    else:write_json(path,plan)
    inventories=[]
    for version in ['v1','v2']:inventories.extend(fetch_all(version,args.offline))
    known={};manifests={}
    for base,validationfile in [(ROOT/'data/processed/weather_research_v2/expanded','event_validation.json'),(ROOT/'data/processed/weather_empirical_expansion_v1','weather_validation.json')]:
        if (base/validationfile).exists():
            saved=read_json(base/validationfile)
            known.update({str(v['event_id']):v for v in saved} if isinstance(saved,list) else saved)
        if (base/'price_manifest.json').exists():manifests.update({m['token_id']:m for m in read_json(base/'price_manifest.json')})
    events=[];children=[];full={}
    for event,origin in inventories:
        eid=str(event['id'])
        if eid in full:continue
        full[eid]=event
        match=re.fullmatch(r'Highest temperature in (.+) on .+\?',event.get('title',''))
        city=match[1] if match else ''
        markets=event.get('markets',[]);rules=[m.get('description','') for m in markets]
        recovered=[source_from_rules(m.get('resolutionSource'),r) for m,r in zip(markets,rules)]
        sources=[s for s,_ in recovered]
        date,date_method,date_conflict=date_from_rules(event.get('eventDate'),rules)
        regimes={regime(s,r) for s,r in zip(sources,rules)};stations={station(s) for s in sources}
        reasons=[];bounds=[];tokens=[];yes_final=[];ids=[];resolved=True
        for market,source,rule in zip(markets,sources,rules):
            mid=str(market['id']);ids.append(mid);yes=no=None;final=None;error=''
            try:
                labels=array(market.get('outcomes'));assets=array(market.get('clobTokenIds'));prices=array(market.get('outcomePrices'))
                yes=str(assets[labels.index('Yes')]);no=str(assets[labels.index('No')]);final=float(prices[labels.index('Yes')]);tokens.append(yes);yes_final.append(final)
                label=market.get('groupItemTitle','')
                single=re.fullmatch(r'(-?\d+)°F',label)
                lo,hi=(int(single[1]),int(single[1])) if single else parse_bucket(label)
                bounds.append(dict(bucket_low_f=lo,bucket_high_f=hi))
            except (ValueError,TypeError,IndexError) as exc:error=str(exc)
            if market.get('umaResolutionStatus')!='resolved' or not market.get('closed'):resolved=False
            cache=manifests.get(yes,{})
            children.append(dict(event_id=eid,market_id=mid,version=market.get('version'),condition_id=market.get('conditionId'),yes_token_id=yes,no_token_id=no,
                bucket_label=market.get('groupItemTitle'),gamma_final_yes=final,uma_resolution_status=market.get('umaResolutionStatus'),closed=market.get('closed'),
                market_created_at=market.get('createdAt'),market_start_time=market.get('startDate'),market_endDate=market.get('endDate'),market_closedTime=market.get('closedTime'),
                official_settlement_timestamp=None,official_settlement_verified=False,enable_order_book=market.get('enableOrderBook'),accepting_orders=market.get('acceptingOrders'),
                fees_enabled_snapshot=market.get('feesEnabled'),fee_schedule_snapshot_json=json.dumps(market.get('feeSchedule'),sort_keys=True),
                city=city,event_date=date,event_date_method=date_method,station_id=station(source),source_regime=regime(source,rule),resolution_source=source,rules=rule,
                rules_sha256=hashlib.sha256(rule.encode()).hexdigest(),mapping_error=error,
                cached_history_complete=cache.get('history_complete'),cached_history_observations=cache.get('observations'),
                historical_trade_coverage='not_censused',historical_executable_ask_coverage='unavailable',raw_inventory=origin))
        sid=next(iter(stations)) if len(stations)==1 else ';'.join(sorted(stations))
        reg=next(iter(regimes)) if len(regimes)==1 else 'mixed'
        exhaustive=len(bounds)==len(markets)>0 and exhaustive_buckets(bounds)
        if not match:reasons.append('noncanonical_title')
        if not date or date>END:reasons.append('outside_frozen_date_scope_or_missing_date')
        if date_conflict:reasons.append('Gamma_and_rule_dates_conflict')
        if event.get('version')!='v1':reasons.append('protocol_not_primary_v1')
        if city not in STATIONS:reasons.append('city_station_units_not_yet_validated')
        elif sid!=STATIONS[city][0]:reasons.append('station_mismatch_or_unparsed')
        if reg!='routine_METAR_F_explicit':reasons.append('source_regime_not_implemented')
        if not resolved or not event.get('closed'):reasons.append('not_all_children_confirmed_resolved')
        if not exhaustive:reasons.append('bucket_set_not_verified_exhaustive_F')
        if len(tokens)!=len(markets) or len(set(tokens))!=len(tokens):reasons.append('invalid_or_duplicate_yes_tokens')
        if any(x not in [0,1] for x in yes_final) or sum(yes_final)!=1:reasons.append('nonunique_or_nonbinary_Gamma_winner')
        if len(set(rules))!=1 or len(set(sources))!=1:reasons.append('inconsistent_child_rules_or_sources')
        verified=bool(known.get(eid,{}).get('outcome_verified'))
        events.append(dict(event_id=eid,title=event.get('title'),version=event.get('version'),city=city,station_id=sid,
            station_timezone=STATIONS.get(city,('',''))[1] if city in STATIONS and sid==STATIONS[city][0] else '',event_date=date,event_date_method=date_method,
            parent_created_at=event.get('createdAt'),parent_startDate=event.get('startDate'),parent_endDate=event.get('endDate'),parent_closedTime=event.get('closedTime'),closed=event.get('closed'),
            official_settlement_timestamp=None,official_settlement_verified=False,child_count=len(markets),child_market_ids_json=json.dumps(ids),yes_token_ids_json=json.dumps(tokens),
            mutually_exclusive_exhaustive_F=exhaustive,all_children_uma_resolved=resolved,Gamma_unique_winner=sum(yes_final)==1 and all(x in [0,1] for x in yes_final),
            source_regime=reg,rules_hashes_json=json.dumps(sorted({hashlib.sha256(r.encode()).hexdigest() for r in rules})),
            externally_verified=verified,verification_status='retrospective_archive_matches_Gamma' if verified else 'not_verified',
            cached_history_tokens=sum(t in manifests for t in tokens),price_coverage_status='cached' if tokens and all(t in manifests for t in tokens) else 'unprobed',
            trade_coverage_status='not_censused',eligibility='candidate_for_external_verification' if not reasons else 'excluded_or_pending',exclusion_reasons=';'.join(reasons),raw_inventory=origin))
    frame=pd.DataFrame(events)
    frame['duplicate_group_size']=1;frame['duplicate_reason']=''
    for _,g in frame[frame.version.eq('v1')].groupby(['city','station_id','event_date']):
        if len(g)<2:continue
        sets=g.child_market_ids_json.map(lambda s:tuple(sorted(json.loads(s))))
        if sets.nunique()==1:
            canonical=min(g.event_id,key=int);mask=g.event_id.ne(canonical);reason='identical_market_ID_alias'
            bad=g.index[mask]
        else:bad=g.index;reason='ambiguous_duplicate_physical_outcome'
        frame.loc[g.index,'duplicate_group_size']=len(g);frame.loc[g.index,'duplicate_reason']=reason
        frame.loc[bad,'eligibility']='excluded_or_pending';frame.loc[bad,'exclusion_reasons']+=';'+reason
    frame.to_csv(OUT/'event_sampling_frame.csv',index=False);pd.DataFrame(children).to_csv(DATA/'market_sampling_frame.csv',index=False)
    write_json(DATA/'catalog_event_index.json',{r['event_id']:dict(raw_inventory=r['raw_inventory']) for r in events})
    write_json(OUT/'catalog_summary.json',dict(discovered_events=len(frame),unique_dates=frame.loc[frame.event_date.le(END),'event_date'].nunique(),
        supported_candidates=int(frame.eligibility.eq('candidate_for_external_verification').sum()),
        supported_dates=frame.loc[frame.eligibility.eq('candidate_for_external_verification'),'event_date'].nunique(),
        regimes=frame.source_regime.value_counts().to_dict(),cities=frame.city.value_counts().to_dict(),
        date_min=frame.loc[frame.event_date.ne(''),'event_date'].min(),date_max=frame.event_date.max(),
        query_census_complete=True,claim_universal_naming_census=False))
    print(read_json(OUT/'catalog_summary.json'),flush=True)

if __name__=='__main__':main()
