"""Test fixed spectral shapes and externally specified PL modes on the digitized TA bands."""
import json
from itertools import combinations
from research_paths import RESEARCH

import numpy as np
from scipy.optimize import linprog


RUN = RESEARCH / "triplet-ta-spectra"
TIMES = [10,20,50,100,200,500,1000]


def minimax(design, target, error, bounds):
    """Smallest common error multiplier allowing every measured point."""
    matrix = np.vstack((design,-design))
    inequalities = np.column_stack((matrix,-np.tile(error,2)))
    objective = [0.]*len(bounds)+[1.]
    fit = linprog(objective,A_ub=inequalities,b_ub=np.r_[target,-target],
                  bounds=[*bounds,(0,None)],method="highs")
    if not fit.success:
        raise ValueError(fit.message)
    model = design @ fit.x[:-1]
    assert np.all(np.abs(target-model)<=error*fit.fun+1e-7)
    return float(fit.fun), fit.x[:-1]


def triplet_fit(bands,times):
    usable = [v for v in bands.values() if v["available"]]
    wavelengths = np.array([v["mean_nm"] for v in usable])
    signal = np.array([[v["values"][str(t)]["mOD"] for v in usable] for t in times])
    errors = np.array([[v["values"][str(t)]["error_mOD"] for v in usable] for t in times])
    # Per-band box shares the largest of the three reading radii. The weight of
    # the two endpoint errors sums to one, giving two radii including the middle.
    envelope = 2*np.max(errors,axis=0)
    background = [np.ones(len(usable)), (wavelengths-660)/100]
    output = dict(bands_nm=wavelengths.tolist())
    for degree,mode in enumerate(("static_only","grey","linear")):
        scales = []
        for middle in (1,0,2):
            left,right = [i for i in range(3) if i!=middle]
            design = np.column_stack([signal[left]-signal[right],*background[:degree]])
            scale,_ = minimax(design,signal[middle]-signal[right],envelope,
                              [(0,1)]+[(None,None)]*degree)
            scales.append(scale)
        output[mode] = dict(chronological=scales[0],any_order=min(scales))
    # Chronological interpolation. Bound the tilt of the middle spectrum relative
    # to the interpolated endpoints that suffices at one reading radius.
    curve = np.column_stack((signal[0]-signal[2],*background))
    target = signal[1]-signal[2]
    constraints = np.c_[np.vstack([curve,-curve]),np.zeros(2*len(target))]
    constraints = np.vstack((constraints,[0,0,1,-1],[0,0,-1,-1]))
    fit = linprog([0,0,0,1],A_ub=constraints,b_ub=np.r_[target+envelope,-target+envelope,0,0],
                  bounds=[(0,1),(None,None),(None,None),(0,None)],method="highs")
    output["minimum_tilt_mOD_per_100nm"] = float(fit.fun) if fit.success else None
    return output


def global_shape(bands):
    """Bound the all-delay error for one spectrum with independent linear backgrounds."""
    usable = [b for b in bands.values() if b["available"]]
    waves = np.array([b["mean_nm"] for b in usable])
    observations = np.array([[b["values"][str(t)]["mOD"] for b in usable] for t in TIMES])
    errors = np.array([[b["values"][str(t)]["error_mOD"] for b in usable] for t in TIMES])
    nt,nw = observations.shape
    factors = np.column_stack((np.ones(nw),(waves-660)/100))
    spatial = np.eye(nw)-factors @ np.linalg.pinv(factors)
    centered = (observations-observations.mean(axis=0)) @ spatial
    scores,singular,_ = np.linalg.svd(centered,full_matrices=False)
    lower = np.linalg.norm(singular[1:])/np.linalg.norm(errors)
    # For fixed temporal amplitudes all remaining parameters enter linearly.
    # A feasible solution is an upper bound, including when the amplitudes have
    # been chosen from the data. A large upper bound does not exclude a model.
    columns = np.column_stack((np.tile(np.eye(nw),(nt,1)),
                               np.kron(scores[:,0,None],np.eye(nw)),
                               np.kron(np.eye(nt),factors)))
    upper,params = minimax(columns,observations.ravel(),errors.ravel(),
                           [(None,None)]*columns.shape[1])
    assert lower <= upper+1e-8
    return dict(bands_nm=waves.tolist(),lower=float(lower),witness_upper=upper,
                testable=nw>=4,singular_values_mOD=singular.tolist(),
                temporal_amplitudes=scores[:,0].tolist(),predicted_mOD=(columns@params).reshape(nt,nw).tolist())


