"""本机实验数据浏览及 Group–Site 比较界面。"""
import csv
from io import BytesIO
from matplotlib.figure import Figure
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import pandas as pd
import streamlit as st

from devices import draw_choose_comparison, group_number, normalize_site
from batch import OUTPUT, SOURCE, read_csv

st.set_page_config(page_title="实验作图", layout="wide")
TITLES = {"Data":"器件六联图", "VASpectrum":"电压光谱", "VASpectrumOrigin":"原始电压光谱",
          "LifeVAData":"VA 寿命曲线", "LifeVASpectrum":"VA 寿命光谱",
          "LifeAVData":"AV 寿命曲线", "LifeAVSpectrum":"AV 寿命光谱",
          "PLQY Data":"量子产率", "PLQY Excel":"量子产率汇总",
          "PLQY Absolute Spectrum":"绝对光谱", "PLQY Relative Spectrum":"相对光谱"}
PLOTS = ["归一化 EL 光谱","电流密度与亮度–电压","功率效率与电流效率–电流密度","EQE–亮度","对数电流–电压（漏电流）"]


@st.cache_data
def sites(path, version):
    if path.suffix.lower() == ".xlsx":
        values = pd.read_excel(path, usecols=["Site"]).iloc[:,0]
    else:
        values = pd.read_csv(path, usecols=["SiteNumber"]).iloc[:,0]
    return [normalize_site(v) for v in values.dropna().unique()]


@st.cache_resource
def plot_lock():
    return Lock()


@st.cache_data(max_entries=12, show_spinner="正在绘制选中测点…")
def comparison(inputs):
    maps = {"Data":{}, "VASpectrum":{}}
    for key, kind, path, version in inputs:
        df = pd.read_excel(path) if kind == "Data" else read_csv(path,0)
        site_col = "Site" if kind == "Data" else "SiteNumber"
        maps[kind][key] = {"df":df[df[site_col].map(normalize_site) == key[1]]}
    with TemporaryDirectory(dir=OUTPUT) as temp, plot_lock():
        folder = Path(temp)
        draw_choose_comparison(maps["Data"], maps["VASpectrum"],
                               list(dict.fromkeys(row[0] for row in inputs)), folder)
        return {int(f.name[:2])-1:(f.read_bytes(),f.with_suffix(".pdf").read_bytes())
                for f in folder.glob("*.png")}


@st.cache_data(max_entries=20)
def eqe_overview(inputs):
    groups = sorted({key[0] for key, _, _ in inputs})
    site_ids = sorted({key[1] for key, _, _ in inputs})
    figure = Figure(figsize=(max(4, 2.3 * len(site_ids)), max(2, 1.7 * len(groups))),
                    layout="constrained")
    axes = figure.subplots(len(groups), len(site_ids), squeeze=False, sharex=True, sharey=True)
    tables = {}
    for key, path, version in inputs:
        if path not in tables:
            tables[path] = pd.read_excel(path, usecols=["Site", "VOLT(V)", "EQE(%)"])
        table = tables[path]
        points = table[table["Site"].map(normalize_site) == key[1]].sort_values("VOLT(V)")
        ax = axes[groups.index(key[0]), site_ids.index(key[1])]
        ax.plot(points["VOLT(V)"], points["EQE(%)"])
    for i, group in enumerate(groups):
        for j, site in enumerate(site_ids):
            axes[i,j].set_title(f"{group}-{site}", fontsize=9)
    figure.supxlabel("Voltage (V)")
    figure.supylabel("EQE (%)")
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=120)
    return buffer.getvalue()


