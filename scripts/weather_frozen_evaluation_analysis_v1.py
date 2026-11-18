"""Apply frozen H1/H2; report conditional trade-price proxies and execution gaps."""
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from weather_common import read_json,write_json,sha256
from weather_frozen_development_audit_v1 import OUT,DATA,OLD,INPUT,md
from weather_final_development_uncertainty_v1 import calendar_weights

PARTITIONS=['retrospective_validation','retrospective_replication']

def proxy_portfolio(signals):
    """Fixed earmarks; missing entries leave cash; Gamma release is explicit proxy."""
    result=[]
    for (partition,strategy),group in signals.groupby(['partition','strategy']):
        outstanding=[]
        for (_,eid),g in group.groupby(['target_epoch','event_id'],sort=True):
            g=g.sort_values('token_id');target=float(g.target_epoch.iloc[0]);n=len(g);earmark=100/n
            outstanding=[(t,c) for t,c in outstanding if t>target]
            reserved=sum(c for t,c in outstanding)
            cap_available=reserved+100<=5000+1e-9
            invested=0
            for row in g.to_dict('records'):
                price=row['entry_price'];valid=pd.notna(price) and 0<price<=1
                status='filled_conditional_trade_price_proxy' if valid and cap_available else 'portfolio_cap_skip' if not cap_available else 'no_usable_independent_entry_price'
                principal=earmark if status=='filled_conditional_trade_price_proxy' else 0
                shares=principal/price if principal else 0
                payout=(1-row['won']) if strategy=='H1' else row['won']
                profit=shares*(payout-price) if principal else 0
                release=row.get('capital_release_proxy_epoch')
                release=release if pd.notna(release) and release>target else float('inf')
                result.append(dict(**row,signals_in_parent=n,earmarked_capital=earmark,entry_status=status,principal=principal,shares=shares,payout_per_share=payout,gross_pnl=profit,conditional_roi=profit/principal if principal else np.nan,reserved_before_parent=reserved,release_epoch_used=release,execution_verified=False,execution_status='unidentified_historical_ask_depth_minimum_lot_fee',fractional_size_assumed=True))
                invested+=principal
            if invested:outstanding.append((release,invested))
    return pd.DataFrame(result)

def make_signals(points):
    yes=points[points.side.eq('Yes')].copy();yes['usable']=yes.status.eq('usable_trade_proxy')
    vectors=yes.groupby(['event_id','horizon']).agg(usable=('usable','sum'),listed=('listed_buckets','first')).reset_index();vectors['complete_vector']=vectors.usable.eq(vectors.listed)
    yes=yes.merge(vectors[['event_id','horizon','complete_vector']],on=['event_id','horizon'],validate='many_to_one')
    usable=yes[yes.usable]
    h1=usable[usable.horizon.eq(24)&usable.price.lt(.1)].copy();h1['strategy']='H1';h1['signal_price']=h1.price
    no=points[points.side.eq('No')&points.horizon.eq(24)][['event_id','market_id','token_id','price','price_epoch','status']].rename(columns={'token_id':'entry_token_id','price':'entry_price','price_epoch':'entry_price_epoch','status':'entry_measurement_status'})
    h1=h1.merge(no,on=['event_id','market_id'],how='left',validate='one_to_one')
    h1.loc[h1.entry_measurement_status.ne('usable_trade_proxy'),'entry_price']=np.nan
    prior=usable[usable.horizon.eq(24)][['event_id','market_id','price','price_epoch']].rename(columns={'price':'prior_price','price_epoch':'prior_price_epoch'})
    paired=usable[usable.horizon.eq(12)].merge(prior,on=['event_id','market_id'],validate='one_to_one')
    paired['crossing']=paired.prior_price.lt(.1)&paired.price.ge(.1)
    h2=paired[paired.crossing].copy();h2['strategy']='H2';h2['signal_price']=h2.price
    h2['entry_price']=h2.price;h2['entry_token_id']=h2.token_id;h2['entry_price_epoch']=h2.price_epoch;h2['entry_measurement_status']='usable_trade_proxy'
    signals=pd.concat([h1,h2],ignore_index=True);signals['residual']=signals.won-signals.signal_price
    return signals,paired,yes,vectors