def exact_three_spectra(bands, times):
    """Propagate the three individual reading intervals at each trial mixing weight."""
    selected = list(bands.values())
    wavelength = np.array([v["mean_nm"] for v in selected])
    signal = np.array([[v["values"][str(t)]["mOD"] for v in selected] for t in times])
    errors = np.array([[v["values"][str(t)]["error_mOD"] for v in selected] for t in times])
    scales, uniform = [], []
    bounds = [(0, 1), (None, None), (None, None)]
    for middle in (1, 0, 2):
        left, right = [i for i in range(3) if i != middle]
        target = signal[middle] - signal[right]
        design = np.column_stack((signal[left] - signal[right],
                                  np.ones(len(wavelength)), (wavelength - 660) / 100))
        epsilon, _ = minimax(design, target, 2 * np.ones_like(target), bounds)
        uniform.append(epsilon)
        # At fixed radius the propagated error is affine in the unknown weight.
        lo, hi = 0., epsilon / errors.min() + 1.
        for _ in range(36):
            radius = (lo + hi) / 2
            matrix = np.vstack((design, -design))
            matrix[:, 0] -= radius * np.tile(errors[left] - errors[right], 2)
            rhs = np.r_[target, -target] + radius * np.tile(errors[middle] + errors[right], 2)
            fit = linprog([0, 0, 0], A_ub=matrix, b_ub=rhs, bounds=bounds, method="highs",
                          options={"primal_feasibility_tolerance": 1e-9})
            if fit.success:
                hi = radius
            elif fit.status == 2:
                lo = radius
            else:
                raise ValueError(fit.message)
        scales.append(hi)
    return dict(times_ns=list(times), nominal_bands_nm=list(map(int, bands)),
                attained_mean_nm=wavelength.tolist(), signal_mOD=signal.tolist(),
                reading_radius_mOD=errors.tolist(), middle_times_ns=[times[i] for i in (1,0,2)],
                radius_by_middle=scales, any_order_radius=min(scales), uniform_epsilon_mOD=min(uniform))


def locate_toluene_contrast(bands):
    """Post hoc search. Use the same visible columns across all seven delays."""
    available = {k: v for k, v in bands.items() if v["available"]}
    by_time = [(triplet_fit(available, ts)["linear"]["any_order"], ts)
               for ts in combinations(TIMES, 3)]
    best_scale, times = max(by_time)
    by_band = []
    for names in combinations(available, 4):
        subset = {name: available[name] for name in names}
        by_band.append((triplet_fit(subset, times)["linear"]["any_order"], names))
    four_scale, names = max(by_band)
    selected = {name: available[name] for name in names}
    return dict(time_comparisons=len(by_time), four_band_comparisons=len(by_band),
                conservative_full_scale=best_scale, conservative_four_band_scale=four_scale,
                four_bands=exact_three_spectra(selected, times),
                all_bands=exact_three_spectra(available, times))


