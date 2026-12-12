"""Reader-facing figure using archived computations and physical observations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import OUT


def load(name):
    return json.loads((OUT / name).read_text())


def main():
    fig, panels = plt.subplots(2, 2, figsize=(10.8, 7.8), layout="constrained")
    blue = "#235b84"
    orange = "#b74627"
    green = "#267165"
    ax = panels[0, 0]
    x = np.linspace(0.008, 1.8, 150)
    F = lambda g: (g / (2 - g)) ** 2
    for label, color, f in [
        ("Directed four-state ring", orange, lambda x: (1 + x / 4) ** -4),
        ("Reversible three-state path", blue, lambda x: (1 + x / 2 + x**2 / 32) ** -2),
        ("Uniform reversible diffusion", green, lambda x: np.cosh(np.sqrt(x)) ** -2),
    ]:
        # Three-state sharp path: T_2(1+x/8)=1+x/2+x^2/32.
        ax.plot(x, F(f(x)) - f(4 * x), label=label, color=color, lw=2)
    ax.axhline(0, c="black", lw=0.65)
    ax.set(
        xlabel="Laplace rate × mean round-trip time",
        ylabel="F(G(s)) − G(4s)",
        title="A   Timing can reject a reversible model",
    )
    ax.legend(frameon=False, fontsize=8)
    ax = panels[0, 1]
    colloid = load("archive-cycles.json")["colloid"]
    for j, (ids, color, mark, label) in enumerate(
        [
            (["462", "467", "472", "476"], blue, "o", "Passive"),
            (["464a", "468a", "473a", "478a"], orange, "s", "Drive a"),
            (["464b", "468b", "473b", "478b"], green, "^", "Drive b"),
        ]
    ):
        arr = np.array(
            [colloid[k]["cases"]["0.0/0.01"]["cluster_interval"] for k in ids]
        )
        pos = np.arange(4) + (j - 1) * 0.17
        ax.vlines(pos, arr[:, 0], arr[:, 1], colors=color, lw=2)
        ax.scatter(pos, arr.mean(axis=1), marker=mark, s=18, c=color, label=label)
    ax.axhline(0, c="black", lw=0.85)
    ax.set(
        xticks=np.arange(4),
        xticklabels=["28 Nov", "29 Nov", "30 Nov", "1 Dec"],
        ylabel="Censoring and cluster interval",
        title="B   Colloidal particles in a periodic field",
    )
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="lower center")
    ax = panels[1, 0]
    data = load("periodic-checks.json")
    for name, color, mark, label in [
        ("flat", orange, "s", "Flat drift model"),
        ("landscape", blue, "o", "Passive optical potential"),
    ]:
        miss = [r[name]["miss"]["0.0"][0] for r in data]
        ax.scatter(np.arange(len(data)), miss, marker=mark, c=color, s=25, label=label)
    ax.set(
        xticks=[1, 4, 7, 10],
        xticklabels=["28 Nov", "29 Nov", "30 Nov", "1 Dec"],
        ylabel="Distance from observed G(s) interval",
        title="C   Models matched to the same mean speed",
    )
    ax.legend(frameon=False, fontsize=8)
    ax = panels[1, 1]
    replay = load("photon-replay.json")
    count = [
        int(next(k.split("/")[1] for k in replay if k.startswith("endpoint/"))),
        max(int(k.split("/")[1]) for k in replay if k.startswith("seven/")),
    ]
    ypos = [1, 0]
    ax.barh(ypos, count, color=[blue, orange], height=0.45)
    ax.set_xscale("log")
    ax.set_xlim(1, 8e12)
    ax.set_yticks(ypos, ["Four local channels", "Seven loss settings"])
    for y, n in zip(ypos, count):
        ax.text(n * 1.2, y, f"{n:.2g}", va="center", size=9)
    ax.set(
        xlabel="Expected detected photons (log scale)",
        title="D   Detecting the same slab curvature",
    )
    for ax in panels.ravel():
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=9)
        ax.title.set_fontsize(11)
    fig.savefig(OUT / "transport-summary.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