def summarize_signals(g):
    p=g.groupby('event_id')[['signal_price','won','residual']].mean()
    return dict(signals=len(g),parents=g.event_id.nunique(),signal_dates=g.event_date.nunique(),YES_winners=int(g.won.sum()),mean_price_equal_parent=p.signal_price.mean(),win_frequency_equal_parent=p.won.mean(),residual_equal_parent=p.residual.mean(),residual_equal_contract=g.residual.mean())

def summarize_portfolio(g):
    filled=g[g.principal.gt(0)]
    p=filled.groupby('event_id').agg(principal=('principal','sum'),pnl=('gross_pnl','sum'))
    principal=filled.principal.sum();profit=filled.gross_pnl.sum()
    adverse=filled[filled.payout_per_share.eq(0)]
    date_losses=filled.groupby('event_date').gross_pnl.sum()
    return dict(filled_proxy_contracts=len(filled),filled_proxy_parents=filled.event_id.nunique(),filled_proxy_dates=filled.event_date.nunique(),skipped_missing_entry=int(g.entry_status.eq('no_usable_independent_entry_price').sum()),cap_skips=int(g.entry_status.eq('portfolio_cap_skip').sum()),earmarked_capital=g.earmarked_capital.sum(),principal=principal,uninvested_earmarks=g.earmarked_capital.sum()-principal,gross_pnl=profit,ROI=profit/principal if principal else np.nan,equal_parent_ROI=(p.pnl/p.principal).mean(),adverse_contracts=len(adverse),adverse_dates=adverse.event_date.nunique(),adverse_loss=adverse.gross_pnl.sum(),largest_contract_loss=filled.gross_pnl.min(),worst_date_pnl=date_losses.min() if len(date_losses) else np.nan,break_even_cost_cents=100*profit/filled.shares.sum() if filled.shares.sum() else np.nan,executable_policy_result='not_identifiable',verified_executable_fills=0)

def matches(paired):
    records=[]
    for (partition,date,city),g in paired.groupby(['partition','event_date','city']):
        targets=g[g.crossing].sort_values('token_id');controls=g[~g.crossing].copy();used=set()
        for row in targets.itertuples():
            candidate=controls[~controls.token_id.isin(used)].copy();candidate['distance']=(candidate.price-row.price).abs()
            candidate=candidate[candidate.distance.le(.02+1e-12)].sort_values(['distance','token_id'])
            rec=dict(partition=partition,event_date=date,city=city,target_event_id=row.event_id,target_token_id=row.token_id,target_price=row.price,target_won=row.won,matched=not candidate.empty)
            if not candidate.empty:
                control=candidate.iloc[0];used.add(control.token_id)
                rec.update(control_event_id=control.event_id,control_token_id=control.token_id,control_price=control.price,control_won=control.won,price_distance=control.distance,residual_contrast=(row.won-row.price)-(control.won-control.price),proxy_ROI_contrast=(row.won-row.price)/row.price-(control.won-control.price)/control.price if control.price>0 else np.nan)
            records.append(rec)
    return pd.DataFrame(records)

