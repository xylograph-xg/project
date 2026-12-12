"""Show the steady effective profile and a calibrated two-angle counterexample."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from . import RUN

OUT=RUN.parent/"quench-lateral"


def main():
    source=json.loads((OUT/"sheet-64-49-24-20261201-D0_20_100-s0_1_5.json").read_bytes())
    row=next(r for r in source["rows"] if r["D_parallel"]==20 and r["s"]==0.)
    case=json.loads((OUT/"diffusion-checks.json").read_bytes())
    witness=next(r for r in case["models"] if r["diffusion"]==10)
    z=(np.arange(24)+.5)*10/24
    with plt.rc_context({"font.size":10,"axes.spines.top":False,"axes.spines.right":False}):
        fig,(left,right)=plt.subplots(1,2,figsize=(10,3.8),layout="constrained",
                                     gridspec_kw={"width_ratios":[1.25,1]})
        left.plot(z,row["mean_rate"],"--",color="#748494",label="Plane-averaged microscopic rate")
        left.plot(z,row["qeff"],color="#187a75",linewidth=2.2,label="Steady effective rate, D = 20 nm²/µs")
        left.stairs(witness["rates"],case["group_edges_nm"],baseline=None,color="#ab4b28",
                    linewidth=2,label="1D alternative, D = 10 nm²/µs")
        left.set(xlabel="Depth into the emitting layer (nm)",ylabel="Additional loss rate (µs⁻¹)",
                 title="a   Depth profiles in the simulation",xlim=(0,10))
        left.legend(frameon=False,fontsize=8.5)
        residual=(np.array(witness["ratios"])-case["target"])*1e4
        y=np.arange(4)
        right.axvspan(-2,2,color="#e2edeb",label="Illustrative reading tolerance")
        right.axvline(0,linewidth=1,color="#465357")
        right.scatter(residual,y,s=50,color="#ab4b28")
        right.set(yticks=y,yticklabels=["Yield, 45°","Yield, 0°","Time moment, 45°","Time moment, 0°"],
                  xlim=(-2.4,2.4),ylim=(3.65,-.6),xlabel="1D minus 3D ratio (×10⁻⁴)",
                  title="b   Same four optical readouts")
        right.legend(frameon=False,loc="lower center",fontsize=8.5)
        fig.savefig(OUT/"depth-counterexample.png",dpi=200)
        plt.close(fig)

if __name__=="__main__":
    main()
