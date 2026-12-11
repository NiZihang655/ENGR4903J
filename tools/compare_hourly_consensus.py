"""Compare the two native five-day runs without changing any model outputs."""
import json,sys,zipfile,hashlib
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import pandas as pd
def read(p): return json.loads(p.read_text(encoding="utf-8"))
def charts(p):
    result={}
    with zipfile.ZipFile(p) as z:
        for key in z.namelist():
            if not key.startswith('simulink/stateflow/chart_'):continue
            r=ET.fromstring(z.read(key));name=r.findtext("P[@Name='name']","")
            if name.endswith('/Intelligence/Chart'):
                for state in r.iter('state'):
                    if state.findtext("P[@Name='labelString']")=='schedule':
                        result[name]=state.findtext("eml/P[@Name='script']")
    assert len(result)==13
    return result
def stamp(i):return f'D{i//1440+1} {i//60%24:02d}:{i%60:02d}'
def compare(base,new,out):
    out.mkdir(exist_ok=True,parents=True)
    hr=[];summary=[];events=[];limits=[]
    loads=['Hospital','CommCenter','ResArea1','ResArea2']
    bats=['DESD'+str(i) for i in range(1,5)]
    ratings=dict(zip(['Gen1','Gen2',*bats,'Grid'],[4000,6000,3000,1800,4000,2000,20000]))
    for typ,p in [('Daily',base),('Hourly',new)]:
        hours=read(p/'frozen_input/hours.json')
        assert hours==read(base/'frozen_input/hours.json')
        assert read(p/'run.json')['end_seconds']==432000
        df=pd.read_csv(p/'measured.csv')
        assert np.array_equal(df.seconds,np.arange(7201)*60) and np.isfinite(df).all().all()
        for name,r in ratings.items():
            x=df.GridCurrent*500 if name=='Grid' else df['DayPowerW_'+name]
            at=x.abs().idxmax()
            limits.append([typ,name,r,x.min(),x.max(),stamp(at),abs(x[at])/r*100,int((abs(x)>r).sum())])
            for i in df.index[(abs(x)>r)|((x<0) & name.startswith('Gen') & (df.get('DaySwitch_'+name,0)==1))]:
                events.append([typ,stamp(i),name,'Power W',x[i],x.get(i-1),x.get(i+1)])
        for n in loads:
            x=df['DayVoltageV_'+n]
            for i in df.index[(df['DaySwitch_'+n]==1)&((x<450)|(x>550))]:
                events.append([typ,stamp(i),n,'Voltage V',x[i],x.get(i-1),x.get(i+1)])
        for d in range(5):
            day='D'+str(d+1);q=p/day
            receipt=read(q/'consensus.json')
            assert receipt['status']==1 and abs(receipt['end_seconds']-86400)<1e-4
            if typ=='Hourly':
                assert charts(q/'simulator_uncertainty.slx')==charts(base/day/'simulator_uncertainty.slx')
                assert read(q/'model_build.json')['communication_adapters']==13
            a=read(q/'schedule_audit.json');ids=a['nodes'];plan=np.array(a['dispatch_W']);mask=np.array(a['enabled'],bool)
            applied=read(q/'applied_configuration.json')
            assert applied['forecast_applied']==read(base/day/'applied_configuration.json')['forecast_applied']
            A=np.array(applied['A_flat']).reshape(24,13,13);W=np.array(applied['W_flat']).reshape(24,13,13)
            s=np.array([-1 if n in loads else 1 for n in ids])
            residual=s@plan
            assert np.allclose(residual,a['balance_W'],atol=1e-8)
            assert np.max(np.abs(plan[~mask]),initial=0)<1e-6
            for n,r in ratings.items():
                if n=='Grid':continue
                v=plan[ids.index(n)]
                assert max(abs(v))<=r+1e-6 and (n in bats or min(v)>=-1e-6)
            f=df.iloc[1440*d:1440*(d+1)]
            for j in range(24):
                h=hours[d*24+j];flags={**h['generators'],**h['eligible'],**h['renewable_factors']}
                m=np.array([bool(flags.get(n,n in h['connected_storage'])) for n in ids])
                assert np.array_equal(m,mask[:,j])
                online=m if typ=='Hourly' else np.array(receipt['active'],bool)
                edges=np.outer(online,online).astype(float)
                assert np.allclose(W[j],edges/max(1,online.sum()),atol=1e-13,rtol=0)
                assert np.array_equal(A[j],edges-np.diag(online.astype(float)))
                b=f.iloc[j*60+1:(j+1)*60]
                assert (b[['DaySwitch_'+n for n in ids]].values==m).all()
                tied=h['grid_available'] and h['grid_tie_closed']
                if not tied:assert b.GridCurrent.abs().max()<.02
                hr.append(dict(mode=typ,day=day,hour=j,active=int(online.sum()),edges=int(A[j].sum()/2),tie=int(tied),
                    residual_W=residual[j],**{n+'_W':plan[i,j] for i,n in enumerate(ids)}))
            end=np.array(a['end_soc_pct']);used=mask[[ids.index(n) for n in bats]].any(axis=1)
            soc=f[['DaySOCPercent_'+n for n in bats]].values
            assert soc.min()>=10-1e-6 and soc.max()<=80+1e-6
            volts=f[['DayVoltageV_'+n for n in loads]].values
            valid=f[['DaySwitch_'+n for n in loads]].values==1
            v=volts[valid];stable=volts[valid&((np.arange(1440)%60>=5)[:,None])]
            summary.append(dict(mode=typ,day=day,delivered_kWh=f[['DayPowerW_'+n for n in loads]].values.sum()/60000,
                planned_kWh=plan[s<0].sum()/1000,max_abs_balance_W=max(abs(residual)),mean_abs_balance_W=np.mean(abs(residual)),
                max_end_SOC_error_pp=max(abs(end[used]-50),default=np.nan),**{n+'_end_pct':end[i] if used[i] else np.nan for i,n in enumerate(bats)},
                Gen1_peak_W=f.DayPowerW_Gen1.max(),Gen1_over_count=int((f.DayPowerW_Gen1>4000).sum()),
                min_V=min(v,default=np.nan),max_V=max(v,default=np.nan),stable_min_V=min(stable,default=np.nan),
                voltage_outliers=int(((v<450)|(v>550)).sum()),island_comm_V=f.DayVoltageV_CommCenter.iloc[:540][np.arange(540)%60>=5].mean() if d==4 else np.nan))
    for key,data in [('daily',pd.DataFrame(summary)),('hourly',pd.DataFrame(hr)),('limits',pd.DataFrame(limits,columns=['mode','device','rating_W','min_W','max_W','abs_peak_time','peak_pct','over_count'])),('events',pd.DataFrame(events,columns=['mode','time','device','metric','value','previous','next']))]:
        data.to_csv(out/(key+'.csv'),index=False)
        if key=='daily':print(data.round(6).to_string(index=False))
if __name__=='__main__':compare(*map(Path,sys.argv[1:]))
