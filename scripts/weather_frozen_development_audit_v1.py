"""Focused audit, completed before opening evaluation trade data."""
import hashlib
from datetime import datetime, timezone
import pandas as pd
from weather_common import ROOT,read_json,write_json,sha256
OLD=ROOT/'reports/weather_final_protocol_v1'; INPUT=ROOT/'data/processed/weather_final_protocol_v1'
OUT=ROOT/'reports/weather_frozen_evaluation_v1'; DATA=ROOT/'data/processed/weather_frozen_evaluation_v1'; RAW=ROOT/'data/raw/weather_frozen_evaluation_v1'

def md(frame):
    return '\n'.join(['| '+' | '.join(frame.columns)+' |','| '+' | '.join(['---']*len(frame.columns))+' |']+['| '+' | '.join('' if pd.isna(v) else f'{v:.6f}' if isinstance(v,float) else str(v) for v in row)+' |' for row in frame.itertuples(index=False,name=None)])

def stats(g):
    if g.empty:return dict(contracts=0,parents=0,dates=0,winners=0,mean_price=None,win_frequency=None,residual=None,contract_residual=None)
    p=g.groupby('event_id')[['price','won']].mean()
    return dict(contracts=len(g),parents=len(p),dates=g.event_date.nunique(),winners=int(g.won.sum()),mean_price=p.price.mean(),win_frequency=p.won.mean(),residual=(p.won-p.price).mean(),contract_residual=(g.won-g.price).mean())

