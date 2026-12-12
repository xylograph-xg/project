"""Common-background sensitivity and gain/background-invariant shape contrasts."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import brentq
from theory_lab.window_deletion.channel_audit import PREVIOUS, RUN
from theory_lab.cross_material_kinetics.oqao import extract
from theory_lab.cross_material_kinetics.window import lifetime

CENTRES = np.arange(12.5, 100, 5.)


def contrast(y):
    a, b, c = np.mean(np.asarray(y).reshape(3, 6), axis=1)
    ratio = (a-b) / (b-c) if b != c else None
    return dict(bands=[a,b,c], ratio=ratio,
                exponential_equivalent_us=30 / np.log(ratio) if ratio and ratio>1 else None)


def details(bins, estimates, predictions):
    bins = np.asarray(bins)
    limit = float(min(bins))
    def slope(b):
        return 1 / lifetime(bins-b, CENTRES)
    target = {}
    for key, fit in predictions.items():
        def deviation(b):
            return slope(b) - 1/fit
        # Scan intervals to detect multiple solutions if late bins are nonmonotone.
        grid = np.r_[np.linspace(-5*max(bins), 0, 101),
                     limit * (1 - np.geomspace(1, 1e-12, 301))[1:]]
        roots = [brentq(deviation, a, b, xtol=1e-15) for a,b in zip(grid, grid[1:])
                 if deviation(a)*deviation(b) < 0]
        target[key] = dict(target_us=fit, roots_plot_units=roots,
                            root_over_tail=[b / estimates["late"] for b in roots]
                            if estimates.get("late",0)>0 else [])
    corrected = {k: float(1 / slope(b)) if b < limit else None for k,b in estimates.items()}
    return dict(maximum_admissible_background_exclusive=limit, proxies=estimates,
                conditional_lifetimes_us=corrected, target_matching=target, contrast=contrast(bins))


def run():
    oq = json.loads((PREVIOUS/"oqao.json").read_text())
    _, *traces = extract()
    output = []
    for o, (t,y) in zip(oq, traces):
        estimates = {name:float(np.mean(y[(t>=a) & (t<b)])) for name,a,b in
                    [("pre", -15,-2), ("late", 500,590)]}
        models = {name:o["optical"]["core_"+name] for name in ("full","schur")}
        analysis = details(o["measured_bins"],estimates,{k:v["fit_us"] for k,v in models.items()})
        analysis["model_contrasts"] = {k:contrast(v["bin_flux_per_us"]) for k,v in models.items()}
        output.append(dict(sample=o["sample"],source="OQAO",**analysis))
    preds={o["sample"]:o for o in json.loads((RUN/"hu-prediction.json").read_text())}
    for row in json.loads((RUN/"hu-observations.json").read_text()):
        obs=row["observation"]
        if not obs.get("fit_us"): continue
        rates=preds[row["sample"]]["readouts"]["fluorescence"]["lifetime_us"]
        estimates={}
        if "tail_after_150us" in obs: estimates["late"]=obs["tail_after_150us"]["mean"]
        analysis=details(obs["bin_means"],estimates,rates)
        output.append(dict(sample=row["sample"],source=row["matrix"],**analysis))
    (RUN/"background.json").write_text(json.dumps(output,indent=2,allow_nan=False)+"\n")
    for o in output:
        print(o["sample"],o["source"],o["conditional_lifetimes_us"],round(o["contrast"]["ratio"],3),
              o["target_matching"]["full"])


if __name__=="__main__":
    run()
