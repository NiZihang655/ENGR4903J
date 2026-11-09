"""Day-end observations; planned and physical terminal SOC remain distinct."""
from pathlib import Path
import json,math

def day_end_summary(folder,storage,start,end):
    folder=Path(folder)
    cap=storage.get('E_capacity_Wh') or storage.get('E_max_Wh')
    targets=storage.get('E_target_Wh')
    planned_file=folder/'terminal_soc_verification.json'
    planned=json.loads(planned_file.read_text(encoding='utf-8')) if planned_file.is_file() else {}
    rows=[]
    for i,name in enumerate(storage['order']):
        actual=float(end[i]);initial=float(start[i])
        if not all(math.isfinite(x) and 0<=x<=100 for x in (actual,initial)):
            raise ValueError('Nonfinite or invalid day-end SOC')
        target=100*targets[i]/cap[i] if targets else None
        rows.append(dict(id=name,initial_soc_percent=initial,final_soc_percent=actual,
                         target_soc_percent=target,deviation_pp=None if target is None else actual-target,
                         energy_end_Wh=None if cap is None else cap[i]*actual/100,
                         planned_final_soc_percent=(planned.get('planned_final_soc_percent') or [None]*4)[i]))
    return dict(day=1,effective_end_seconds=86400,source_job_id=folder.name,storage=rows)