def choose_points(rows):
    available = {}
    for rel,kind,*_ in sorted(rows,key=lambda row:Path(row[0]).name):
        if kind not in ("Data","VASpectrum"):
            continue
        path = SOURCE/rel
        if not path.is_file():
            continue
        try:
            group = str(group_number(path))
        except ValueError:
            group = path.stem.split(",")[-1]
        version = path.stat().st_mtime_ns
        for site in sites(path,version):
            available.setdefault((group,site),{})[kind] = (path,version)
    if not available:
        st.info("本批次没有可比较的 OLED 扫描测点。")
        return
    original_batch = "2026-09-14-CBP-Ir(MDQ)₂(acac)"
    original = OUTPUT / "历史项目包" / "实验" / original_batch / "EQE_4x4.png"
    eqe_inputs = tuple((key, *files["Data"]) for key, files in available.items() if "Data" in files)
    with st.expander("EQE 总览", expanded=True):
        if batch == original_batch + "/20260914" and original.is_file():
            st.image(str(original), caption="本批次原始 EQE 总览", width=900)
        elif eqe_inputs:
            st.image(eqe_overview(eqe_inputs), caption="本批次各测点 EQE–电压总览", width=900)
        else:
            st.info("本批次只有光谱数据，缺少 EQE 测量曲线。")
    idx = st.pills("比较图", list(range(len(PLOTS))), format_func=PLOTS.__getitem__,
                   default=0, required=True)
    labels = {f"{g}-{s}":(g,s) for g,s in sorted(available)}
    presets = [k for k in ("1-1","3-2","3-4") if k in labels]
    choices = st.pills("组号–测点（可多选）",list(labels),selection_mode="multi",
                       default=presets or list(labels)[:1],key="points_"+batch)
    if not choices:
        st.info("请选择至少一个测点。")
        return
    inputs = tuple((labels[label],kind,*value) for label in choices
                   for kind,value in available[labels[label]].items())
    images = comparison(inputs)
    if not images:
        st.info("所选测点没有可绘制的有效数据。")
        return
    if idx not in images:
        st.info("所选测点缺少此图所需的有效数据。")
        return
    if idx == 4:
        st.caption("纵轴为实测电流绝对值 |I|（mA，对数刻度）；零值和缺测处断开。")
    png,pdf = images[idx]
    st.image(png,width=640)
    st.download_button("下载比较图 PDF",pdf,f"{batch}_{'_'.join(choices)}_{PLOTS[idx]}.pdf")


st.title("实验作图")
receipt = OUTPUT/"分类回执.csv"
if not receipt.is_file():
    st.info("请先运行 OLED 批量作图，生成分类回执。")
    st.stop()
with receipt.open(encoding="utf-8-sig",newline="") as stream:
    rows = [row for row in list(csv.reader(stream))[1:] if len(row)==4 and row[2]=="完成"]
if not rows:
    st.info("尚无已完成的作图结果。")
    st.stop()
mode = st.segmented_control("工作区", ["选点比较", "分类看图"], default="选点比较", required=True)
if mode == "分类看图":
    family = st.sidebar.radio("实验类别",["OLED 扫描","器件寿命","PLQY"])
    rows = [row for row in rows if family == ("PLQY" if row[1].startswith("PLQY")
            else "器件寿命" if row[1].startswith("Life") else "OLED 扫描")]
else:
    rows = [row for row in rows if row[1] in ("Data","VASpectrum")]
batches = sorted({str(Path(row[0]).parent) for row in rows})
if not batches:
    st.info("当前类别暂无结果。")
    st.stop()
batch = st.sidebar.selectbox("实验批次",batches)
rows = [row for row in rows if str(Path(row[0]).parent)==batch]
st.subheader(mode)
if mode == "选点比较":
    choose_points(rows)
else:
    kinds = [k for k in TITLES if any(row[1]==k for row in rows)]
    kind = st.pills("图型",kinds,format_func=TITLES.get,default=kinds[0],required=True)
    records = {Path(row[0]).name:row for row in rows if row[1]==kind}
    name = st.selectbox("测量文件",list(records))
    stem = OUTPUT/records[name][3]
    if stem.with_suffix(".png").is_file():
        st.image(str(stem.with_suffix(".png")),width=900)
    else:
        st.warning("回执中的 PNG 缺失，请重新运行批量作图。")
    if stem.with_suffix(".pdf").is_file():
        st.download_button("下载 PDF",stem.with_suffix(".pdf").read_bytes(),name+".pdf")