def uncertainty(signals,ledger):
    intervals=[];leave=[]
    plan=pd.read_csv(OLD/'frozen_parent_partitions.csv')
    for partition in PARTITIONS:
        calendar=pd.date_range(plan.loc[plan.partition.eq(partition),'event_date'].min(),plan.loc[plan.partition.eq(partition),'event_date'].max()).strftime('%Y-%m-%d')
        for strategy in ['H1','H2']:
            sig=signals[signals.partition.eq(partition)&signals.strategy.eq(strategy)]
            filled=ledger[ledger.partition.eq(partition)&ledger.strategy.eq(strategy)&ledger.principal.gt(0)]
            parent=sig.groupby(['event_id','event_date']).residual.mean().reset_index()
            sums=parent.groupby('event_date').residual.sum().reindex(calendar,fill_value=0).to_numpy();counts=parent.groupby('event_date').size().reindex(calendar,fill_value=0).to_numpy()
            profit=filled.groupby('event_date').gross_pnl.sum().reindex(calendar,fill_value=0).to_numpy();capital=filled.groupby('event_date').principal.sum().reindex(calendar,fill_value=0).to_numpy()
            for length in [2,7]:
                weights=calendar_weights(len(calendar),length)
                for metric,numerator,denominator in [('equal_parent_calibration_residual',sums,counts),('conditional_proxy_ROI',profit,capital)]:
                    den=weights@denominator;num=weights@numerator
                    draws=np.divide(num,den,out=np.full(len(weights),np.nan),where=den>0);finite=draws[np.isfinite(draws)]
                    intervals.append(dict(partition=partition,strategy=strategy,metric=metric,block_calendar_days=length,estimate=numerator.sum()/denominator.sum() if denominator.sum() else np.nan,lower_95=np.quantile(finite,.025) if len(finite) else np.nan,upper_95=np.quantile(finite,.975) if len(finite) else np.nan,finite_draws=len(finite),interpretation='conditional_exploratory_no_execution_claim'))
            for column in ['event_date','city']:
                for value in sorted(sig[column].unique()):
                    a=sig[sig[column].ne(value)];b=filled[filled[column].ne(value)]
                    leave.append(dict(partition=partition,strategy=strategy,omitted_type=column,omitted=value,**summarize_signals(a),**summarize_portfolio(b)))
    pd.DataFrame(intervals).to_csv(OUT/'evaluation_uncertainty.csv',index=False)
    pd.DataFrame(leave).to_csv(OUT/'evaluation_leave_out.csv',index=False)

