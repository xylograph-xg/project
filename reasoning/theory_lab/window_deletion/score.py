"""Frozen comparison in a common 10–100 us window. Count records and abstentions."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from collections import Counter
from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS


def score(rows, tolerance):
    summary={}
    for method in ["thermal hard","gap hard","unconditional static","certified empirical","full reference","Hu transfer"]:
        ctr=Counter()
        for r in rows:
            if r["source"]=="Hu Fig2d" and method=="Hu transfer":
                continue
            if not r.get("measured"):
                ctr["missing_full_window"]+=1
                continue
            estimates=r["predictions"]
            if method=="certified empirical":
                if r["frozen_experiment_choice"].startswith("abstain"):
                    ctr["abstain"]+=1
                    continue
                prediction=estimates[r["frozen_experiment_choice"]]
            elif method in ("thermal hard","gap hard"):
                use_hard=r["thermal_fraction"]<.01 if method=="thermal hard" else r["gap_eV"]>5*8.617333262e-5*298
                prediction=estimates["hard" if use_hard else "full"]
            elif method=="Hu transfer":
                prediction=r["hu_transfer"]
            else:
                prediction=estimates["static" if method=="unconditional static" else "full"]
            ctr["point_pass" if abs(prediction/r["measured"]-1)<=tolerance else "point_fail"]+=1
        summary[method]=dict(ctr)
    return summary


def main():
    p={x["sample"]:x for x in json.loads((RUN/"hu-prediction.json").read_text())}
    rows=[]
    hu={}
    for x in json.loads((RUN/"hu-observations.json").read_text()):
        if x["matrix"]!="film": continue
        name=x["sample"]
        hu[name]=x["observation"]["fit_us"]
        rows.append(dict(source="Hu Fig2d",sample=name,measured=hu[name],
                         predictions=p[name]["readouts"]["fluorescence"]["lifetime_us"]))
    new=json.loads((RUN/"hua-observations.json").read_text())
    for name in ("BNOO","BNSS"):
        rows.append(dict(source="Hua Fig4d",sample=name,measured=new[name]["reconstructed_us"],
                         hu_transfer=hu[name],predictions=p[name]["readouts"]["fluorescence"]["lifetime_us"]))
    for row in rows:
        item=p[row["sample"]]
        row.update(thermal_fraction=item["electronic_fraction_298K"],gap_eV=item["gap_eV"],
                   frozen_experiment_choice=item["readouts"]["fluorescence"]["experiment_choice"])
    missing=[dict(source="Hua Fig4c",sample=name) for name in ("BNOO","BNSS")]
    dev=[]
    for x in json.loads((PREVIOUS/"oqao.json").read_text()):
        m=x["optical"];f=m["core_full"]["fit_us"];s=m["core_schur"]["fit_us"];y=x["measured_fit_us"]
        dev.append(dict(sample=x["sample"],relative_to_full_pct=100*(s/f-1),
                        static_relative_to_trace_pct=100*(s/y-1),full_relative_to_trace_pct=100*(f/y-1)))
    out=dict(primary_rows=rows, unmatched=missing, development_oqao=dev,counts={})
    for tol in (.05,.10):
        out["counts"][str(tol)]=dict(Hu_workbook_primary=score(rows[:3],tol),
                                     Hua_followup_film_and_missing_solution=score(rows[3:]+missing,tol))
    (RUN/"score.json").write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":
    main()
