"""Plot the entrance-event variance bound, exact obstruction and simulated power."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import matplotlib.pyplot as plt
import numpy as np

from . import OUT


def main():
    run = OUT / "entrance-cycles"
    rows = json.loads((run / "drive-power.json").read_text())["rows"]
    fig, axes = plt.subplots(1, 3, figsize=(12.3, 3.7), layout="constrained")
    blue, red = "#166781", "#ad4531"
    ax = axes[0]
    k = np.arange(0, 9)
    ax.plot(
        k,
        1 / 3 + 1 / (6 * (1 + k) ** 2),
        "o-",
        color=blue,
        label="Sharp stationary bound",
    )
    ax.axhline(1 / 3, ls=":", c="0.4", label="Many internal states")
    ax.scatter(
        [0], [49041 / 177241], marker="x", s=68, color=red, label="Prepared microstate"
    )
    ax.set(
        xlabel="States outside A and B",
        ylabel="Variance / mean squared",
        title="Complete-cycle variance",
        xticks=[0, 2, 4, 6, 8],
    )
    ax.legend(fontsize=8, frameon=False)
    ax = axes[1]

    def law(s, k):
        base = 1 + 2 * k
        return ((1 + 3 * s) * (base + s) + (1 + s) * (base + 2 * s)) / (
            2 * (1 + s) * (1 + 3 * s) * (base + 3 * (1 + k) * s + 2 * s * s)
        )

    s = np.geomspace(2, 120, 250)
    for coupling, color in [(1, blue), (3, red)]:
        x, y = law(s, coupling), law(4 * s, coupling)
        floor = (1 + 4 * (x**-0.5 - 1)) ** -2
        ax.semilogx(
            s,
            100 * (y / floor - 1),
            color=color,
            label=f"Internal conductance {coupling}",
        )
    ax.axhline(0, c="0.45", ls=":")
    ax.set(
        xlabel="First Laplace weight (rate units)",
        ylabel="Excess over n = 1 bound (%)",
        title="Four-state reversible path",
    )
    ax.legend(fontsize=8, frameon=False)
    ax = axes[2]
    for cap, style, color in [(2, "o--", red), (4, "o-", blue)]:
        part = [r for r in rows if r["cap"] == cap]
        ax.plot(
            [r["bias"] for r in part],
            [r["timing_reject"] / 5 for r in part],
            style,
            color=color,
            label=f"Cycle, follow-up {cap} means",
        )
    part = [r for r in rows if r["cap"] == 2]
    ax.plot(
        [r["bias"] for r in part],
        [r["direction_reject"] / 5 for r in part],
        "s:",
        ms=4,
        color="0.3",
        label="First jump, follow-up 2 means",
    )
    ax.set(
        xlabel="Directional bias",
        ylabel="Rejection (%)",
        title="1,000 launches per replicate",
        ylim=(-5, 106),
    )
    ax.legend(loc="center left", bbox_to_anchor=(0.24, 0.60), fontsize=8, frameon=False)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(run / "entrance-summary.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()
