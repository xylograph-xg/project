"""Find the first expansion of the published time-constant box compatible with S2."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from functools import cache
import gzip
import hashlib
import itertools
import json
import numpy as np
from scipy.linalg import expm
from scipy.optimize import brentq
from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS, generator
from theory_lab.window_deletion.rate_intervals import SIGMA,rows,measured_kernel,exact,lifetime,CENTRES,network
from theory_lab.window_deletion.two_mode_bounds import envelope

ROW=rows[0]
TIMES=np.array(ROW[2:])
DELTA=SIGMA[0]
kernel = cache(measured_kernel)


def domain(scale):
    return TIMES*((TIMES-DELTA)/TIMES)**scale, TIMES*((TIMES+DELTA)/TIMES)**scale


def corners(scale):
    lo,hi=domain(scale)
    candidates=[np.where(bits,hi,lo) for bits in itertools.product((False,True),repeat=5)]
    fits=[lifetime(exact(ROW,x,kernel()),CENTRES) for x in candidates]
    i=int(np.argmax(fits))
    return fits[i],candidates[i]


def certify(scale,target,max_nodes=4000000,record_tree=False):
    low,high=domain(scale)
    lower=low[None,:];upper=high[None,:]
    depth=0;total=0;leaves=0;fraction=0.;max_life=0.
    traversal=hashlib.sha256()
    tree=[]
    while len(lower):
        partial=[]
        survivors_lo=[];survivors_hi=[]
        for start in range(0,len(lower),1024):
            lo=lower[start:start+1024];hi=upper[start:start+1024]
            kl,_=envelope(lo,hi,ROW,kernel())
            safe=kl>1/target
            if record_tree: partial.append(safe)
            leaves+=int(safe.sum());fraction+=int(safe.sum())*2.0**(-depth)
            if np.any(safe): max_life=max(max_life,float(1/kl[safe].min()))
            traversal.update(np.packbits(safe).tobytes())
            total+=len(lo)
            if not np.all(safe):
                survivors_lo.append(lo[~safe]);survivors_hi.append(hi[~safe])
        if record_tree:
            decisions=np.full(len(lower),-1,dtype=int)
            pending=~np.concatenate(partial)
        if not survivors_lo:
            if record_tree: tree.append([decisions.tolist(),[]])
            break
        lo=np.concatenate(survivors_lo);hi=np.concatenate(survivors_hi)
        if total>=max_nodes:
            return dict(scale=scale,complete=False,excluded_fraction=fraction,nodes=total,
                        unresolved=len(lo),tree_sha256=traversal.hexdigest())
        # Split the log-time coordinate that most loosens the proved rate bound.
        # Try all five splits in batches. Optimise the worse of the two child bounds.
        selected=[]
        for start in range(0,len(lo),256):
            a=lo[start:start+256];b=hi[start:start+256];m=np.sqrt(a*b)
            scores=[]
            for j in range(5):
                short=b.copy();long=a.copy()
                short[:,j]=m[:,j];long[:,j]=m[:,j]
                left=envelope(a,short,ROW,kernel())[0]
                right=envelope(long,b,ROW,kernel())[0]
                scores.append(np.minimum(left,right))
            selected.extend(np.argmax(scores,axis=0))
        axis=np.asarray(selected)
        idx=np.arange(len(lo))
        mid=np.sqrt(lo[idx,axis]*hi[idx,axis])
        if record_tree:
            decisions[pending]=axis
            tree.append([decisions.tolist(),mid.tolist()])
        left_hi=hi.copy();left_hi[idx,axis]=mid
        right_lo=lo.copy();right_lo[idx,axis]=mid
        lower=np.concatenate((lo,right_lo));upper=np.concatenate((left_hi,hi))
        depth+=1
    assert fraction==1.
    if record_tree:
        delays,masses=kernel()
        packet=dict(scale=str(scale), levels=tree, nominal_times_us=TIMES.tolist(), deviations_us=DELTA.tolist(),
                    singlet_ns=ROW[:2], delays_us=delays.tolist(), mass=masses.tolist())
        (RUN/"tolerance-tree.json.gz").write_bytes(gzip.compress(json.dumps(packet,separators=(",",":")).encode(),mtime=0))
    return dict(scale=scale,complete=True,excluded_fraction=fraction,nodes=total,leaves=leaves,
                max_depth=depth,maximum_certified_lifetime_us=max_life,tree_sha256=traversal.hexdigest())


def compare_ta(params, observed):
    # TA used a separate 700 Hz pump. Use its S preparation and E-only readout,
    # and compare on six native time points with one freely fitted common gain.
    j, c, nr = network(ROW, params)
    k = generator(j, c+nr)
    t = np.array(observed["native_us"])
    amp = np.asarray(observed["native_y"])
    prep = np.linalg.solve(np.eye(3)-expm(-k*1.e6/700.), np.eye(3)[0])
    values = np.array([(expm(-k*v) @ prep)[1] for v in t])
    residual = np.log(values/amp)
    residual -= residual.mean()
    return dict(predicted_last_over_first=values[-1]/values[0], observed_last_over_first=amp[-1]/amp[0],
                centered_log_rms=float(np.sqrt(np.mean(residual**2))), native_times_us=t.tolist())


def run():
    obs=json.loads((PREVIOUS/"oqao.json").read_text())[0]
    threshold=.9*obs["measured_fit_conditional_90_us"][0]
    witness_scale=brentq(lambda s:corners(s)[0]-threshold,1.,10.,xtol=1e-10)
    hi=witness_scale+1e-5
    witness,params=corners(hi)
    assert witness>=threshold
    records=[]
    for lower in [np.floor(hi*10)/10, np.floor(hi*50)/50]:
        if records and lower==records[-1]["scale"]:continue
        record=certify(lower,threshold,record_tree=lower==np.floor(hi*50)/50)
        records.append(record);print(record,flush=True)
    result=dict(target_min_lifetime_us=threshold,extent="independent logarithmic expansion of published asymmetrical endpoints",
                tested_lower=records,feasible_scale=hi,feasible_times_us=params.tolist(),feasible_tau_us=witness)
    ta = json.loads((RUN/"ta-shape.json").read_text())[0]["TA_measured_early"]
    result["TA_700Hz_at_native_points"] = {name:compare_ta(x,ta) for name,x in
                                          [("nominal",TIMES),("witness",params)]}
    (RUN/"tolerance.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    run()
