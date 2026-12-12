"""按仪器导出类型生成 OLED、寿命和 PLQY 图。"""
import argparse
import csv
from pathlib import Path
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperplot import save_figure, set_style

SOURCE = Path.home() / "实验数据"
OUTPUT = Path.home() / "process/fig"
J = "Current Density(mA/cm2)"
L = "Luminance(Cd/m2)"
V = "VOLT(V)"
EQE = "EQE(%)"
PL = ["编号", "日期时间", "样品名称", "内量子效率(%)", "外量子效率(%)", "吸收(%)",
      "La", "Pa", "Lb", "Pb", "Lc", "Pc", "峰值波长", "FWHM", "x", "y",
      "积分时间1", "平均次数1", "平滑度1", "积分时间2", "平均次数2", "平滑度2",
      "激发起始", "激发终止", "发射起始", "发射终止", "交接波长", "样品温度"]
KINDS = ("Data", "VASpectrum", "VASpectrumOrigin", "LifeVAData", "LifeAVData",
         "LifeVASpectrum", "LifeAVSpectrum")


def classify(f):
    if f.name.startswith(("~$", ".")):
        return None
    ext = f.suffix.lower()
    parts = f.stem.split(",")
    if len(parts) == 3 and parts[1] in KINDS:
        if ext == (".xlsx" if parts[1] == "Data" else ".csv"):
            return parts[1]
    match = re.search(r"-(PLQY (?:Data|Absolute Spectrum|Relative Spectrum))$", f.stem)
    if match and ext == ".csv":
        return match[1]
    if ext == ".xlsx" and PL[:6] == list(pd.read_excel(f, nrows=0).columns[:6]):
        return "PLQY Excel"


def read_csv(f, header):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return pd.read_csv(f, encoding=encoding, header=header, index_col=False,
                               na_values=["∞", "-∞"])
        except UnicodeDecodeError:
            if encoding == "gb18030":
                raise


def wavelength_axis(src):
    for f in sorted(src.rglob("*")):
        if classify_spectrum_name(f):
            with f.open(encoding="utf-8-sig", newline="") as stream:
                header = next(csv.reader(stream))
            if header[:2] == ["SiteNumber", "Voltage(V)"]:
                axis = np.array([float(value) for value in header[2:] if value.strip()])
                if axis.size and np.all(np.diff(axis) > 0):
                    return axis
    return None


def classify_spectrum_name(f):
    return f.suffix.lower() == ".csv" and ",vaspectrum," in f.name.lower()


def render(f, kind, dest, axis):
    excel = f.suffix.lower() == ".xlsx"
    headerless = kind.startswith("PLQY") and not excel
    df = pd.read_excel(f) if excel else read_csv(f, None if headerless else 0)
    if headerless and not df.empty and str(df.iloc[0, 0]) in {"Number", "编号"}:
        if "Spectrum" in kind:
            axis = pd.to_numeric(df.iloc[0, 3:], errors="raise").to_numpy(dtype=float)
        df = df.iloc[1:]
    if df.empty:
        return False
    fig = plt.figure(figsize=(7.09, 4.8), layout="constrained")
    try:
        if kind.startswith("PLQY"):
            ax = fig.subplots()
            if "Spectrum" in kind:
                for row in df.itertuples(index=False, name=None):
                    y = pd.to_numeric(pd.Series(row[3:]), errors="coerce")
                    if axis is None or len(axis) != len(y):
                        raise ValueError("PLQY 通道数与 OLED 标定表不匹配或标定表缺失")
                    ax.plot(axis, y, label=f"{row[2]} #{row[0]}")
                ax.set(xlabel="Wavelength (nm)", ylabel=kind.replace("PLQY ", ""))
            else:
                if not excel:
                    df.columns = PL
                x = np.arange(len(df))
                for offset, field, label in [(-0.25, PL[3], "Internal QY"), (0, PL[4], "External QY"),
                                              (0.25, PL[5], "Absorption")]:
                    ax.bar(x + offset, pd.to_numeric(df[field], errors="coerce"), .25, label=label)
                ax.set_xticks(x, df[PL[2]].astype(str) + " #" + df[PL[0]].astype(str), rotation=45)
                ax.set_ylabel("Percent (%)")
            ax.legend(fontsize=7)
        elif "Spectrum" in kind:
            cols = [(c, float(c)) for c in df if re.fullmatch(r"\d+(?:\.\d+)?", str(c))]
            cols = [(c,w) for c,w in cols if 350 <= w <= 850]
            if not cols:
                raise ValueError("缺少可见光波长列")
            groups = list(df.groupby("SiteNumber"))
            axes = fig.subplots(len(groups), 1, squeeze=False).ravel()
            coord = "Time(s)" if kind.startswith("Life") else "Voltage(V)"
            for ax,(site,group) in zip(axes,groups):
                group = group.sort_values(coord)
                # 选取最多五个实测条件，保留两端。
                for i in np.unique(np.linspace(0,len(group)-1,min(5,len(group)),dtype=int)):
                    row = group.iloc[i]
                    ax.plot([w for _,w in cols], row[[c for c,_ in cols]].astype(float),
                            label=f"{row[coord]:g} {'s' if coord == 'Time(s)' else 'V'}")
                ax.set(xlabel="Wavelength (nm)", ylabel="Intensity (a.u.)", title=str(site))
                ax.legend(fontsize=6,ncol=3)
        else:
            life = kind.startswith("Life")
            pairs = ([("Time(s)", y) for y in ("RateLife(%)", L, V, "CURR(mA)", EQE, "PeakWL(nm)")]
                     if life else [(V,J),(V,L),(L,EQE),(L,"CE(cd/A)"),(L,"Luminous efficiency(lm/W)"),(V,"PeakWL(nm)")])
            for ax,(x,y) in zip(fig.subplots(2,3).flat,pairs):
                for site,group in df.groupby("Site"):
                    ax.plot(pd.to_numeric(group[x],errors="coerce"),pd.to_numeric(group[y],errors="coerce"),
                            label=str(site))
                ax.set(xlabel=x,ylabel=y)
            fig.axes[0].legend(fontsize=6)
        save_figure(fig, dest, dpi=300, validate=False)
    finally:
        plt.close(fig)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    src, out = args.source.resolve(), args.output.resolve()
    if not src.is_dir() or src == out or src in out.parents:
        parser.error("输入目录必须存在，输出目录须位于输入目录之外")
    out.mkdir(parents=True, exist_ok=True)
    set_style(journal="science",column="double")
    plt.rcParams["font.family"] = ["Arial", "Heiti SC", "DejaVu Sans"]
    axis = wavelength_axis(src)
    failures = done = 0
    with (out/"分类回执.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        log = csv.writer(stream)
        log.writerow(["源文件","类别","状态","输出前缀或原因"])
        for f in sorted(src.rglob("*")):
            if not f.is_file() or any(p.startswith(".") for p in f.relative_to(src).parts):
                continue
            kind = None
            try:
                kind = classify(f)
                if not kind:
                    log.writerow([f.relative_to(src),"","跳过","非支持的仪器导出或临时文件"])
                    continue
                dest = out/f.relative_to(src).parent/kind/f.stem/"overview"
                if not render(f,kind,dest,axis):
                    log.writerow([f.relative_to(src),kind,"跳过","只有表头，无测量行"])
                    continue
                done += 1
                log.writerow([f.relative_to(src),kind,"完成",dest.relative_to(out)])
            except Exception as exc:
                failures += 1
                log.writerow([f.relative_to(src),kind,"失败",str(exc)])
            stream.flush()
    print(f"完成 {done}，失败 {failures}。回执目录 {out}")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