def main():
    expected=pd.read_csv(INPUT/'verified_event_records.csv',dtype={'event_id':str});expected=expected[expected.partition.isin(PARTITIONS)]
    points=pd.read_csv(DATA/'evaluation_trade_observations.csv',dtype={'event_id':str,'market_id':str,'token_id':str})
    assert set(points.event_id)==set(expected.event_id),'Every verified evaluation parent must be attempted before results'
    assert set(points.partition)==set(PARTITIONS)
    access=read_json(OUT/'evaluation_access_started.json');assert access['H1_freeze_sha256']==sha256(OLD/'H1_rule_freeze.json')
    assert not points.duplicated(['event_id','market_id','side','horizon']).any()
    ok=points[points.status.eq('usable_trade_proxy')];assert (ok.price_epoch<ok.target_epoch).all();assert ok.age_seconds.between(0,1800).all()
    signals,paired,yes,vectors=make_signals(points)
    signals.to_csv(OUT/'evaluation_signal_ledger.csv',index=False)
    ledger=proxy_portfolio(signals);ledger.to_csv(OUT/'conditional_portfolio_ledger.csv',index=False)
    results=[];costs=[];sensitivity=[]
    for partition in PARTITIONS:
        for strategy in ['H1','H2']:
            sig=signals[signals.partition.eq(partition)&signals.strategy.eq(strategy)]
            g=ledger[ledger.partition.eq(partition)&ledger.strategy.eq(strategy)]
            results.append(dict(partition=partition,strategy=strategy,verified_parents=int(expected.partition.eq(partition).sum()),verified_dates=expected.loc[expected.partition.eq(partition),'event_date'].nunique(),**summarize_signals(sig),**summarize_portfolio(g)))
            for cents in [0,.5,1,2]:
                filled=g[g.principal.gt(0)];cost=filled.shares.sum()*cents/100;principal=filled.principal.sum();pnl=filled.gross_pnl.sum()-cost
                costs.append(dict(partition=partition,strategy=strategy,assumed_cost_cents_per_share=cents,assumed_cost_dollars=cost,conditional_pnl_after_assumed_cost=pnl,ROI_on_entry_principal=pnl/principal if principal else np.nan,ROI_on_principal_plus_cost=pnl/(principal+cost) if principal+cost else np.nan,historical_fees_verified=False))
            variants=[('all_observed',None),('complete_current_vector',set(sig.loc[sig.complete_vector,'event_id']))]
            for regime in sig.rule_subregime.unique():variants.append(('source:'+regime,set(sig.loc[sig.rule_subregime.eq(regime),'event_id'])))
            for name,ids in variants:
                sg=sig if ids is None else sig[sig.event_id.isin(ids)];lg=g if ids is None else g[g.event_id.isin(ids)]
                sensitivity.append(dict(partition=partition,strategy=strategy,subset=name,**summarize_signals(sg),**summarize_portfolio(lg)))
    result=pd.DataFrame(results);result.to_csv(OUT/'evaluation_results.csv',index=False)
    pd.DataFrame(costs).to_csv(OUT/'cost_sensitivity.csv',index=False);pd.DataFrame(sensitivity).to_csv(OUT/'evaluation_subgroup_sensitivity.csv',index=False)
    points.groupby(['partition','horizon','side','status']).agg(contracts=('token_id','size'),parents=('event_id','nunique'),dates=('event_date','nunique')).reset_index().to_csv(OUT/'evaluation_price_coverage.csv',index=False)
    vectors=vectors.merge(yes[['event_id','partition']].drop_duplicates(),on='event_id');vectors.to_csv(OUT/'evaluation_vector_coverage.csv',index=False)
    match=matches(paired);match.to_csv(OUT/'H2_matched_controls.csv',index=False)
    match.groupby('partition').agg(targets=('matched','size'),matched=('matched','sum'),mean_residual_contrast=('residual_contrast','mean'),mean_proxy_ROI_contrast=('proxy_ROI_contrast','mean')).reset_index().to_csv(OUT/'H2_matching_summary.csv',index=False)
    uncertainty(signals,ledger)
    ledger[ledger.principal.gt(0)].sort_values('gross_pnl').to_csv(OUT/'all_trade_outcomes_sorted_by_loss.csv',index=False)
    aggregate=ledger[ledger.principal.gt(0)].groupby(['partition','strategy','event_id','event_date','city']).agg(principal=('principal','sum'),pnl=('gross_pnl','sum'),contracts=('token_id','size'),adverse_contracts=('payout_per_share',lambda z:z.eq(0).sum())).reset_index();aggregate.to_csv(OUT/'event_portfolio_results.csv',index=False)
    assert ledger.groupby(['partition','strategy','event_id']).earmarked_capital.sum().le(100+1e-8).all()
    assert ledger.loc[ledger.principal.gt(0),'reserved_before_parent'].add(100).le(5000+1e-8).all()
    assert ((signals[signals.strategy.eq('H1')].signal_price<.1)).all()
    assert (signals[signals.strategy.eq('H2')].prior_price.lt(.1)&signals[signals.strategy.eq('H2')].signal_price.ge(.1)).all()
    write_json(OUT/'evaluation_analysis_completed.json',dict(completed_at_utc=datetime.now(timezone.utc).isoformat(),evaluation_parents=len(expected),H1_unchanged=True,H2_unchanged=True,executable_returns_identified=False,conditional_price_source='independent last-side trade strictly before checkpoint, max30min age',outcomes_sha256=sha256(INPUT/'verified_event_records.csv'),observations_sha256=sha256(DATA/'evaluation_trade_observations.csv'),results_sha256=sha256(OUT/'evaluation_results.csv')))
    print(md(result[['partition','strategy','signals','filled_proxy_contracts','adverse_contracts','principal','gross_pnl','ROI','residual_equal_parent']]),flush=True)

if __name__=='__main__':main()
