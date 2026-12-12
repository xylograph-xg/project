"""Build comparison figures from completed numerical and experimental receipts."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


from theory_lab.cross_material_kinetics.paths import RUN
import json
import matplotlib


def main():
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    here = RUN


    def load(name):
        return json.loads((here / name).read_text())


    ptz = load("ptz.json")
    kin = load("kinluv.json")
    oq = load("oqao.json")


    def error(a, b):
        return 100 * (a / b - 1)


    rows = []
    for v in ptz["thresholds"][::-1]:
        rows.append(
            (
                f"PTZ  {v['threshold_cm']} cm⁻¹",
                v["hidden_mass"],
                [
                    error(v["static"][k], ptz["full"][k])
                    for k in ["mean_ns", "pole_s", "fit_ns"]
                ],
            )
        )
    for v in kin[::-1]:
        rows.append(
            (
                v["sample"],
                v["internal_mass"],
                [
                    error(v["static"][k], v["full"][k])
                    for k in ["conditional_us", "pole_per_us"]
                ]
                + [error(v["optics"]["static"]["fit_us"], v["optics"]["full"]["fit_us"])],
            )
        )
    for v in oq:
        a = v["optical"]
        rows.append(
            (
                "OQAO  " + v["sample"],
                v["exchange_mass_E"],
                [
                    error(v["first_schur"][k], v["first_full"][k])
                    for k in ["conditional_us", "pole_per_us"]
                ]
                + [error(a["core_schur"]["fit_us"], a["core_full"]["fit_us"])],
            )
        )
    fig, axs = plt.subplots(1, 3, figsize=(13.5, 5.4), sharey=True, layout="constrained")
    for j, (ax, title, col) in enumerate(
        zip(
            axs,
            ["Mean first RISC time", "Slow first-passage rate", "Window-fitted lifetime"],
            ["#1b6a82", "#a55320", "#655499"],
        )
    ):
        for i, (label, mass, e) in enumerate(rows):
            ax.plot([0, e[j]], [i, i], color=col, lw=1.4, alpha=0.65)
            ax.scatter(e[j], i, s=34, color=col, zorder=3)
        ax.axvline(0, color="0.65", lw=0.8)
        ax.set_xscale("symlog", linthresh=0.01)
        ax.set_xlim(-110, 600)
        ax.set_xticks(
            [-100, -1, -0.01, 0, 0.01, 1, 100],
            ["−100", "−1", "−.01", "0", ".01", "1", "100"],
        )
        ax.set_title(title, fontsize=12)
        ax.set_xlabel("Signed error (%)")
        ax.grid(axis="y", alpha=0.12)
    axs[0].set_yticks(np.arange(len(rows)), [f"{n}   ({100 * x:.3g}%)" for n, x, _ in rows])
    axs[0].invert_yaxis()
    fig.suptitle("Removing excited triplet states by static elimination", fontsize=16)
    fig.savefig(here / "cross-material.png", dpi=170)
    plt.close(fig)
    fig, axes = plt.subplots(2, 2, figsize=(9, 6.5), sharex=True, layout="constrained")
    t = np.arange(12.5, 100, 5)
    for ax, rec in zip(axes.ravel(), oq):
        for k, label, c, marker in [
            ("measured", "MCS Fig. S2(a)", "#333333", "o"),
            ("core_full", "Full model", "#18728a", None),
            ("core_schur", "Eliminate early triplet", "#a55320", None),
        ]:
            y = np.array(
                rec["measured_bins"]
                if k == "measured"
                else rec["optical"][k]["bin_flux_per_us"]
            )
            ax.semilogy(t, y / y[0], marker=marker, ms=3, lw=1.3, label=label, color=c)
        ax.set_title(rec["sample"])
        ax.grid(alpha=0.2)
    for ax in axes[-1]:
        ax.set_xlabel("Time after pulse (µs)")
    for ax in axes[:, 0]:
        ax.set_ylabel("Flux / first window bin")
    axes[0, 0].legend(fontsize=8)
    fig.suptitle("OQAO(mes)₂ delayed emission, 298 K under nitrogen")
    fig.savefig(here / "oqao-window.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
