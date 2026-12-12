"""Check frozen inputs, score arithmetic, occupation bounds and reciprocal links."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json
import math
import re
from pathlib import Path
import numpy as np

from theory_lab.window_deletion.channel_audit import RUN, SOURCE, PREVIOUS
from theory_lab.window_deletion.catalog import SOURCE_INDICES, digest


def load(name):
    return json.loads((RUN/name).read_text())


def compare_nested(computed, archived):
    if isinstance(archived,dict):
        assert computed.keys()==archived.keys()
        for key in archived:
            compare_nested(computed[key],archived[key])
    elif isinstance(archived,list):
        assert len(computed)==len(archived)
        for a,b in zip(computed,archived):
            compare_nested(a,b)
    elif isinstance(archived,(int,float)) and not isinstance(archived,bool):
        assert math.isclose(computed,archived,rel_tol=1e-7,abs_tol=1e-11),(computed,archived)
    else:
        assert computed==archived,(computed,archived)


def check_extensions():
    first=load("first-hit.json")
    assert first["early_control"]["certified"] and not first["late_control"]["certified"]
    assert first["late_control"]["return_250us_witness"]["hard_relative_pct"] < -70.
    assert all(not first[x]["certified"] and abs(first[x]["hard_relative_to_dark_sink_pct"])>10.
               for x in ("DQAO","DABNA-1","BNOO","BNSS","BNSeSe"))
    tol=load("tolerance.json")
    assert all(x["complete"] and x["excluded_fraction"]==1.
               and x["nodes"]==2*x["leaves"]-1 and x["maximum_certified_lifetime_us"]<tol["target_min_lifetime_us"]
               for x in tol["tested_lower"])
    assert tol["tested_lower"][-1]["scale"]==6.18 and tol["feasible_scale"]<6.195
    assert tol["feasible_tau_us"]>=tol["target_min_lifetime_us"]
    outward=load("outward-rounding.json")
    assert outward["status"]=="pass" and outward["leaves"]==tol["tested_lower"][-1]["leaves"]
    # Independent matrix exponential applied directly at the gate edges.
    from scipy.linalg import expm
    from theory_lab.window_deletion.rate_intervals import EDGES,CENTRES,PERIOD,measured_kernel,network,rows
    from theory_lab.window_deletion.channel_audit import generator
    from theory_lab.cross_material_kinetics.window import lifetime
    j,c,n=network(rows[0],tol["feasible_times_us"])
    k=generator(j,c+n)
    init=np.linalg.solve(np.eye(3)-expm(-k*PERIOD),np.eye(3)[0])
    F=np.linalg.solve(k.T,c) @ (np.eye(3)-expm(-k*5))
    delays,mass=measured_kernel()
    state=sum(w*(expm(-k*(EDGES[0]-d))@init) for d,w in zip(delays,mass))
    ys=[]
    for _ in CENTRES:
        ys.append(F@state)
        state=expm(-k*5)@state
    assert abs(lifetime(ys,CENTRES)-tol["feasible_tau_us"])<1e-6
    panels=load("oqao-figure5.json")["toluene"]
    base=load("rate-intervals.json")[0]["nominal_us"]
    lo,hi=panels["ink_extrema_us"]
    assert lo<base<hi and lo<panels["mid_us"]<hi
    scan=load("window-sensitivity.json")["summary"]["OQAO o-dichlorobenzene"]
    assert scan["static_within_model_10pct"]==scan["windows"] and scan["static_within_obs_10pct"]==0
    for hyp in load("late-channel.json")[0]["hypotheses"].values():
        assert any(abs(r["lifetime_us"]-59.611)<.001 for r in hyp["solutions"])
    tc=load("ta-compatibility.json")
    si=tc["samples"]["toluene"]["SI_S2"]["comparisons"]
    example=max(si,key=lambda x:x["PL_ratio_over_bound"])
    assert abs(example["upper_PL_ratio"]-.18714)<1e-5 and example["PL_ratio_over_bound"]>1.42
    assert example["TA_kernel_symmetric_slack_us"]>1.3
    assert all(x["status"]=="compatible" for x in tc["samples"]["toluene"]["Fig5_ink_center"]["comparisons"])
    assert tc["simulation_check"]["maximum_ratio_to_bound"]<1
    assert load("count-design.json")["0.0"]["schur"]["total_gated_photons"]==30824
    q=load("quench-certificate.json")["DQAO"][3]
    assert q["absolute_deficit_error"]==.01 and max(map(abs,q["relative_lifetime_pct"]))<2.12
    return dict(cross_readout_simulations=tc["simulation_check"]["models"],
                expanded_rate_box_terminal_regions=tol["tested_lower"][-1]["leaves"],
                independent_parameter_witness_lifetime_us=lifetime(ys,CENTRES))


def main():
    frozen=0
    for f in RUN.glob("*.sha256"):
        for line in f.read_text().splitlines():
            value,name=line.split(None,1)
            assert digest(RUN/name.strip())==value,(f,name)
            frozen+=1
    for row,old in zip(load("channel-audit.json"),reversed(json.loads((PREVIOUS/"kinluv.json").read_text()))):
        assert row["source"]==old["sample"]
        for tag,x in row["predictions"].items():
            assert abs(x["primary_us"]/old["optics"][tag]["fit_us"]-1)<1e-9
    assert hashlib.md5((RUN/"zou-supp.pdf").read_bytes()).hexdigest()=="35bddbd151e6bd87bb9433ad79443d13"
    assert hashlib.md5((RUN/"shizu2024-sup.pdf").read_bytes()).hexdigest()=="ed98398fe14524e5739b1bfbfea9d033"
    for rec,randomized in zip(load("rate-intervals.json"),load("uniformized.json")):
        b=np.array(rec["box_photons"]);u=np.array(randomized["bin_mass"])
        assert np.all(u[0]<=b[0]+5e-11) and np.all(u[1]>=b[1]-5e-11)
        assert rec["sample"]==randomized["sample"]
    assert load("uniformized.json")[0]["lifetime_us"][1]<43.42
    for o in load("occupation-bounds.json"):
        if o["shared_error_interval_pct"]:
            lo,hi=o["shared_error_interval_pct"]
            assert lo<=o["exact_relative_pct"]<=hi
    for row in load("hu-observations.json"):
        assert len(row["observation"]["points_per_bin"])==18
        assert min(row["observation"]["points_per_bin"])==500
    results=load("score.json")["counts"]["0.1"]
    for tag in ("thermal hard","gap hard","unconditional static","full reference"):
        assert results["Hu_workbook_primary"][tag]["point_fail"]==3
        assert results["Hua_followup_film_and_missing_solution"][tag]["point_fail"]==2
    assert results["Hua_followup_film_and_missing_solution"]["Hu transfer"]["point_pass"]==2
    for z in load("selective-quench.json").values():
        np.testing.assert_allclose(z["inverse_recovered"],[z["mean_occupation_us"],z["photon_fraction_visiting"]],rtol=1e-6)
    real_paths=[]
    for f in [*RUN.glob("*.md"),SOURCE/"README.md"]:
        for t in re.findall(r"\]\(([^)\n]+)\)",f.read_text()):
            if t.startswith(("http", "#")): continue
            path=f.parent/t.split("#",1)[0]
            assert not Path(t).is_absolute() and path.exists(),(f,t)
            real_paths.append(t)
    idx=load("reverse-index.json")
    for edge in ["parent","entry","models"]:
        assert (RUN/idx[edge]).is_file()
    for p in SOURCE_INDICES:
        back=json.loads(p.read_text())["window_deletion_20261203"]
        assert (p.parent/back).resolve()==RUN/"reverse-index.json"
    model=next(x for x in json.loads((RUN/idx["models"]).read_text()) if x["key"]=="yield")["gated_emission"]
    assert ((RUN/idx["models"]).parent/model["index"]).resolve()==RUN/"reverse-index.json"
    assert any((RUN.parent/r["path"]).resolve()==RUN/"reverse-index.json" for r in
               json.loads((RUN.parent/"reverse-index.json").read_text())["items"])
    output=dict(status="pass",frozen_hashes=frozen,new_primary_materials=3,additional_film_records=2,
                incomplete_solution_records=2,external_calibrated_experimental_certificates=0,
                solved_S10_and_BN_multiprecision_cases=sum(len(m) for m in load("precision.json").values()),
                verified_relative_markdown_links=len(real_paths),backlinks=len(SOURCE_INDICES)+2)
    output.update(check_extensions())
    (RUN/"verification.json").write_text(json.dumps(output,indent=2)+"\n")
    print(output)


if __name__=="__main__":
    main()