def kinetic_test(bands, wavelengths, fast, slow):
    if any(not bands[str(n)]["available"] for n in wavelengths):
        return dict(available=False)
    selected = [bands[str(n)] for n in wavelengths]
    if len(selected)==3:
        left,peak,right = [v["mean_nm"] for v in selected]
        f = (right-peak)/(right-left)
        weights = np.array([-f,1.,-(1-f)])
    else:
        weights = np.ones(1)
    obs = np.array([[b["values"][str(t)]["mOD"] for b in selected] for t in TIMES]) @ weights
    error = np.array([[b["values"][str(t)]["error_mOD"] for b in selected] for t in TIMES]) @ abs(weights)
    t = np.array(TIMES)*1e-9
    basis = np.column_stack([np.ones(len(t)),np.exp(-fast*t),np.exp(-slow*t)])
    free = [(None,None)]*3
    train = basis[:5]
    train_scale,_ = minimax(train,obs[:5],error[:5],free)
    all_scale,_ = minimax(basis,obs,error,free)
    out = dict(available=True, value_mOD=obs.tolist(),error_mOD=error.tolist(),
               training_scale=train_scale,all_times_scale=all_scale,predictions={})
    for radius in (1,2):
        intervals = []
        if train_scale>radius+1e-8:
            continue
        for vector in basis[5:]:
            limits = []
            for sign in (1,-1):
                fit = linprog(sign*vector,A_ub=np.vstack([train,-train]),
                              b_ub=np.r_[obs[:5],-obs[:5]]+radius*np.tile(error[:5],2),
                              bounds=free,method="highs")
                if not fit.success:
                    raise ValueError(fit.message)
                limits.append(float(sign*fit.fun))
            intervals.append(limits)
        out["predictions"][radius] = intervals
    return out


def crosscheck(panels,label):
    other = label[:3]+("300" if label.endswith("250") else "250")
    checks = {}
    for pairing in (label,other):
        values = []
        for t,reading in panels[label]["point660"].items():
            point = reading["mOD"]
            trace = panels[pairing]["check_660"][t]
            lo,hi = reading["limits_mOD"]
            lo_t,hi_t = trace["limits_cf_mOD"]
            values.append(dict(t_ns=int(t),spectrum=point,trace=trace["panel_cf_mOD"],
                               relative=trace["panel_cf_mOD"]/point-1,
                               intervals_overlap=(lo<=hi_t and lo_t<=hi)))
        checks[pairing] = values
    return checks


def main():
    data = json.loads((RUN/"bands.json").read_bytes())
    rows = json.loads((RESEARCH/"triplet-transfer-rates/observations.json").read_bytes())["rows"]
    results = {}
    for label,panel in data.items():
        row = next(r for r in rows if r["solvent"]==label[:3] and r["T_K"]==int(label[3:]))
        all_bands = panel["groups"]["-".join(map(str,TIMES))]
        fast,slow = row["k_p_s"],row["k_d_s"]
        kinetics = {}
        for choice in ([515,660,730],[605,660,730],[660]):
            key = "-".join(map(str,choice))
            kinetics[key] = kinetic_test(all_bands,choice,fast,slow)
            if kinetics[key]["available"]:
                alternate = kinetic_test(all_bands,choice,row["k_p_ns_fit_s"],slow)
                kinetics[key]["ns_fast_all_times_scale"] = alternate["all_times_scale"]
                if label.startswith("DCM"):
                    other = next(r for r in rows if r["solvent"]=="DCM" and r["T_K"]!=row["T_K"]
                                 and r["T_K"] in (250,300))
                    swapped = kinetic_test(all_bands,choice,other["k_p_s"],other["k_d_s"])
                    kinetics[key]["other_DCM_temperature_all_times_scale"] = swapped["all_times_scale"]
        shapes = {}
        for group,bands in panel["groups"].items():
            times = list(map(int,group.split("-")))
            if len(times)==3:
                shapes[group] = triplet_fit(bands,times)
        results[label] = dict(shape=shapes,global_shape=global_shape(all_bands),
                              kinetics=kinetics,check_660=crosscheck(data,label))
        if label == "TOL250":
            results[label]["exploratory_contrast"] = locate_toluene_contrast(all_bands)
    print(json.dumps(results,indent=2))


if __name__=="__main__":
    main()