def main():
    if not (OUT/'protected_inputs.json').exists():
        paths=[p for folder in ['reports','data','scripts','docs','tests','config'] for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in str(p) and 'weather_frozen_' not in str(p)]
        write_json(OUT/'protected_inputs.json',{str(p.relative_to(ROOT)):sha256(p) for p in paths})
    freeze=read_json(OLD/'H1_rule_freeze.json')
    assert freeze['selected_candidate']=='H1_24h_all_below_10pct'
    assert sha256(INPUT/'development_trade_observations.csv')==freeze['observations_sha256']
    c=pd.read_csv(OLD/'H1_development_candidates.csv');c=c[c.weighting.eq('equal_parent')].copy()
    gates={'dates':30,'parents':100,'regions':3,'winning_YES_contracts':5,'winner_dates':3}
    c['failed_gates']=c.apply(lambda r:'; '.join(f'{k} {int(r[k])} < {v}' for k,v in gates.items() if r[k]<v),axis=1)
    selected_index=float(c.loc[c.candidate_id.eq(freeze['selected_candidate']),'economic_index'].iloc[0])
    c['selection_reason']=c.apply(lambda r:'selected: highest positive supported index' if r.candidate_id==freeze['selected_candidate'] else 'ineligible: '+r.failed_gates if r.failed_gates else 'eligible but nonpositive economic index' if r.economic_index<=0 else 'eligible, lower economic index than selected candidate',axis=1)
    c.to_csv(OUT/'candidate_selection_audit.csv',index=False)
    x=pd.read_csv(INPUT/'development_trade_observations.csv',dtype={'event_id':str,'market_id':str,'token_id':str})
    assert set(x.partition)=={'development'}
    yes=x[x.side.eq('Yes')].copy();yes['usable']=yes.status.eq('usable_trade_proxy');yes['longshot']=yes.usable & yes.price.lt(.1)
    ev=yes.groupby(['event_id','horizon']).agg(city=('city','first'),event_date=('event_date','first'),listed=('listed_buckets','first'),usable=('usable','sum'),longshots=('longshot','sum'),window_failures=('status',lambda v:v.eq('window_not_proven_complete').sum()),not_created=('status',lambda v:v.eq('market_not_created').sum()),no_recent_trade=('status',lambda v:v.eq('no_recent_trade').sum()),ambiguous=('status',lambda v:v.eq('conflicting_prices_at_last_second').sum())).reset_index()
    ev['complete']=ev.usable.eq(ev.listed)
    def category(r):
        if r.usable==0:return 'no_usable_checkpoint_price'
        if r.complete:return 'complete_with_longshot' if r.longshots else 'complete_no_longshot'
        return 'incomplete_with_observed_longshot' if r.longshots else 'incomplete_no_observed_longshot_unknown_missing'
    ev['coverage_category']=ev.apply(category,axis=1);ev.to_csv(OUT/'development_event_coverage_ledger.csv',index=False)
    summary=ev.groupby(['horizon','coverage_category']).agg(parents=('event_id','size'),dates=('event_date','nunique')).reset_index();summary.to_csv(OUT/'development_missingness_counts.csv',index=False)
    yes=yes.merge(ev[['event_id','horizon','complete','coverage_category']],on=['event_id','horizon'],validate='many_to_one')
    q=yes[yes.longshot].copy();q['residual']=q.won-q.price
    parent=q.groupby(['event_id','horizon']).agg(event_date=('event_date','first'),city=('city','first'),complete=('complete','first'),longshots=('price','size'),wins=('won','sum'),mean_price=('price','mean'),win_frequency=('won','mean'),residual=('residual','mean')).reset_index()
    parent.to_csv(OUT/'development_parent_residuals.csv',index=False)
    h24=q[q.horizon.eq(24)];groups=[]
    for name,g in [('all_observed',h24),('complete',h24[h24.complete]),('incomplete',h24[~h24.complete])]:groups.append(dict(group=name,**stats(g)))
    rev=pd.DataFrame(groups);rev.to_csv(OUT/'complete_vector_reversal.csv',index=False)
    a=rev.set_index('group');weighted=(a.loc['complete','parents']*a.loc['complete','residual']+a.loc['incomplete','parents']*a.loc['incomplete','residual'])/a.loc['all_observed','parents']
    assert abs(weighted-a.loc['all_observed','residual'])<1e-12
    parent[parent.horizon.eq(24)].assign(contribution_to_full_mean=lambda z:z.residual/len(z)).sort_values('residual',ascending=False).to_csv(OUT/'reversal_event_contributions.csv',index=False)
    group_detail=parent[parent.horizon.eq(24)].groupby(['complete','city']).agg(parents=('event_id','size'),dates=('event_date','nunique'),winning_longshots=('wins','sum'),mean_price=('mean_price','mean'),win_frequency=('win_frequency','mean'),residual=('residual','mean')).reset_index();group_detail.to_csv(OUT/'reversal_city_detail.csv',index=False)
    support=set(parent.groupby('event_id').horizon.nunique().loc[lambda z:z.eq(3)].index)
    complete_support=set(ev[ev.complete].groupby('event_id').horizon.nunique().loc[lambda z:z.eq(3)].index)&support
    matched=[]
    for label,ids in [('original_each_horizon',None),('same_events_with_observed_longshots_all_horizons',support),('same_events_complete_all_horizons_and_longshots',complete_support)]:
        for h in [48,24,12]:
            g=q[q.horizon.eq(h)]
            if ids is not None:g=g[g.event_id.isin(ids)]
            matched.append(dict(support=label,horizon=h,**stats(g)))
    pd.DataFrame(matched).to_csv(OUT/'matched_horizon_calibration.csv',index=False)
    write_json(OUT/'matched_support_ids.json',dict(observed_longshots_all_horizons=sorted(support),complete_all_horizons=sorted(complete_support)))
    source=pd.read_csv(OLD/'source_verification_ledger.csv',dtype={'event_id':str})
    source['disagreement']=source.reasons.fillna('').str.contains('table_summary_imply_different_winning_buckets',regex=False)
    assert source.disagreement.sum()==328
    source['month']=source.event_date.str[:7];source['summary_minus_table_f']=source.summary_max_f-source.table_max_f
    source[source.disagreement].to_csv(OUT/'WU_328_disagreement_ledger.csv',index=False)
    out=[]
    for keys in [['city'],['month'],['station_id'],['rule_subregime'],['city','month','station_id','rule_subregime'],['partition']]:
        for names,g in source.groupby(keys,dropna=False):
            if not isinstance(names,tuple):names=(names,)
            d=g[g.disagreement]
            out.append(dict(aggregation='+'.join(keys),**dict(zip(keys,names)),attempted=len(g),disagreements=len(d),disagreement_rate=len(d)/len(g),verified=int(g.externally_verified.sum()),median_summary_minus_table=d.summary_minus_table_f.median(),min_difference=d.summary_minus_table_f.min(),max_difference=d.summary_minus_table_f.max()))
    pd.DataFrame(out).to_csv(OUT/'WU_disagreement_strata.csv',index=False)
    # Real development examples only; both a NO win and a NO loss where available.
    no=x[x.side.eq('No')&x.horizon.eq(24)&x.status.eq('usable_trade_proxy')][['event_id','market_id','price','price_epoch']].rename(columns={'price':'independent_NO_price','price_epoch':'NO_price_epoch'})
    examples=h24.merge(no,on=['event_id','market_id']).sort_values(['event_date','event_id','market_id'])
    examples=pd.concat([examples[examples.won.eq(0)].head(1),examples[examples.won.eq(1)].head(1)])
    examples.to_csv(OUT/'worked_example_data.csv',index=False)
    lines=[]
    for r in examples.itertuples():
        stake=10;shares=stake/r.independent_NO_price;payout=shares*(1-r.won);profit=payout-stake
        lines.append(f"Parent {r.event_id}, market {r.market_id}, {r.city}, {r.event_date}, **{r.bucket_label}**: the last eligible YES trade before 24h is ${r.price:.4f}, so p<.10 qualifies. Outcome y={r.won}; residual y−p={r.won-r.price:.4f}. An independently observed NO trade is ${r.independent_NO_price:.4f}. An illustrative $10 purchase at that price buys {shares:.4f} shares, pays ${payout:.4f}, and produces ${profit:.4f} gross PnL ({profit/stake:.2%} ROI). The $10 is a teaching illustration, not the frozen portfolio allocation. The actual portfolio earmarks $100 divided by the number of qualifying children, with skipped earmarks left in cash.")
    (OUT/'worked_example.md').write_text('# Worked examples from development data\n\n'+'\n\n'.join(lines)+'\n\nThese historical prints precede the decision checkpoint; they are not asks available after the signal. Spreads, depth, minimum sizes, fee schedules, delays and failed fills can change executable returns. With NO price a and costs c per share, ROI is ((1−y)−a−c)/a. No executable quotes or live fills were verified. A loser for YES is a winner for NO; the rare YES winner can erase many small NO gains.\n')
    rejected=c[c.candidate_id.ne(freeze['selected_candidate'])][['candidate_id','economic_index','selection_reason']]
    (OUT/'development_audit.md').write_text(f'''# Focused development-only audit

The original H1 freeze is unchanged: buy NO for observed YES p<.10 at 24h. H2 remains the original upward-crossing YES rule. All diagnostics below were computed before evaluation trade retrieval. Source QC across all partitions is permitted, but no evaluation prices or returns were read.

## Eleven alternatives

{md(rejected)}

**24h 5–10% had greater observed overpricing and a larger scaled economic index than the selected benchmark**, but only 67 parents and three winning YES contracts; it failed the 100-parent and five-winner gates. It was not rejected for inferior observed return. 24h 1–5% passed the gates but ranked lower; 12h all-below-10% passed support but its index was negative. Support gates are practical screens, not proof of statistical power.

## Missing-price denominators

Development contains 370 attempted source candidates, 98 source failures, and 272 verified parents. Source failures are outside the price audit; they are never counted as no-signal events.

{md(summary)}

A complete vector with zero longshots establishes no qualifying longshot under this measurement rule. An incomplete vector with no observed longshot leaves the missing contracts' classification unknown. A no-recent-trade flag does not establish market inactivity. `development_event_coverage_ledger.csv` retains every event and its not-created, conflicting-second, pagination and missing-trade counts. One bounded parent scan (289197) is excluded by the frozen all-scan failure convention even if a narrower checkpoint might be reconstructible; this audit does not silently change that rule.

## Why the complete-vector sign reverses

{md(rev)}

Exact accounting: the full mean is the parent-count-weighted mean of the complete and incomplete subset means (verified to 1e−12). Removing incomplete parents changes which events contribute and their winner/price composition. It does not alter any retained price. `reversal_event_contributions.csv` lists all parents and each contribution; `reversal_city_detail.csv` shows geography. Missing prices for the omitted contracts are unobserved, so this restriction cannot identify what their inclusion would have done or isolate a causal missingness effect.

## Matched event support

{md(pd.DataFrame(matched))}

The same-event diagnostic holds parent IDs constant across horizons while longshot contracts may enter or exit. It is not a fixed-token cohort. The stricter complete-vector matched set can be small and selected. No result here is used to reselect the frozen 24h strategy.

## Weighting and capital

Let n_e be observed qualifying longshots in parent e, p_ei their YES prices and y_ei their outcomes. Equal-parent residual is R_E=(1/E)∑_e(1/n_e)∑_i(y_ei−p_ei). Equal-contract residual is R_C=(1/∑n_e)∑_e∑_i(y_ei−p_ei). The latter assigns more weight to parents with more observed qualifying contracts. Neither imputes zero residuals to empty parents.

If NO could be bought at a_ei=1−p_ei, giving each parent B dollars and each qualifying contract B/n_e dollars produces shares q_ei=B/[n_e(1−p_ei)]. Its ROI is exactly S_E=(1/E)∑_e(1/n_e)∑_i[(p_ei−y_ei)/(1−p_ei)], the selection index. This identity requires all earmarks invested, no costs, exact complementary entry prices, no rounding/depth skips and no capital constraint binding. With independently observed NO entry a_ei, each return becomes (1−y_ei−a_ei)/a_ei. With skipped entries or rounding, portfolio ROI is ∑ invested_capital_ei × return_ei / ∑ invested_capital_ei. Thus equal-parent selection index need not equal capital-weighted realized or proxy ROI. Never substitute 1−YES for a missing NO entry.

## WU disagreement audit

All 328 exclusions are retained under the original source rule. `WU_disagreement_strata.csv` reports counts **and attempted denominators** by city, month, station, source sub-regime and their joint strata. `WU_328_disagreement_ledger.csv` retains individual values and differences. These comparisons diagnose verification selection, not strategy returns; cross-era differences may reflect rule specificity, table sampling, rounding, revisions or source conventions, which this evidence does not causally distinguish. No alternative statistic is selected to agree with Gamma.
''')
    write_json(OUT/'development_audit_completed.json',dict(completed_at_utc=datetime.now(timezone.utc).isoformat(),evaluation_returns_read=False,original_H1_freeze_sha256=sha256(OLD/'H1_rule_freeze.json'),audit_sha256=sha256(OUT/'development_audit.md'),candidate_table_sha256=sha256(OUT/'candidate_selection_audit.csv'),source_disagreements=328,matched_event_count=len(support),complete_matched_count=len(complete_support)))
    print(md(rev));print(md(summary));print('Audit completed before evaluation access',flush=True)

if __name__=='__main__':main()
