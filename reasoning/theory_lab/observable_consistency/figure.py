"""Make the two data comparisons in the evening report from saved results."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from theory_lab.observable_consistency.gates import OUT
from matplotlib.ticker import MultipleLocator


def read(name):
    return json.loads((OUT / name).read_text())


def main():
    plt.rcParams.update(
        {
            "font.family": "PingFang SC",
            "axes.unicode_minus": False,
            "font.size": 11,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    fig, axes = plt.subplots(
        1,
        2,
        figsize=(11.6, 4.8),
        layout="constrained",
        gridspec_kw={"width_ratios": [1, 1.42]},
    )
    fig.set_facecolor("white")
    ax = axes[0]
    fig2a = read("bf2/results.json")["Figure 2a"]["conditions"]
    for i, q in enumerate((0, 1)):
        r = next(x["complete"] for x in fig2a if x["r"] == 2 and x["q"] == q)
        low, high = 100 * r["lower"], 100 * r["upper"]
        ax.barh(1 - i, low, color=("#36788a", "#75a8aa")[i], height=0.42)
        ax.plot([low, high], [1 - i] * 2, color="#202f38", linewidth=3)
        content = f"{low:.1f}–{high:.1f}%" if high - low > 0.09 else f"{low:.2f}%"
        ax.text(high + 0.3, 1 - i, content, va="center", fontsize=11)
    ax.set_yticks([1, 0], ["假设背景为零", "允许静态偏置"])
    ax.set(
        xlim=(0, 19.5),
        ylim=(-0.60, 1.55),
        xlabel="两个固定谱形所需的最小误差（各门峰值 %）",
    )
    ax.set_title("BF₂ 纯膜  ·  背景如何改变判断", loc="left", fontweight=600, pad=16)
    ax.xaxis.set_major_locator(MultipleLocator(5))
    ax.grid(axis="x", alpha=0.16)
    ax.set_axisbelow(True)

    ax = axes[1]
    evaluation = read("dorrit/evaluation.json")
    rows = [r for r in evaluation["rows"] if r["number"] >= 20]
    ids = np.arange(len(rows))
    for method, delta, marker, color, label in [
        ("full", -0.18, "o", "#253d54", "全部六带"),
        ("fixed", 0, "D", "#178380", "先导三带"),
        ("even", 0.18, "^", "#c36b3d", "等距三带"),
    ]:
        ax.scatter(
            ids + delta,
            [100 * r[method] for r in rows],
            marker=marker,
            color=color,
            s=34,
            label=label,
            zorder=3,
        )
    ax.axhline(
        100 * evaluation["scale"], ls="--", lw=1.1, color="#6b6e74", label="纯样品参照"
    )
    ax.set(
        xticks=ids,
        xticklabels=[r["number"] for r in rows],
        xlabel="留出样品（作者编号）",
        ylabel="两个固定谱形所需的最小误差（谱峰高 %）",
        ylim=(0, 2.75),
    )
    ax.set_title(
        "荧光混合物  ·  固定波段在新样品上还剩多少信息",
        loc="left",
        fontweight=600,
        pad=16,
    )
    ax.legend(loc="upper right", ncols=2, fontsize=9, frameon=False)
    ax.grid(axis="y", alpha=0.16)
    ax.set_axisbelow(True)
    fig.savefig(OUT / "transfer.png", dpi=175, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
