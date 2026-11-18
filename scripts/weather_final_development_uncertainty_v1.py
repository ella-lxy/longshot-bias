"""Date-aware development calibration diagnostics; no strategy return tests."""
import numpy as np
import pandas as pd
from weather_final_development_v1 import OUT,DATA,read_json

def calendar_weights(n,length,draws=5000,seed=20261114):
    """Resample consecutive calendar days, retaining repeated cluster weights."""
    if n<length:raise ValueError('Block exceeds calendar span')
    rng=np.random.default_rng(seed)
    starts=rng.integers(0,n-length+1,size=(draws,int(np.ceil(n/length))))
    indices=(starts[:,:,None]+np.arange(length)).reshape(draws,-1)[:,:n]
    weights=np.zeros((draws,n),dtype=int)
    for i in range(draws):weights[i]=np.bincount(indices[i],minlength=n)
    return weights

def run():
    points=pd.read_csv(DATA/'development_trade_observations.csv',dtype={'event_id':str,'token_id':str})
    assert set(points.partition)=={'development'}
    p=points[points.side.eq('Yes')&points.status.eq('usable_trade_proxy')].copy()
    p['residual']=p.won-p.price;p['economic_index']=(p.price-p.won)/(1-p.price)
    dates=pd.date_range(points.event_date.min(),points.event_date.max()).strftime('%Y-%m-%d')
    weights={length:calendar_weights(len(dates),length) for length in [2,7]}
    intervals=[];leave=[]
    for c in read_json(OUT/'protocol.json')['candidate_grid']:
        g=p[p.horizon.eq(c['horizon_hours'])&p.price.ge(c['lower'])&p.price.lt(c['upper'])]
        parents=g.groupby(['event_id','event_date','city']).agg(residual=('residual','mean'),economic_index=('economic_index','mean')).reset_index()
        bydate=parents.groupby('event_date')[['residual','economic_index']].sum().reindex(dates,fill_value=0)
        counts=parents.groupby('event_date').size().reindex(dates,fill_value=0).to_numpy()
        for length,w in weights.items():
            denom=w@counts
            for metric in ['residual','economic_index']:
                numerator=w@bydate[metric].to_numpy()
                values=np.divide(numerator,denom,out=np.full(len(w),np.nan),where=denom>0)
                usable=values[np.isfinite(values)]
                intervals.append(dict(candidate_id=c['candidate_id'],metric=metric,block_calendar_days=length,parents=len(parents),dates=parents.event_date.nunique(),winning_YES_contracts=int(g.won.sum()),winner_dates=g.loc[g.won.eq(1),'event_date'].nunique(),estimate=parents[metric].mean(),lower_95=np.quantile(usable,.025) if len(usable) else np.nan,upper_95=np.quantile(usable,.975) if len(usable) else np.nan,finite_draws=len(usable),interpretation='exploratory_development_interval_not_confirmatory'))
        for column in ['event_date','city']:
            for value in sorted(parents[column].unique()):
                held=parents[parents[column].ne(value)]
                leave.append(dict(candidate_id=c['candidate_id'],omitted_type=column,omitted=value,remaining_parents=len(held),residual_y_minus_p=held.residual.mean(),economic_index=held.economic_index.mean()))
    pd.DataFrame(intervals).to_csv(OUT/'H1_development_uncertainty.csv',index=False)
    pd.DataFrame(leave).to_csv(OUT/'H1_development_leave_out.csv',index=False)

if __name__=='__main__':run()
