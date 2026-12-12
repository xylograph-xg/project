"""训练 OLED 发光材料的峰位预测模型，或使用已保存的权重预测。"""

import argparse
import csv
import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.neural_network import MLPRegressor
from threadpoolctl import threadpool_limits

from tadf import HC, REVISION, ROOT, features, load_splits


def fit_models(x, y, val_x, val_y):
    candidates = [Ridge(alpha=a).fit(x, y) for a in (0.1, 1, 10, 100, 1000)]
    ridge = min(candidates, key=lambda m: mean_absolute_error(val_y, m.predict(val_x)))

    mean, scale = y.mean(), y.std()
    network = MLPRegressor(hidden_layer_sizes=(64,), batch_size=32, random_state=42)
    best_error = np.inf
    for epoch in range(1, 81):
        network.partial_fit(x, (y - mean) / scale)
        val_pred = network.predict(val_x) * scale + mean
        error = mean_absolute_error(val_y, val_pred)
        if error < best_error:
            best_error = error
            best_epoch = epoch
            best_network = deepcopy(network)
    settings = {
        "ridge_alpha": ridge.alpha,
        "mlp_epoch": best_epoch,
        "mlp_val_mae_eV": best_error,
    }
    return ridge, best_network, settings


def evaluate(y, predicted):
    if np.any(predicted <= 0):
        raise ValueError("预测能量必须为正数，无法换算波长")
    return {
        "mae_eV": mean_absolute_error(y, predicted),
        "mae_nm": mean_absolute_error(HC / y, HC / predicted),
        "r2_eV": r2_score(y, predicted),
    }


def predict_weights(model, x):
    hidden = np.maximum(0, x @ model["w1"] + model["b1"])
    mlp = (hidden @ model["w2"] + model["b2"]).squeeze(-1)
    return {
        "mlp": mlp * model["scale"] + model["mean"],
        "ridge": x @ model["ridge_w"] + model["ridge_b"],
    }


def plot_predictions(path, y, predictions, unseen):
    from matplotlib.figure import Figure

    fig = Figure(figsize=(9, 4.8), layout="constrained")
    axes = fig.subplots(1, 2, sharex=True, sharey=True)
    for ax, label in zip(axes, ("ridge", "mlp")):
        values = predictions[label]
        ax.plot([1.4, 4.2], [1.4, 4.2], "--", color="#8295a5", lw=1)
        for mask, color, group in (
            (~unseen, "#096d83", "Seen paper"),
            (unseen, "#ce5322", "Unseen paper"),
        ):
            ax.scatter(y[mask], values[mask], s=31, color=color, alpha=0.8,
                       label=f"{group} (n={mask.sum()})")
        ax.set_aspect("equal")
        ax.set_xlabel("Measured PL peak (eV)")
        ax.set_title(f"{label.upper()}    MAE {mean_absolute_error(y, values):.3f} eV")
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="upper left", frameon=False, fontsize=9)
    axes[0].set_ylabel("Predicted PL peak (eV)")
    fig.suptitle(f"TadfPL  /  Held-out molecules (n={len(y)})", fontsize=15)
    fig.savefig(path, dpi=155)


def train():
    splits, excluded = load_splits()
    solvents = sorted({r["solvent_smiles"] for r in splits["train"]})
    aliases = {r["solvent"].lower(): r["solvent_smiles"] for r in splits["train"]}
    x, y = {}, {}
    for name, rows in splits.items():
        x[name] = np.stack([
            features(r["canonical_smiles"], r["solvent_smiles"], solvents) for r in rows
        ])
        y[name] = np.array([float(r["eV"]) for r in rows])
    ridge, network, settings = fit_models(x["train"], y["train"], x["val"], y["val"])
    mean, scale = y["train"].mean(), y["train"].std()
    predictions = {
        "mean": np.full(len(y["test"]), mean),
        "ridge": ridge.predict(x["test"]),
        "mlp": network.predict(x["test"]) * scale + mean,
    }
    seen = {r["doi"].lower() for r in splits["train"] + splits["val"]}
    test = splits["test"]
    unseen = np.array([r["doi"].lower() not in seen for r in test])
    report = {
        "upstream_commit": REVISION,
        "rows": {k: len(v) for k, v in splits.items()},
        "excluded_ids": excluded,
        "unseen_solvent_ids": {
            k: [r["_id"] for r in rows if r["solvent_smiles"] not in solvents]
            for k, rows in splits.items()
        },
        "settings": settings,
        "test": {k: evaluate(y["test"], v) for k, v in predictions.items()},
        "unseen_doi_rows": int(unseen.sum()),
        "unseen_doi_test": {
            k: evaluate(y["test"][unseen], v[unseen]) for k, v in predictions.items()
        },
    }
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    destination = runs / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    with TemporaryDirectory(dir=runs) as tmp:
        out = Path(tmp)
        np.savez_compressed(
            out / "model.npz", solvents=solvents, aliases=json.dumps(aliases),
            mean=mean, scale=scale, w1=network.coefs_[0], w2=network.coefs_[1],
            b1=network.intercepts_[0], b2=network.intercepts_[1],
            ridge_w=ridge.coef_, ridge_b=ridge.intercept_,
        )
        with np.load(out / "model.npz") as saved:
            for name, values in predict_weights(saved, x["test"]).items():
                np.testing.assert_allclose(values, predictions[name], atol=1e-10)
        with (out / "test.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "doi", "unseen_doi", "smiles", "solvent", "measured_nm",
                             "measured_eV", "ridge_nm", "mlp_nm", "ridge_eV", "mlp_eV"])
            for i, row in enumerate(test):
                r, m = predictions["ridge"][i], predictions["mlp"][i]
                writer.writerow([row["_id"], row["doi"], unseen[i], row["canonical_smiles"],
                                 row["solvent"], row["standard_value"], y["test"][i],
                                 HC / r, HC / m, r, m])
        (out / "metrics.json").write_text(json.dumps(report, indent=2) + "\n")
        plot_predictions(out / "test.png", y["test"], predictions, unseen)
        out.rename(destination)
    print("模型       MAE (eV)   MAE (nm)   R² (eV)")
    for model, scores in report["test"].items():
        print(f"{model:8} {scores['mae_eV']:8.4f} {scores['mae_nm']:10.2f} {scores['r2_eV']:9.3f}")
    print(f"结果目录 {destination}")


def predict(smiles, solvent):
    files = sorted((ROOT / "runs").glob("2*/model.npz"))
    if not files:
        raise ValueError("尚无已训练模型，请先运行 train")
    with np.load(files[-1]) as model:
        aliases = json.loads(str(model["aliases"]))
        code = aliases.get(solvent.lower(), solvent)
        if code not in model["solvents"]:
            raise ValueError("训练集未包含该溶剂，可用名称：" + ", ".join(sorted(aliases)))
        x = features(smiles, code, model["solvents"])
        print(f"模型版本 {files[-1].parent.name}，溶剂 {solvent}")
        for label, energy in predict_weights(model, x).items():
            if energy <= 0:
                raise ValueError(f"{label} 预测能量超出物理范围")
            print(f"{label.upper():6} {energy:.4f} eV  {HC / energy:.2f} nm")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("train", help="训练、评估并保存模型")
    inference = commands.add_parser("predict", help="使用最近一次训练的权重预测")
    inference.add_argument("smiles")
    inference.add_argument("--solvent", required=True, help="例如 toluene、THF、CH2Cl2")
    args = parser.parse_args()
    try:
        with threadpool_limits(limits=1):
            if args.action == "train":
                train()
            else:
                predict(args.smiles, args.solvent)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
