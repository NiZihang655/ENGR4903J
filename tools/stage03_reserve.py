"""Find the least daily SOC shortfall, then minimize storage throughput."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import loadmat, savemat
from scipy.optimize import linprog
from scipy.sparse import lil_matrix, csr_matrix, vstack

STORAGE_ROWS = [5, 6, 9, 11]
RATING = [3000, 1800, 4000, 2000]


def solve(hours, net, start_wh, capacity, target, feasibility_only=False):
    # Variables per hour: signed watts, ending Wh, absolute watts (four each).
    count = len(hours)
    days = count // 24 if target is not None and not feasibility_only else 0
    width = count*12 + days*4
    eq = lil_matrix((count*4, width))
    rhs = np.zeros(count*4)
    ub = lil_matrix((count*9+days*8, width))
    upper = np.zeros(ub.shape[0])
    bounds = []
    row = 0
    for t, h in enumerate(hours):
        i = 12*t
        for k, rating in enumerate(RATING):
            node = f"DESD{k+1}"
            req = h["storage_power_w"].get(node)
            limit = rating if node in h["connected_storage"] else 0
            if req is not None and abs(req) > limit:
                raise ValueError(f"D{t//24+1} {t%24:02d}:00 {node}: power_w={req} exceeds available {limit} W")
            bounds.append((req,req) if req is not None else (-limit,limit))
            j = 4*t+k
            eq[j,i+k] = eq[j,i+4+k] = 1
            if t:
                eq[j,i-8+k] = -1
            else:
                rhs[j] = start_wh[k]
            for sign in (1,-1):
                ub[row,i+k], ub[row,i+8+k] = sign,-1
                row += 1
        bounds.extend(zip(capacity*.1,capacity*.8))
        bounds.extend([(0,None)]*4)
        gen = h["generators"]
        if not (h["grid_available"] and h["grid_tie_closed"]) and any(gen.values()):
            ub[row,i:i+4] = -1
            upper[row] = .85*(4000*gen["Gen1"]+6000*gen["Gen2"])-net[t]
            row += 1
        if days and t%24 == 23:
            for k in range(4):
                for sign in (1,-1):
                    ub[row,i+4+k] = sign
                    ub[row,count*12+(t//24)*4+k] = -1
                    upper[row] = sign*capacity[k]*target/100
                    row += 1
    bounds.extend([(0,None)]*(days*4))
    obj = np.zeros(width)
    obj[count*12:] = 1
    kwargs = dict(A_eq=eq.tocsr(), b_eq=rhs, bounds=bounds, method="highs")
    a, b = ub[:row].tocsr(), upper[:row]
    if days:
        first = linprog(obj, A_ub=a, b_ub=b, **kwargs)
        if not first.success:
            return first
        a = vstack([a,csr_matrix(obj)])
        b = np.r_[b,first.fun+1e-7]
    obj[:] = 0
    if not feasibility_only:
        obj[:count*12].reshape(count,12)[:,8:] = 1
    return linprog(obj, A_ub=a, b_ub=b, **kwargs)


def schedule(job, folder):
    hours = json.loads((job/"hours.json").read_text(encoding="utf8"))
    scene = json.loads((job/"scenario.json").read_text(encoding="utf8"))
    cfg = json.loads((folder/"compiled.json").read_text(encoding="utf8"))["storage_initialization"]
    cap = np.array(cfg["E_capacity_Wh"],dtype=float)
    init = np.array(cfg["E_init_Wh"],dtype=float)
    for hour in hours:
        for node, percent in hour["arrivals"].items():
            k = int(node[-1])-1
            init[k] = cap[k]*percent/100
    data = loadmat(folder/"reserve_input.mat")
    if "initialWh" in data:
        np.testing.assert_allclose(init,data["initialWh"].ravel())
    plans = data["plans"]
    net = plans[[1,4,8,12]].sum(axis=0)-plans[[0,3,10]].sum(axis=0)
    target = scene["terminal_soc_percent"]
    # Preserve the accepted template's LP ordering and solution on the fast path.
    state = init.copy()
    blocks = []
    for start in range(0,len(hours),24):
        rows, upper, limits = [], [], []
        for t,h in enumerate(hours[start:start+24]):
            for k,rating in enumerate(RATING):
                node = f"DESD{k+1}"
                limit = rating if node in h["connected_storage"] else 0
                req = h["storage_power_w"].get(node)
                if req is not None and abs(req) > limit:
                    raise ValueError(f"D{1+start//24} {t:02d}:00 {node}: {req} W exceeds available {limit} W")
                limits.append((req,req) if req is not None else (-limit,limit))
            gen = h["generators"]
            if not (h["grid_available"] and h["grid_tie_closed"]) and any(gen.values()):
                row = np.zeros((24,4))
                row[t,:] = -1
                rows.append(row.ravel())
                upper.append(.85*(4000*gen["Gen1"]+6000*gen["Gen2"])-net[start+t])
            for k in range(4):
                row = np.zeros((24,4))
                row[:t+1,k] = 1
                rows.extend([row.ravel(),-row.ravel()])
                upper.extend([state[k]-.1*cap[k],.8*cap[k]-state[k]])
        eye = np.eye(96)
        a = np.block([[np.asarray(rows),np.zeros((len(rows),96))],[eye,-eye],[-eye,-eye]])
        eq = np.c_[np.tile(np.eye(4),(1,24)),np.zeros((4,96))]
        part = linprog(np.r_[np.zeros(96),np.ones(96)], A_ub=a,b_ub=np.r_[upper,np.zeros(192)],
                       A_eq=eq if target is not None else None,
                       b_eq=state-cap*target/100 if target is not None else None,
                       bounds=limits+[(0,None)]*96,method="highs")
        if not part.success:
            break
        block = part.x[:96].reshape(24,4)
        blocks.append(block)
        state -= block.sum(axis=0)
    if len(blocks)*24 != len(hours):
        result = solve(hours,net,init,cap,target)
        if not result.success:
            low,high = 1,len(hours)
            while low < high:
                mid = (low+high)//2
                if solve(hours[:mid],net[:mid],init,cap,None,True).success:
                    low = mid+1
                else:
                    high = mid
            t = low-1
            raise ValueError(f"D{t//24+1} {t%24:02d}:00: SOC, explicit power and island reserve constraints conflict.")
        blocks = [result.x[:len(hours)*12].reshape(-1,12)[:,:4]]
    savemat(folder/"reserve_schedule.mat", {"storage": np.vstack(blocks).T})


if __name__ == "__main__":
    schedule(Path(sys.argv[1]),Path(sys.argv[2]))
