from __future__ import annotations

from pathlib import Path
import argparse
import re
import sys
import traceback
import warnings

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


# ============================================================
# 0. 固定目录
# ============================================================

SOURCE_ROOT = Path.home() / "实验数据"
PLOT_ROOT = Path.home() / "process/fig/原版详图"
PAPERPLOT_ROOT = Path(__file__).resolve().parents[1]


if str(PAPERPLOT_ROOT) not in sys.path:
    sys.path.insert(0, str(PAPERPLOT_ROOT))

from paperplot import set_style, save_figure  # noqa: E402


# ============================================================
# 1. 作图参数
# ============================================================

JOURNAL = "science"
FORMATS = ("pdf", "png")
DPI = 600

WL_MIN = 350.0
WL_MAX = 850.0

TURN_ON_LUMINANCE = 1.0
STABLE_INTENSITY_FRACTION = 0.20

# Data I-V 拟合规则
PRE_FIT_MAX_MULTIPLE = 0.50
PRE_FIT_EXTENSION_MULTIPLE = 0.75
POST_FIT_MIN_MULTIPLE = 1.50
POST_FIT_EXTENSION_MULTIPLE = 1.00

# 4×4 EQE 总览：
# 行 = Group 1–4
# 列 = Site 1–4
EQE_GRID_GROUPS = (1, 2, 3, 4)
EQE_GRID_SITES = ("1", "2", "3", "4")

# 论文式器件比较：Group-Site
# 固定比较 1-1、3-2、3-4
CHOOSE_SELECTIONS = (
    (1, "1"),
    (3, "2"),
    (3, "4"),
)


# ============================================================
# 2. 文件分类 / 实验项目 / SN 组号
# ============================================================

def classify_file(path: Path) -> str | None:
    """
    只处理两类：
      1) *,Data,*.xlsx / *.xls
      2) *,VASpectrum,*.CSV

    VASpectrumOrigin 自动排除。
    """
    if path.name.startswith("~$"):
        return None
    name = path.name.lower()

    if (
        path.suffix.lower() in {".xlsx", ".xls"}
        and ",data," in name
    ):
        return "data"

    if (
        path.suffix.lower() == ".csv"
        and ",vaspectrum," in name
        and "vaspectrumorigin" not in name
    ):
        return "spectrum"

    return None


def experiment_root_for(path: Path) -> Path:
    """
    原始路径例如：
      /Desktop/实验/2026-09-14-XXX/20260914/file.xlsx

    输出实验目录只取 SOURCE_ROOT 下第一层：
      /Desktop/作图/实验/2026-09-14-XXX/

    即不再保留 20260914 这一层。
    """
    rel = path.relative_to(SOURCE_ROOT)

    if len(rel.parts) < 2:
        raise ValueError(
            f"文件没有位于实验项目子目录内：{path}"
        )

    experiment_name = rel.parts[0]

    return PLOT_ROOT / experiment_name


def sn_digits(path: Path) -> str:
    """
    从文件名中提取 SN 后面的连续数字。

    例如：
      SN1   -> "1"
      SN21  -> "21"
      SN211 -> "211"
    """
    m = re.search(
        r"SN(\d+)",
        path.stem,
        flags=re.IGNORECASE,
    )

    if not m:
        raise ValueError(
            f"文件名中没有找到 SN+数字：{path.name}"
        )

    return m.group(1)


def group_number(path: Path) -> int:
    """
    用户定义的组号 = SN 后每一位数字相加。

      SN1   -> 1
      SN2   -> 2
      SN21  -> 2+1 = 3
      SN211 -> 2+1+1 = 4
    """
    digits = sn_digits(path)
    return sum(int(ch) for ch in digits)


def output_all_dir(path: Path, kind: str) -> Path:
    """
    输出目录：
      <experiment>/Data/
      <experiment>/VASpectrum/

    不再创建 all/ 层。
    """
    experiment_root = experiment_root_for(path)

    if kind == "data":
        out = experiment_root / "Data"
    elif kind == "spectrum":
        out = experiment_root / "VASpectrum"
    else:
        raise ValueError(f"未知 kind: {kind}")

    out.mkdir(
        parents=True,
        exist_ok=True,
    )

    return out

def discover_files() -> list[tuple[Path, str]]:
    """
    每次运行都重新扫描 SOURCE_ROOT。
    不读取 JSON，不比较 mtime，不比较文件大小。
    """
    found: list[tuple[Path, str]] = []

    if not SOURCE_ROOT.exists():
        raise FileNotFoundError(
            f"实验目录不存在：{SOURCE_ROOT}"
        )

    for path in SOURCE_ROOT.rglob("*"):
        if not path.is_file():
            continue

        kind = classify_file(path)

        if kind is not None:
            found.append((path, kind))

    found.sort(key=lambda x: str(x[0]))
    return found


def data_site_expected_outputs(
    path: Path,
    site: str,
) -> list[Path]:
    """
    用 Group + Site 推导 Data 应至少存在的核心输出。
    不使用源文件时间戳。
    """
    group = group_number(path)
    out = output_all_dir(path, "data")

    return [
        out / f"01_current_voltage_{group}_{site}.png",
        out / f"04_EQE_voltage_{group}_{site}.png",
    ]


def spectrum_site_expected_outputs(
    path: Path,
    site: str,
) -> list[Path]:
    """
    用 Group + Site 推导 VASpectrum 应至少存在的核心输出。
    """
    group = group_number(path)
    out = output_all_dir(path, "spectrum")

    return [
        out / f"01_EL_heatmap_{group}_{site}.png",
    ]


def source_needs_processing(
    path: Path,
    kind: str,
) -> bool:
    """
    纯文件系统判断：
      - 不看 JSON
      - 不看修改时间
      - 不看文件大小
      - 只检查该源文件所对应的 Group/Site 核心输出是否存在

    任何一个预期输出缺失 -> 重新处理该源文件。
    """
    try:
        if kind == "data":
            df = pd.read_excel(path)
            site_groups = split_by_site(
                df,
                spectrum_fallback_first_col=False,
            )

            if not site_groups:
                return True

            for site, _ in site_groups:
                expected = data_site_expected_outputs(
                    path,
                    str(site),
                )

                if not all(p.exists() for p in expected):
                    return True

            return False

        if kind == "spectrum":
            df = pd.read_csv(path)
            site_groups = split_by_site(
                df,
                spectrum_fallback_first_col=True,
            )

            if not site_groups:
                return True

            for site, _ in site_groups:
                expected = spectrum_site_expected_outputs(
                    path,
                    str(site),
                )

                if not all(p.exists() for p in expected):
                    return True

            return False

        return False

    except Exception:
        # 如果检查阶段读取失败，让正式处理阶段再次处理并输出明确报错。
        return True


def files_needing_processing(
    discovered: list[tuple[Path, str]],
) -> list[tuple[Path, str]]:
    return [
        (path, kind)
        for path, kind in discovered
        if source_needs_processing(path, kind)
    ]


# ============================================================
# 4. Site 识别
# ============================================================

def find_site_column(df: pd.DataFrame) -> str | None:
    """
    优先匹配正式 Site 列。
    """
    candidates = [
        "Site",
        "SITE",
        "site",
        "SiteNumber",
        "Site Number",
    ]

    columns = [str(c).strip() for c in df.columns]

    for candidate in candidates:
        if candidate in columns:
            return candidate

    lower_map = {
        str(c).strip().lower(): str(c).strip()
        for c in df.columns
    }

    for candidate in candidates:
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]

    return None


def normalize_site(value) -> str:
    """
    Site 值用于文件名。

    例如：
      2       -> "2"
      2.0     -> "2"
      "Site2" -> "2"（若能提取数字）
    """
    if pd.isna(value):
        return "unknown"

    # 数字
    try:
        f = float(value)

        if np.isfinite(f):
            if f.is_integer():
                return str(int(f))

            return str(f).replace(".", "p")
    except Exception:
        pass

    text = str(value).strip()

    m = re.search(r"(\d+)", text)

    if m:
        return m.group(1)

    text = re.sub(
        r"[^0-9A-Za-z_-]+",
        "_",
        text,
    )

    return text or "unknown"


def split_by_site(
    df: pd.DataFrame,
    *,
    spectrum_fallback_first_col: bool = False,
) -> list[tuple[str, pd.DataFrame]]:
    """
    按 Site 分组。

    Data:
      优先显式 Site 列。

    VASpectrum:
      若没有名为 Site 的列，允许把第一列当作 Site，
      因为该类文件原结构中第二列是 Voltage，第三列起是波长。
    """
    df = df.copy()
    df.columns = [
        str(c).strip()
        for c in df.columns
    ]

    site_col = find_site_column(df)

    if (
        site_col is None
        and spectrum_fallback_first_col
        and df.shape[1] >= 3
    ):
        site_col = df.columns[0]

    # 如果完全没有 Site 信息，则作为 Site 1 处理，
    # 同时终端会给出警告。
    if site_col is None:
        warnings.warn(
            "没有找到 Site 列，将整个文件作为 Site 1 处理。"
        )
        return [("1", df)]

    site_values = df[site_col]

    # 尽量保持原始出现顺序
    unique_values = pd.unique(site_values)

    result = []

    for raw_site in unique_values:
        if pd.isna(raw_site):
            continue

        if isinstance(raw_site, str):
            mask = (
                site_values.astype(str)
                == str(raw_site)
            )
        else:
            numeric_site = pd.to_numeric(
                site_values,
                errors="coerce",
            )

            try:
                raw_num = float(raw_site)
                mask = np.isclose(
                    numeric_site.to_numpy(float),
                    raw_num,
                    equal_nan=False,
                )
            except Exception:
                mask = (
                    site_values.astype(str)
                    == str(raw_site)
                )

        sub = df.loc[mask].copy()

        if len(sub):
            result.append(
                (
                    normalize_site(raw_site),
                    sub,
                )
            )

    if not result:
        warnings.warn(
            "Site 列存在，但没有得到有效 Site；"
            "将整个文件作为 Site 1 处理。"
        )
        return [("1", df)]

    return result


# ============================================================
# 5. 文件名
# ============================================================

def plot_stem(
    prefix: str,
    group: int,
    site: str,
) -> str:
    """
    例如：
      01_EL_heatmap_1_2
      03_EQE_voltage_3_1
    """
    return f"{prefix}_{group}_{site}"


# ============================================================
# 6. 统一论文风格
# ============================================================

def new_fig(
    *,
    column: str = "single",
    aspect: float = 0.72,
):
    set_style(
        journal=JOURNAL,
        venue=None,
        column=column,
        use_tex=False,
    )

    width = (
        3.35
        if column == "single"
        else 7.09
    )

    fig, ax = plt.subplots(
        figsize=(width, width * aspect)
    )

    ax.tick_params(
        which="both",
        direction="in",
        top=True,
        right=True,
    )

    return fig, ax


def finish(
    fig,
    path_stem: Path,
):
    fig.tight_layout()

    save_figure(
        fig,
        path_stem,
        formats=FORMATS,
        dpi=DPI,
    )

    plt.close(fig)


# ============================================================
# 7. Data.xlsx 工具
# ============================================================

def find_col(
    df: pd.DataFrame,
    candidates: list[str],
):
    columns = [str(c).strip() for c in df.columns]

    for name in candidates:
        if name in columns:
            return name

    lower = {
        c.lower(): c
        for c in columns
    }

    for name in candidates:
        if name.lower() in lower:
            return lower[name.lower()]

    return None


def fit_log_current(x, y):
    mask = (
        np.isfinite(x)
        & np.isfinite(y)
        & (y > 0)
    )

    x = np.asarray(x, float)[mask]
    y = np.asarray(y, float)[mask]

    if len(x) < 3:
        return None

    ly = np.log10(y)

    slope, intercept = np.polyfit(
        x,
        ly,
        1,
    )

    pred = slope * x + intercept

    ss_res = np.sum(
        (ly - pred) ** 2
    )

    ss_tot = np.sum(
        (ly - np.mean(ly)) ** 2
    )

    r2 = (
        np.nan
        if ss_tot <= 0
        else 1 - ss_res / ss_tot
    )

    return (
        float(slope),
        float(intercept),
        float(r2),
    )


def process_one_data_site(
    source_path: Path,
    site_df: pd.DataFrame,
    site: str,
    group: int,
    out: Path,
):
    """
    对一个 Data 文件中的一个 Site 单独作图。
    """
    df = site_df.copy()

    COL = {
        "v": find_col(
            df,
            ["VOLT(V)", "Voltage(V)", "Voltage"],
        ),
        "current": find_col(
            df,
            ["CURR(mA)", "Current(mA)"],
        ),
        "pd": find_col(
            df,
            ["PDCURR(A)", "PD Current(A)"],
        ),
        "luminance": find_col(
            df,
            [
                "Luminance(Cd/m2)",
                "Luminance(cd/m2)",
                "Luminance(cd/m²)",
            ],
        ),
        "eqe": find_col(
            df,
            ["EQE(%)"],
        ),
        "purity": find_col(
            df,
            ["Purity"],
        ),
        "cie_x": find_col(
            df,
            ["x", "CIE x"],
        ),
        "cie_y": find_col(
            df,
            ["y", "CIE y"],
        ),
    }

    if COL["v"] is None:
        raise KeyError(
            f"{source_path.name} / Site {site}: "
            "没有找到电压列。"
        )

    # 转数值
    for col in COL.values():
        if col is not None:
            df[col] = pd.to_numeric(
                df[col],
                errors="coerce",
            )

    df = df.sort_values(
        COL["v"]
    ).reset_index(drop=True)

    V = df[COL["v"]].to_numpy(float)

    # --------------------------------------------------------
    # Von
    # --------------------------------------------------------

    turn_on = np.nan
    turn_on_source = "unknown"

    if COL["luminance"] is not None:
        lum = df[
            COL["luminance"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(lum)
            & (lum >= TURN_ON_LUMINANCE)
        )

        if np.any(m):
            turn_on = float(
                V[np.where(m)[0][0]]
            )

            turn_on_source = (
                f"L >= {TURN_ON_LUMINANCE:g} cd/m²"
            )

    if (
        not np.isfinite(turn_on)
        and COL["pd"] is not None
    ):
        pdv = df[
            COL["pd"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(pdv)
        )

        vv = V[m]
        pp = pdv[m]

        if len(pp) >= 5:
            order = np.argsort(vv)
            vv = vv[order]
            pp = pp[order]

            n_bg = min(
                len(pp),
                max(
                    5,
                    int(
                        np.ceil(
                            len(pp) * 0.2
                        )
                    ),
                ),
            )

            bg = pp[:n_bg]

            med = np.nanmedian(bg)
            mad = np.nanmedian(
                np.abs(bg - med)
            )

            sigma = 1.4826 * mad

            if (
                not np.isfinite(sigma)
                or sigma <= 0
            ):
                sigma = np.nanstd(bg)

            ids = np.where(
                pp > med + 5 * sigma
            )[0]

            if len(ids):
                turn_on = float(
                    vv[ids[0]]
                )
                turn_on_source = (
                    "PD threshold"
                )

    # --------------------------------------------------------
    # 01 原始 Current-V + leakage proxy
    # --------------------------------------------------------

    leak_v = np.nan
    leak_i = np.nan

    if COL["current"] is not None:
        current = df[
            COL["current"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(current)
            & (current > 0)
        )

        x = V[m]
        y = current[m]

        if len(x):
            fig, ax = new_fig(
                column="single",
                aspect=0.78,
            )

            ax.semilogy(
                x,
                y,
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.75,
            )

            if np.isfinite(turn_on):
                ax.axvline(
                    turn_on,
                    linestyle="--",
                    linewidth=0.9,
                    label=(
                        f"$V_{{on}}$ = "
                        f"{turn_on:.2f} V"
                    ),
                )

                pre = np.where(
                    x < turn_on
                )[0]

                if len(pre):
                    i = pre[-1]

                    leak_v = float(x[i])
                    leak_i = float(y[i])

                    ax.scatter(
                        [leak_v],
                        [leak_i],
                        s=22,
                        zorder=5,
                    )

                    ax.annotate(
                        "Leakage proxy\n"
                        f"{leak_i:.3e} mA "
                        f"@ {leak_v:.2f} V",
                        xy=(
                            leak_v,
                            leak_i,
                        ),
                        xytext=(8, 16),
                        textcoords=(
                            "offset points"
                        ),
                        fontsize=7,
                        arrowprops={
                            "arrowstyle": "->",
                            "linewidth": 0.7,
                        },
                    )

                ax.legend(
                    frameon=False
                )

            ax.set_xlabel(
                "Voltage (V)"
            )
            ax.set_ylabel(
                "Current (mA)"
            )

            finish(
                fig,
                out
                / plot_stem(
                    "01_current_voltage",
                    group,
                    site,
                ),
            )

    # --------------------------------------------------------
    # 02 Current-V 两段拟合
    # --------------------------------------------------------

    if (
        COL["current"] is not None
        and np.isfinite(turn_on)
    ):
        current = df[
            COL["current"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(current)
            & (current > 0)
        )

        x = V[m]
        y = current[m]

        pre_mask = (
            (x > 0)
            & (
                x
                <= PRE_FIT_MAX_MULTIPLE
                * turn_on
            )
        )

        post_mask = (
            x
            >= POST_FIT_MIN_MULTIPLE
            * turn_on
        )

        pre_fit = fit_log_current(
            x[pre_mask],
            y[pre_mask],
        )

        post_fit = fit_log_current(
            x[post_mask],
            y[post_mask],
        )

        if (
            len(x)
            and (
                pre_fit is not None
                or post_fit is not None
            )
        ):
            fig, ax = new_fig(
                column="double",
                aspect=0.55,
            )

            ax.semilogy(
                x,
                y,
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.75,
                linewidth=1.0,
                label="Experimental",
            )

            ax.axvline(
                turn_on,
                linestyle="--",
                linewidth=0.9,
                label=(
                    f"$V_{{on}}$ = "
                    f"{turn_on:.2f} V"
                ),
            )

            if pre_fit is not None:
                slope, intercept, r2 = (
                    pre_fit
                )

                xp = x[pre_mask]

                xline = np.linspace(
                    np.nanmin(xp),
                    min(
                        np.nanmax(x),
                        PRE_FIT_EXTENSION_MULTIPLE
                        * turn_on,
                    ),
                    300,
                )

                yline = 10 ** (
                    slope * xline
                    + intercept
                )

                ax.semilogy(
                    xline,
                    yline,
                    linewidth=1.5,
                    label=(
                        r"Front fit: "
                        r"$0<V\leq0.5V_{on}$ "
                        f"($R^2$={r2:.4f})"
                    ),
                )

            if post_fit is not None:
                slope, intercept, r2 = (
                    post_fit
                )

                xp = x[post_mask]

                xline = np.linspace(
                    POST_FIT_EXTENSION_MULTIPLE
                    * turn_on,
                    np.nanmax(xp),
                    300,
                )

                yline = 10 ** (
                    slope * xline
                    + intercept
                )

                ax.semilogy(
                    xline,
                    yline,
                    linewidth=1.5,
                    label=(
                        r"High-V fit: "
                        r"$V\geq1.5V_{on}$ "
                        f"($R^2$={r2:.4f})"
                    ),
                )

            ax.set_xlabel(
                "Voltage (V)"
            )
            ax.set_ylabel(
                "Current (mA)"
            )

            ax.legend(
                frameon=False
            )

            finish(
                fig,
                out
                / plot_stem(
                    "02_current_fit",
                    group,
                    site,
                ),
            )

    # --------------------------------------------------------
    # 03 PD current
    # --------------------------------------------------------

    if COL["pd"] is not None:
        y = df[
            COL["pd"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(y)
            & (y > 0)
        )

        if np.any(m):
            fig, ax = new_fig()

            ax.semilogy(
                V[m],
                y[m],
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.75,
            )

            ax.set_xlabel(
                "Voltage (V)"
            )
            ax.set_ylabel(
                "PD current (A)"
            )

            finish(
                fig,
                out
                / plot_stem(
                    "03_PD_current",
                    group,
                    site,
                ),
            )

    # --------------------------------------------------------
    # 04 EQE-V
    # --------------------------------------------------------

    if COL["eqe"] is not None:
        y = df[
            COL["eqe"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(y)
        )

        if np.any(m):
            fig, ax = new_fig()

            ax.plot(
                V[m],
                y[m],
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.75,
            )

            ax.set_xlabel(
                "Voltage (V)"
            )
            ax.set_ylabel(
                "EQE (%)"
            )

            finish(
                fig,
                out
                / plot_stem(
                    "04_EQE_voltage",
                    group,
                    site,
                ),
            )

    # --------------------------------------------------------
    # 05 Color purity-V，从 Von 开始
    # --------------------------------------------------------

    if COL["purity"] is not None:
        y = df[
            COL["purity"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(y)
        )

        if np.isfinite(turn_on):
            m &= V >= turn_on

        if np.any(m):
            fig, ax = new_fig()

            ax.plot(
                V[m],
                y[m],
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.75,
            )

            ax.set_xlabel(
                "Voltage (V)"
            )
            ax.set_ylabel(
                "Color purity"
            )

            finish(
                fig,
                out
                / plot_stem(
                    "05_color_purity",
                    group,
                    site,
                ),
            )

    # --------------------------------------------------------
    # 06 CIE x-y，从 Von 开始
    # --------------------------------------------------------

    if (
        COL["cie_x"] is not None
        and COL["cie_y"] is not None
    ):
        cx = df[
            COL["cie_x"]
        ].to_numpy(float)

        cy = df[
            COL["cie_y"]
        ].to_numpy(float)

        m = (
            np.isfinite(V)
            & np.isfinite(cx)
            & np.isfinite(cy)
        )

        if np.isfinite(turn_on):
            m &= V >= turn_on

        if np.any(m):
            vv = V[m]
            xx = cx[m]
            yy = cy[m]

            fig, ax = new_fig(
                aspect=1.0
            )

            ax.plot(
                xx,
                yy,
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.75,
            )

            ax.annotate(
                f"{vv[0]:.2f} V",
                xy=(xx[0], yy[0]),
                xytext=(8, 8),
                textcoords=(
                    "offset points"
                ),
                fontsize=7,
            )

            if len(vv) > 1:
                ax.annotate(
                    f"{vv[-1]:.2f} V",
                    xy=(
                        xx[-1],
                        yy[-1],
                    ),
                    xytext=(8, -14),
                    textcoords=(
                        "offset points"
                    ),
                    fontsize=7,
                )

            ax.set_xlabel("CIE x")
            ax.set_ylabel("CIE y")

            finish(
                fig,
                out
                / plot_stem(
                    "06_CIE_xy",
                    group,
                    site,
                ),
            )




def process_data_file(
    path: Path,
    out: Path,
):
    df = pd.read_excel(path)

    site_groups = split_by_site(
        df,
        spectrum_fallback_first_col=False,
    )

    group = group_number(path)

    print(
        f"  SN{sn_digits(path)} -> "
        f"group {group}"
    )

    for site, site_df in site_groups:
        print(
            f"  Site {site}: "
            f"{len(site_df)} rows"
        )

        process_one_data_site(
            path,
            site_df,
            site,
            group,
            out,
        )


# ============================================================
# 8. Data：4×4 EQE 总览
# ============================================================

def build_eqe_4x4_for_experiment(
    experiment_source_dir: Path,
):
    """
    对一个实验项目汇总所有 Data 文件，生成一个 4×4 EQE 总览。

    布局：
      行：Group 1, 2, 3, 4
      列：Site 1, 2, 3, 4

    Group 由文件名中的 SN 数字逐位求和得到。
    Site 由 Data 表内的 Site 列得到。

    如果同一个 Group-Site 有多个 Data 文件：
      采用文件名按字典序最后一个，即当前时间戳命名规则下的最新文件。

    没有数据的格子保持空白。
    """
    if not experiment_source_dir.exists():
        return

    data_files = []

    for p in experiment_source_dir.rglob("*"):
        if p.is_file() and classify_file(p) == "data":
            data_files.append(p)

    data_files.sort()

    # (group, site) -> (source_path, V, EQE)
    cells = {}

    for path in data_files:
        try:
            group = group_number(path)
        except Exception:
            continue

        if group not in EQE_GRID_GROUPS:
            continue

        try:
            df_all = pd.read_excel(path)
        except Exception as exc:
            warnings.warn(
                f"4×4 EQE：无法读取 {path.name}: {exc}"
            )
            continue

        try:
            site_groups = split_by_site(
                df_all,
                spectrum_fallback_first_col=False,
            )
        except Exception as exc:
            warnings.warn(
                f"4×4 EQE：Site 分组失败 {path.name}: {exc}"
            )
            continue

        for site, site_df in site_groups:
            site = str(site)

            if site not in EQE_GRID_SITES:
                continue

            v_col = find_col(
                site_df,
                ["VOLT(V)", "Voltage(V)", "Voltage"],
            )
            eqe_col = find_col(
                site_df,
                ["EQE(%)"],
            )

            if v_col is None or eqe_col is None:
                continue

            v = pd.to_numeric(
                site_df[v_col],
                errors="coerce",
            ).to_numpy(float)

            eqe = pd.to_numeric(
                site_df[eqe_col],
                errors="coerce",
            ).to_numpy(float)

            mask = np.isfinite(v) & np.isfinite(eqe)

            if not np.any(mask):
                continue

            v = v[mask]
            eqe = eqe[mask]

            order = np.argsort(v)
            v = v[order]
            eqe = eqe[order]

            key = (group, site)

            # data_files 已按文件名升序遍历，因此后出现的覆盖前面的，
            # 即保留同一 Group-Site 的最新时间戳文件。
            cells[key] = (
                path,
                v,
                eqe,
            )

    # 即使只有部分格子有数据，也生成 4×4。
    if not cells:
        return

    # 全局坐标范围，使 16 格可直接比较。
    all_v = np.concatenate(
        [item[1] for item in cells.values()]
    )
    all_eqe = np.concatenate(
        [item[2] for item in cells.values()]
    )

    finite_v = all_v[np.isfinite(all_v)]
    finite_eqe = all_eqe[np.isfinite(all_eqe)]

    if len(finite_v) == 0 or len(finite_eqe) == 0:
        return

    xmin = float(np.nanmin(finite_v))
    xmax = float(np.nanmax(finite_v))

    ymin = min(
        0.0,
        float(np.nanmin(finite_eqe)),
    )
    ymax = float(np.nanmax(finite_eqe))

    if xmax <= xmin:
        xmax = xmin + 1.0

    if ymax <= ymin:
        ymax = ymin + 1.0

    # 留少量边距
    xpad = 0.03 * (xmax - xmin)
    ypad = 0.06 * (ymax - ymin)

    set_style(
        journal=JOURNAL,
        venue=None,
        column="double",
        use_tex=False,
    )

    fig, axes = plt.subplots(
        4,
        4,
        figsize=(7.09, 7.09),
        sharex=True,
        sharey=True,
    )

    for r, group in enumerate(EQE_GRID_GROUPS):
        for c, site in enumerate(EQE_GRID_SITES):
            ax = axes[r, c]
            key = (group, site)

            if key not in cells:
                # “没有的组空着”
                ax.axis("off")
                continue

            _, v, eqe = cells[key]

            ax.plot(
                v,
                eqe,
                marker="o",
                markerfacecolor="white",
                markeredgewidth=0.65,
                linewidth=1.0,
                markersize=3.0,
            )

            ax.set_xlim(
                xmin - xpad,
                xmax + xpad,
            )
            ax.set_ylim(
                ymin - ypad,
                ymax + ypad,
            )

            ax.tick_params(
                which="both",
                direction="in",
                top=True,
                right=True,
                labelsize=6.5,
            )

            # 列标题：Site
            if r == 0:
                ax.set_title(
                    f"Site {site}",
                    fontsize=7.5,
                    pad=4,
                )

            # 行标题：Group，放在左侧 y label
            if c == 0:
                ax.set_ylabel(
                    f"Group {group}\nEQE (%)",
                    fontsize=7.2,
                )

            # 只在最底行显示 x 轴标题
            if r == 3:
                ax.set_xlabel(
                    "Voltage (V)",
                    fontsize=7.2,
                )

    # 对缺失的第一行/第一列标题进行补偿：
    # 即使 (Group1, SiteX) 缺失，也仍让列标题可见。
    for c, site in enumerate(EQE_GRID_SITES):
        if axes[0, c].axison is False:
            axes[0, c].axis("off")
            axes[0, c].text(
                0.5,
                1.02,
                f"Site {site}",
                transform=axes[0, c].transAxes,
                ha="center",
                va="bottom",
                fontsize=7.5,
            )

    for r, group in enumerate(EQE_GRID_GROUPS):
        if axes[r, 0].axison is False:
            axes[r, 0].axis("off")
            axes[r, 0].text(
                -0.08,
                0.5,
                f"Group {group}",
                transform=axes[r, 0].transAxes,
                rotation=90,
                ha="center",
                va="center",
                fontsize=7.2,
            )

    fig.supxlabel(
        "Voltage (V)",
        fontsize=8,
        y=0.02,
    )
    fig.supylabel(
        "EQE (%)",
        fontsize=8,
        x=0.02,
    )

    fig.tight_layout(
        rect=(0.04, 0.04, 1.0, 1.0)
    )

    # EQE 4×4 放在实验项目根目录，
    # 与 Data/、VASpectrum/ 两个文件夹并列。
    experiment_output_dir = (
        PLOT_ROOT
        / experiment_source_dir.name
    )
    experiment_output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 删除旧 PDF，之后只保留 PNG。
    old_pdf = experiment_output_dir / "EQE_4x4.pdf"
    if old_pdf.exists():
        old_pdf.unlink()

    save_figure(
        fig,
        experiment_output_dir / "EQE_4x4",
        formats=("png",),
        dpi=DPI,
    )

    plt.close(fig)

    print(
        "  生成 EQE 4×4：",
        experiment_output_dir / "EQE_4x4.png",
    )


# ============================================================
# 9. VASpectrum 工具
# ============================================================

def integrate_spectrum(wl, y):
    m = (
        np.isfinite(wl)
        & np.isfinite(y)
    )

    if np.count_nonzero(m) < 2:
        return np.nan

    if hasattr(np, "trapezoid"):
        return float(
            np.trapezoid(
                y[m],
                wl[m],
            )
        )

    return float(
        np.trapz(
            y[m],
            wl[m],
        )
    )


def peak_wavelength(wl, y):
    m = (
        np.isfinite(wl)
        & np.isfinite(y)
    )

    if not np.any(m):
        return np.nan

    xx = wl[m]
    yy = y[m]

    return float(
        xx[np.nanargmax(yy)]
    )


def calc_fwhm(wl, y):
    m = (
        np.isfinite(wl)
        & np.isfinite(y)
    )

    x = np.asarray(
        wl,
        float,
    )[m]

    yy = np.asarray(
        y,
        float,
    )[m]

    if len(x) < 3:
        return np.nan

    yy = yy - np.nanmin(yy)

    ymax = np.nanmax(yy)

    if (
        not np.isfinite(ymax)
        or ymax <= 0
    ):
        return np.nan

    half = ymax / 2.0
    imax = int(
        np.nanargmax(yy)
    )

    left = np.where(
        yy[: imax + 1] <= half
    )[0]

    if len(left) == 0:
        return np.nan

    i1 = int(left[-1])

    if i1 >= imax:
        return np.nan

    i2 = i1 + 1

    x1, x2 = x[i1], x[i2]
    y1, y2 = yy[i1], yy[i2]

    if y2 == y1:
        left_cross = x1
    else:
        left_cross = (
            x1
            + (half - y1)
            * (x2 - x1)
            / (y2 - y1)
        )

    right = np.where(
        yy[imax:] <= half
    )[0]

    if len(right) == 0:
        return np.nan

    j2 = (
        imax
        + int(right[0])
    )

    if j2 <= imax:
        return np.nan

    j1 = j2 - 1

    x1, x2 = x[j1], x[j2]
    y1, y2 = yy[j1], yy[j2]

    if y2 == y1:
        right_cross = x2
    else:
        right_cross = (
            x1
            + (half - y1)
            * (x2 - x1)
            / (y2 - y1)
        )

    return float(
        right_cross
        - left_cross
    )


def process_one_spectrum_site(
    source_path: Path,
    site_df: pd.DataFrame,
    site: str,
    group: int,
    out: Path,
):
    """
    对一个 VASpectrum 文件中的一个 Site 单独作图。

    约定：
      第 1 列：Site
      第 2 列：Voltage
      第 3 列起：波长
    """
    df = site_df.copy()

    if df.shape[1] < 3:
        raise ValueError(
            f"{source_path.name} / Site {site}: "
            "光谱列数小于 3。"
        )

    voltages = pd.to_numeric(
        df.iloc[:, 1],
        errors="coerce",
    ).to_numpy(float)

    wavelengths_all = np.array(
        [
            float(c)
            for c in df.columns[2:]
        ],
        dtype=float,
    )

    spectra_all = (
        df.iloc[:, 2:]
        .apply(
            pd.to_numeric,
            errors="coerce",
        )
        .to_numpy(float)
    )

    wm = (
        np.isfinite(wavelengths_all)
        & (
            wavelengths_all
            >= WL_MIN
        )
        & (
            wavelengths_all
            <= WL_MAX
        )
    )

    wl = wavelengths_all[wm]
    spectra = spectra_all[:, wm]

    integrated = np.array(
        [
            integrate_spectrum(
                wl,
                y,
            )
            for y in spectra
        ],
        dtype=float,
    )

    peaks = np.array(
        [
            peak_wavelength(
                wl,
                y,
            )
            for y in spectra
        ],
        dtype=float,
    )

    widths = np.array(
        [
            calc_fwhm(
                wl,
                y,
            )
            for y in spectra
        ],
        dtype=float,
    )

    max_i = (
        np.nanmax(integrated)
        if np.any(
            np.isfinite(integrated)
        )
        else np.nan
    )

    stable = (
        np.isfinite(integrated)
        & np.isfinite(peaks)
        & np.isfinite(widths)
    )

    if np.isfinite(max_i):
        stable &= (
            integrated
            >= STABLE_INTENSITY_FRACTION
            * max_i
        )

    if np.count_nonzero(stable) < 3:
        stable = (
            np.isfinite(integrated)
            & np.isfinite(peaks)
            & np.isfinite(widths)
        )

    stable_peak = (
        float(
            np.nanmedian(
                peaks[stable]
            )
        )
        if np.any(stable)
        else np.nan
    )

    stable_width = (
        float(
            np.nanmedian(
                widths[stable]
            )
        )
        if np.any(stable)
        else np.nan
    )

    # --------------------------------------------------------
    # 01 EL heatmap
    # 用户示例：
    # 01_EL_heatmap_1_2
    # --------------------------------------------------------

    z = np.array(
        spectra,
        copy=True,
    )

    z[~np.isfinite(z)] = 0
    z[z < 0] = 0

    valid_v = np.isfinite(voltages)

    if np.any(valid_v):
        fig, ax = new_fig(
            column="double",
            aspect=0.56,
        )

        mesh = ax.pcolormesh(
            wl,
            voltages,
            z,
            shading="auto",
            rasterized=True,
        )

        cbar = fig.colorbar(
            mesh,
            ax=ax,
            pad=0.02,
        )

        cbar.set_label(
            "EL intensity (a.u.)"
        )

        ax.set_xlabel(
            "Wavelength (nm)"
        )
        ax.set_ylabel(
            "Voltage (V)"
        )

        text = []

        if np.isfinite(stable_peak):
            text.append(
                "Stable peak: "
                f"{stable_peak:.1f} nm"
            )

        if np.isfinite(stable_width):
            text.append(
                "Stable FWHM: "
                f"{stable_width:.1f} nm"
            )

        if text:
            ax.text(
                0.015,
                0.985,
                "\n".join(text),
                transform=ax.transAxes,
                va="top",
                fontsize=7.5,
                bbox={
                    "boxstyle":
                        "round,pad=0.25",
                    "facecolor":
                        "white",
                    "edgecolor":
                        "0.75",
                    "alpha": 0.88,
                },
            )

        finish(
            fig,
            out
            / plot_stem(
                "01_EL_heatmap",
                group,
                site,
            ),
        )

    # --------------------------------------------------------
    # 02 Normalized spectra
    # --------------------------------------------------------

    valid_indices = np.where(
        np.isfinite(voltages)
    )[0]

    if len(valid_indices):
        select_positions = np.unique(
            np.linspace(
                0,
                len(valid_indices) - 1,
                min(
                    6,
                    len(valid_indices),
                ),
            )
            .round()
            .astype(int)
        )

        fig, ax = new_fig(
            column="double",
            aspect=0.55,
        )

        n = 0

        for pos in select_positions:
            idx = valid_indices[pos]

            y = spectra[idx]
            ymax = np.nanmax(y)

            if (
                np.isfinite(ymax)
                and ymax > 0
            ):
                ax.plot(
                    wl,
                    y / ymax,
                    label=(
                        f"{voltages[idx]:.2f} V"
                    ),
                )
                n += 1

        if n:
            ax.set_xlabel(
                "Wavelength (nm)"
            )
            ax.set_ylabel(
                "Normalized intensity "
                "(a.u.)"
            )

            ax.set_xlim(
                WL_MIN,
                WL_MAX,
            )

            ax.legend(
                frameon=False,
                ncol=min(3, n),
            )

            finish(
                fig,
                out
                / plot_stem(
                    "02_normalized_spectra",
                    group,
                    site,
                ),
            )

        else:
            plt.close(fig)

    # --------------------------------------------------------
    # 03 Peak wavelength-V
    # --------------------------------------------------------

    m = (
        np.isfinite(voltages)
        & np.isfinite(peaks)
    )

    if np.any(m):
        fig, ax = new_fig()

        ax.plot(
            voltages[m],
            peaks[m],
            marker="o",
            markerfacecolor="white",
            markeredgewidth=0.75,
        )

        if np.isfinite(stable_peak):
            ax.axhline(
                stable_peak,
                linestyle="--",
                linewidth=0.9,
            )
            ax.text(
                0.98,
                0.95,
                f"Stable peak = {stable_peak:.1f} nm",
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=7,
            )

        ax.set_xlabel(
            "Voltage (V)"
        )
        ax.set_ylabel(
            "Peak wavelength (nm)"
        )

        finish(
            fig,
            out
            / plot_stem(
                "03_peak_wavelength",
                group,
                site,
            ),
        )

    # --------------------------------------------------------
    # 04 FWHM-V
    # --------------------------------------------------------

    m = (
        np.isfinite(voltages)
        & np.isfinite(widths)
    )

    if np.any(m):
        fig, ax = new_fig()

        ax.plot(
            voltages[m],
            widths[m],
            marker="o",
            markerfacecolor="white",
            markeredgewidth=0.75,
        )

        if np.isfinite(stable_width):
            ax.axhline(
                stable_width,
                linestyle="--",
                linewidth=0.9,
            )
            ax.text(
                0.98,
                0.95,
                f"Stable FWHM = {stable_width:.1f} nm",
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=7,
            )

        ax.set_xlabel(
            "Voltage (V)"
        )
        ax.set_ylabel(
            "FWHM (nm)"
        )

        finish(
            fig,
            out
            / plot_stem(
                "04_FWHM",
                group,
                site,
            ),
        )

    # --------------------------------------------------------
    # 05 Integrated EL-V
    # --------------------------------------------------------

    m = (
        np.isfinite(voltages)
        & np.isfinite(integrated)
    )

    if np.any(m):
        fig, ax = new_fig()

        ax.plot(
            voltages[m],
            integrated[m],
            marker="o",
            markerfacecolor="white",
            markeredgewidth=0.75,
        )

        ax.set_xlabel(
            "Voltage (V)"
        )
        ax.set_ylabel(
            "Integrated EL intensity "
            "(a.u.)"
        )

        finish(
            fig,
            out
            / plot_stem(
                "05_integrated_EL",
                group,
                site,
            ),
        )




def process_spectrum_file(
    path: Path,
    out: Path,
):
    df = pd.read_csv(path)

    site_groups = split_by_site(
        df,
        spectrum_fallback_first_col=True,
    )

    group = group_number(path)

    print(
        f"  SN{sn_digits(path)} -> "
        f"group {group}"
    )

    for site, site_df in site_groups:
        print(
            f"  Site {site}: "
            f"{len(site_df)} rows"
        )

        process_one_spectrum_site(
            path,
            site_df,
            site,
            group,
            out,
        )


# ============================================================
# 10. choose：按论文 Figure 3C–F 比较指定器件
# ============================================================

def _latest_data_for_selection(
    experiment_source_dir: Path,
):
    """
    返回：
      {(group, site): {
          "path": Path,
          "df": site_df,
      }}

    若同一 Group-Site 有多个 Data 文件，
    采用文件名时间戳最新的一个。
    """
    result = {}

    files = sorted(
        p
        for p in experiment_source_dir.rglob("*")
        if p.is_file()
        and classify_file(p) == "data"
    )

    for path in files:
        try:
            group = group_number(path)
        except Exception:
            continue

        wanted_sites = {
            site
            for g, site in CHOOSE_SELECTIONS
            if g == group
        }

        if not wanted_sites:
            continue

        try:
            df = pd.read_excel(path)
            site_groups = split_by_site(
                df,
                spectrum_fallback_first_col=False,
            )
        except Exception as exc:
            warnings.warn(
                f"choose Data 读取失败 {path.name}: {exc}"
            )
            continue

        for site, site_df in site_groups:
            site = str(site)

            key = (group, site)

            if key not in CHOOSE_SELECTIONS:
                continue

            # files 已按时间戳文件名升序，因此后面的覆盖前面的
            result[key] = {
                "path": path,
                "df": site_df.copy(),
            }

    return result


def _latest_spectrum_for_selection(
    experiment_source_dir: Path,
):
    """
    返回：
      {(group, site): {
          "path": Path,
          "df": site_df,
      }}

    若同一 Group-Site 有多个 VASpectrum 文件，
    采用时间戳最新的一个。
    """
    result = {}

    files = sorted(
        p
        for p in experiment_source_dir.rglob("*")
        if p.is_file()
        and classify_file(p) == "spectrum"
    )

    for path in files:
        try:
            group = group_number(path)
        except Exception:
            continue

        wanted_sites = {
            site
            for g, site in CHOOSE_SELECTIONS
            if g == group
        }

        if not wanted_sites:
            continue

        try:
            df = pd.read_csv(path)
            site_groups = split_by_site(
                df,
                spectrum_fallback_first_col=True,
            )
        except Exception as exc:
            warnings.warn(
                f"choose VASpectrum 读取失败 {path.name}: {exc}"
            )
            continue

        for site, site_df in site_groups:
            site = str(site)

            key = (group, site)

            if key not in CHOOSE_SELECTIONS:
                continue

            result[key] = {
                "path": path,
                "df": site_df.copy(),
            }

    return result


def _choose_data_arrays(site_df: pd.DataFrame):
    """
    提取论文 Figure 3D–F 所需物理量。

    需要时自动匹配：
      Voltage
      Current density J
      Luminance
      PE / luminous efficiency
      CE
      EQE
    """
    df = site_df.copy()
    df.columns = [
        str(c).strip()
        for c in df.columns
    ]

    cols = {
        "v": find_col(
            df,
            [
                "VOLT(V)",
                "Voltage(V)",
                "Voltage",
            ],
        ),
        "j": find_col(
            df,
            [
                "Current Density(mA/cm2)",
                "Current Density(mA/cm²)",
                "Current density(mA/cm2)",
                "Current density(mA/cm²)",
                "J(mA/cm2)",
                "J(mA/cm²)",
            ],
        ),
        "l": find_col(
            df,
            [
                "Luminance(Cd/m2)",
                "Luminance(cd/m2)",
                "Luminance(cd/m²)",
                "Luminance(Cd/m²)",
            ],
        ),
        "pe": find_col(
            df,
            [
                "Luminous efficiency(lm/W)",
                "Luminous Efficiency(lm/W)",
                "Power Efficiency(lm/W)",
                "PE(lm/W)",
            ],
        ),
        "ce": find_col(
            df,
            [
                "CE(cd/A)",
                "Current Efficiency(cd/A)",
                "Current efficiency(cd/A)",
            ],
        ),
        "eqe": find_col(
            df,
            [
                "EQE(%)",
                "EQE (%)",
            ],
        ),
    }

    arrays = {}

    for key, col in cols.items():
        if col is None:
            arrays[key] = None
        else:
            arrays[key] = pd.to_numeric(
                df[col],
                errors="coerce",
            ).to_numpy(float)

    return arrays


def _choose_spectrum_arrays(site_df: pd.DataFrame):
    """
    VASpectrum：
      第 1 列 Site
      第 2 列 Voltage
      第 3 列起 wavelength
    """
    df = site_df.copy()

    if df.shape[1] < 3:
        return None

    voltages = pd.to_numeric(
        df.iloc[:, 1],
        errors="coerce",
    ).to_numpy(float)

    try:
        wavelengths_all = np.array(
            [
                float(c)
                for c in df.columns[2:]
            ],
            dtype=float,
        )
    except Exception:
        return None

    spectra_all = (
        df.iloc[:, 2:]
        .apply(
            pd.to_numeric,
            errors="coerce",
        )
        .to_numpy(float)
    )

    wm = (
        np.isfinite(wavelengths_all)
        & (wavelengths_all >= WL_MIN)
        & (wavelengths_all <= WL_MAX)
    )

    return {
        "v": voltages,
        "wl": wavelengths_all[wm],
        "spectra": spectra_all[:, wm],
    }


def build_choose_comparison(
    experiment_source_dir: Path,
):
    """
    在：
      /作图/实验/<实验项目>/choose/

    生成论文 Figure 3C–F 风格的比较图：

      01_normalized_EL_spectra
      02_J_L_voltage
      03_PE_CE_current_density
      04_EQE_luminance
      05_log_current_voltage

    固定器件：
      1-1
      3-2
      3-4
    """
    data_map = _latest_data_for_selection(
        experiment_source_dir
    )

    spectrum_map = _latest_spectrum_for_selection(
        experiment_source_dir
    )

    available_any = (
        bool(data_map)
        or bool(spectrum_map)
    )

    if not available_any:
        return

    choose_dir = (
        PLOT_ROOT
        / experiment_source_dir.name
        / "choose"
    )

    draw_choose_comparison(data_map, spectrum_map, CHOOSE_SELECTIONS, choose_dir)


def draw_choose_comparison(data_map, spectrum_map, selections, choose_dir):
    choose_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 清理旧的 choose 图，避免改规则后残留旧版本。
    for p in choose_dir.glob(
        "0[1-5]_*.pdf"
    ):
        p.unlink()

    for p in choose_dir.glob(
        "0[1-5]_*.png"
    ):
        p.unlink()

    print()
    print("=" * 72)
    print("生成 choose 比较图")
    print("=" * 72)
    print(
        "选择：",
        ", ".join(
            f"{g}-{s}"
            for g, s in selections
        ),
    )

    # ========================================================
    # 01 Figure 3C：Normalized EL spectra
    # ========================================================

    set_style(
        journal=JOURNAL,
        venue=None,
        column="single",
        use_tex=False,
    )

    fig, ax = plt.subplots(
        figsize=(3.35, 3.35 * 0.76)
    )

    n = 0

    for key in selections:
        if key not in spectrum_map:
            continue

        spec = _choose_spectrum_arrays(
            spectrum_map[key]["df"]
        )

        if spec is None:
            continue

        wl = spec["wl"]
        spectra = spec["spectra"]
        voltages = spec["v"]

        # 对整组 Site 中最强的光谱取作代表，
        # 避免低压噪声影响比较。
        max_per_row = np.array(
            [
                np.nanmax(row)
                if np.any(np.isfinite(row))
                else np.nan
                for row in spectra
            ],
            dtype=float,
        )

        if not np.any(np.isfinite(max_per_row)):
            continue

        idx = int(
            np.nanargmax(max_per_row)
        )

        y = spectra[idx]

        ymax = np.nanmax(y)

        if not np.isfinite(ymax) or ymax <= 0:
            continue

        yn = y / ymax

        peak_idx = int(
            np.nanargmax(yn)
        )

        peak_nm = float(
            wl[peak_idx]
        )

        label = (
            f"{key[0]}-{key[1]} "
            f"({peak_nm:.0f} nm)"
        )

        ax.plot(
            wl,
            yn,
            linewidth=1.25,
            label=label,
        )

        n += 1

    if n:
        ax.set_xlabel(
            "Wavelength (nm)"
        )
        ax.set_ylabel(
            "Normalized EL intensity (a.u.)"
        )
        ax.set_xlim(
            WL_MIN,
            WL_MAX,
        )
        ax.set_ylim(
            bottom=0,
        )
        ax.tick_params(
            which="both",
            direction="in",
            top=True,
            right=True,
        )
        ax.legend(
            frameon=False,
            fontsize=7,
        )

        fig.tight_layout()

        save_figure(
            fig,
            choose_dir
            / "01_normalized_EL_spectra",
            formats=FORMATS,
            dpi=DPI,
        )

    plt.close(fig)

    # ========================================================
    # 02 Figure 3D：J and L vs Voltage
    # ========================================================

    set_style(
        journal=JOURNAL,
        venue=None,
        column="double",
        use_tex=False,
    )

    fig, ax_j = plt.subplots(
        figsize=(7.09, 7.09 * 0.55)
    )

    ax_l = ax_j.twinx()

    handles = []
    labels = []
    n_j = 0
    n_l = 0

    for key in selections:
        if key not in data_map:
            continue

        arr = _choose_data_arrays(
            data_map[key]["df"]
        )

        v = arr["v"]
        j = arr["j"]
        lum = arr["l"]

        if v is None:
            continue

        device_label = (
            f"{key[0]}-{key[1]}"
        )

        color = None

        if j is not None:
            m = (
                np.isfinite(v)
                & np.isfinite(j)
            )

            if np.any(m):
                line, = ax_j.plot(
                    v[m],
                    j[m],
                    marker="o",
                    markerfacecolor="white",
                    markeredgewidth=0.65,
                    linewidth=1.1,
                    markersize=3,
                    label=device_label,
                )

                color = line.get_color()

                handles.append(line)
                labels.append(
                    f"{device_label} J"
                )
                n_j += 1

        if lum is not None:
            m = (
                np.isfinite(v)
                & np.isfinite(lum)
                & (lum > 0)
            )

            if np.any(m):
                kwargs = dict(
                    linestyle="--",
                    linewidth=1.1,
                    marker="s",
                    markerfacecolor="none",
                    markersize=3,
                )

                if color is not None:
                    kwargs["color"] = color

                line_l, = ax_l.plot(
                    v[m],
                    lum[m],
                    **kwargs,
                )

                handles.append(line_l)
                labels.append(
                    f"{device_label} L"
                )
                n_l += 1

    if n_j or n_l:
        ax_j.set_xlabel(
            "Voltage (V)"
        )

        ax_j.set_ylabel(
            r"Current density (mA cm$^{-2}$)"
        )

        ax_l.set_ylabel(
            r"Luminance (cd m$^{-2}$)"
        )

        if n_l:
            ax_l.set_yscale(
                "log"
            )

        ax_j.tick_params(
            which="both",
            direction="in",
            top=True,
        )

        ax_l.tick_params(
            which="both",
            direction="in",
            right=True,
        )

        ax_j.legend(
            handles,
            labels,
            frameon=False,
            fontsize=7,
            ncol=2,
            loc="best",
        )

        fig.tight_layout()

        save_figure(
            fig,
            choose_dir
            / "02_J_L_voltage",
            formats=FORMATS,
            dpi=DPI,
        )

    plt.close(fig)

    # ========================================================
    # 03 Figure 3E：PE and CE vs Current density
    # ========================================================

    set_style(
        journal=JOURNAL,
        venue=None,
        column="double",
        use_tex=False,
    )

    fig, ax_pe = plt.subplots(
        figsize=(7.09, 7.09 * 0.55)
    )

    ax_ce = ax_pe.twinx()

    handles = []
    labels = []
    n_pe = 0
    n_ce = 0

    for key in selections:
        if key not in data_map:
            continue

        arr = _choose_data_arrays(
            data_map[key]["df"]
        )

        j = arr["j"]
        pe = arr["pe"]
        ce = arr["ce"]

        if j is None:
            continue

        device_label = (
            f"{key[0]}-{key[1]}"
        )

        color = None

        if pe is not None:
            m = (
                np.isfinite(j)
                & np.isfinite(pe)
                & (j >= 0)
            )

            if np.any(m):
                order = np.argsort(
                    j[m]
                )

                x = j[m][order]
                y = pe[m][order]

                line, = ax_pe.plot(
                    x,
                    y,
                    marker="o",
                    markerfacecolor="white",
                    markeredgewidth=0.65,
                    linewidth=1.1,
                    markersize=3,
                )

                color = line.get_color()

                handles.append(line)
                labels.append(
                    f"{device_label} PE"
                )
                n_pe += 1

        if ce is not None:
            m = (
                np.isfinite(j)
                & np.isfinite(ce)
                & (j >= 0)
            )

            if np.any(m):
                order = np.argsort(
                    j[m]
                )

                x = j[m][order]
                y = ce[m][order]

                kwargs = dict(
                    linestyle="--",
                    linewidth=1.1,
                    marker="s",
                    markerfacecolor="none",
                    markersize=3,
                )

                if color is not None:
                    kwargs["color"] = color

                line_ce, = ax_ce.plot(
                    x,
                    y,
                    **kwargs,
                )

                handles.append(line_ce)
                labels.append(
                    f"{device_label} CE"
                )
                n_ce += 1

    if n_pe or n_ce:
        ax_pe.set_xlabel(
            r"Current density (mA cm$^{-2}$)"
        )

        ax_pe.set_ylabel(
            r"Power efficiency (lm W$^{-1}$)"
        )

        ax_ce.set_ylabel(
            r"Current efficiency (cd A$^{-1}$)"
        )

        ax_pe.tick_params(
            which="both",
            direction="in",
            top=True,
        )

        ax_ce.tick_params(
            which="both",
            direction="in",
            right=True,
        )

        ax_pe.legend(
            handles,
            labels,
            frameon=False,
            fontsize=7,
            ncol=2,
            loc="best",
        )

        fig.tight_layout()

        save_figure(
            fig,
            choose_dir
            / "03_PE_CE_current_density",
            formats=FORMATS,
            dpi=DPI,
        )

    plt.close(fig)

    # ========================================================
    # 04 Figure 3F：EQE roll-off vs Luminance
    # ========================================================

    set_style(
        journal=JOURNAL,
        venue=None,
        column="single",
        use_tex=False,
    )

    fig, ax = plt.subplots(
        figsize=(3.35, 3.35 * 0.76)
    )

    n = 0

    for key in selections:
        if key not in data_map:
            continue

        arr = _choose_data_arrays(
            data_map[key]["df"]
        )

        lum = arr["l"]
        eqe = arr["eqe"]

        if lum is None or eqe is None:
            continue

        m = (
            np.isfinite(lum)
            & np.isfinite(eqe)
            & (lum >= 0)
        )

        if not np.any(m):
            continue

        x = lum[m]
        y = eqe[m]

        order = np.argsort(x)

        x = x[order]
        y = y[order]

        eqe_max = float(
            np.nanmax(y)
        )

        label = (
            f"{key[0]}-{key[1]} "
            f"(max {eqe_max:.1f}%)"
        )

        ax.plot(
            x,
            y,
            marker="o",
            markerfacecolor="white",
            markeredgewidth=0.65,
            linewidth=1.1,
            markersize=3,
            label=label,
        )

        # 标出 EQE 最大值点
        imax = int(
            np.nanargmax(y)
        )

        ax.scatter(
            [x[imax]],
            [y[imax]],
            s=18,
            zorder=5,
        )

        n += 1

    if n:
        ax.set_xlabel(
            r"Luminance (cd m$^{-2}$)"
        )
        ax.set_ylabel(
            "EQE (%)"
        )

        ax.set_ylim(
            bottom=0,
        )

        ax.tick_params(
            which="both",
            direction="in",
            top=True,
            right=True,
        )

        ax.legend(
            frameon=False,
            fontsize=7,
        )

        fig.tight_layout()

        save_figure(
            fig,
            choose_dir
            / "04_EQE_luminance",
            formats=FORMATS,
            dpi=DPI,
        )

    plt.close(fig)

    fig, ax = new_fig()
    for group, site in selections:
        entry = data_map.get((group, site))
        if entry is None:
            continue
        df = entry["df"]
        voltage_col = find_col(df, ["VOLT(V)", "Voltage(V)", "Voltage"])
        current_col = find_col(df, ["CURR(mA)", "Current(mA)"])
        if voltage_col is None or current_col is None:
            continue
        voltage = pd.to_numeric(df[voltage_col], errors="coerce").to_numpy(float)
        current = np.abs(pd.to_numeric(df[current_col], errors="coerce").to_numpy(float))
        valid = np.isfinite(voltage) & np.isfinite(current) & (current > 0)
        if valid.any():
            ax.plot(voltage, np.where(valid, current, np.nan), marker=".",
                    linewidth=1, label=f"{group}-{site}")

    if ax.lines:
        ax.set(xlabel="Voltage (V)", ylabel="|Current| (mA)", yscale="log")
        ax.legend(frameon=False, fontsize=7)
        fig.tight_layout()
        save_figure(fig, choose_dir / "05_log_current_voltage", formats=FORMATS, dpi=DPI)
    plt.close(fig)

    print(
        "choose 输出：",
        choose_dir,
    )


def build_choose_for_all_experiments():
    """
    choose 图不依赖增量状态：
    每次脚本运行都会尝试重新生成。
    """
    experiment_names = sorted(
        {
            path.relative_to(
                SOURCE_ROOT
            ).parts[0]
            for path, _ in discover_files()
            if len(
                path.relative_to(
                    SOURCE_ROOT
                ).parts
            ) >= 2
        }
    )

    for name in experiment_names:
        try:
            build_choose_comparison(
                SOURCE_ROOT / name
            )
        except Exception as exc:
            print(
                f"choose 生成失败：{name}"
            )
            print(
                "原因：",
                exc,
            )


# ============================================================
# 11. 主程序
# ============================================================

def main():
    parser = argparse.ArgumentParser()


    parser.add_argument(
        "--list",
        action="store_true",
        help=(
            "只列出文件和组号，"
            "不实际作图。"
        ),
    )

    args = parser.parse_args()

    discovered = discover_files()

    data_files = [
        p
        for p, kind in discovered
        if kind == "data"
    ]

    spectrum_files = [
        p
        for p, kind in discovered
        if kind == "spectrum"
    ]

    changed = files_needing_processing(
        discovered
    )

    changed_data = [
        (p, k)
        for p, k in changed
        if k == "data"
    ]

    changed_spectrum = [
        (p, k)
        for p, k in changed
        if k == "spectrum"
    ]

    print("=" * 72)
    print("OLED 批量作图（无 JSON）")
    print("=" * 72)
    print(
        f"实验目录：{SOURCE_ROOT}"
    )
    print(
        f"作图目录：{PLOT_ROOT}"
    )
    print()
    print(
        f"发现 Data       : "
        f"{len(data_files)}"
    )
    print(
        f"发现 VASpectrum : "
        f"{len(spectrum_files)}"
    )
    print()
    print(
        f"缺少输出 Data       : "
        f"{len(changed_data)}"
    )
    print(
        f"缺少输出 VASpectrum : "
        f"{len(changed_spectrum)}"
    )
    print()

    if args.list:
        print("[Data]")

        for path in data_files:
            print(
                f" group={group_number(path)} "
                f"SN={sn_digits(path)}  "
                f"{path.relative_to(SOURCE_ROOT)}"
            )

        print()
        print("[VASpectrum]")

        for path in spectrum_files:
            print(
                f" group={group_number(path)} "
                f"SN={sn_digits(path)}  "
                f"{path.relative_to(SOURCE_ROOT)}"
            )

        return

    # EQE 4×4 不使用状态、不比较时间。
    # 每次运行都从当前 Data 重新生成 PNG。
    eqe_experiments = sorted(
        {
            path.relative_to(SOURCE_ROOT).parts[0]
            for path, kind in discovered
            if kind == "data"
            and len(path.relative_to(SOURCE_ROOT).parts) >= 2
        }
    )

    if eqe_experiments:
        print("=" * 72)
        print("重建 EQE 4×4 PNG")
        print("=" * 72)

    for experiment_name in eqe_experiments:
        try:
            build_eqe_4x4_for_experiment(
                SOURCE_ROOT / experiment_name
            )
        except Exception as exc:
            print(
                f"EQE 4×4 失败：{experiment_name}"
            )
            print("原因：", exc)

    if not changed:
        print()
        print(
            "所有源数据均已有对应输出。"
        )
        return

    failures = []

    # --------------------------------------------------------
    # Data
    # --------------------------------------------------------

    if changed_data:
        print("=" * 72)
        print("遍历 Data")
        print("=" * 72)

    for path, kind in changed_data:
        rel = path.relative_to(
            SOURCE_ROOT
        )

        out = output_all_dir(
            path,
            kind,
        )

        print()
        print("[Data]")
        print("输入：", rel)
        print("输出：", out)

        try:
            process_data_file(
                path,
                out,
            )


            print("状态：完成")

        except Exception as exc:
            failures.append(
                (
                    path,
                    exc,
                    traceback.format_exc(),
                )
            )

            print("状态：失败")
            print("原因：", exc)

    # --------------------------------------------------------
    # VASpectrum
    # --------------------------------------------------------

    if changed_spectrum:
        print()
        print("=" * 72)
        print("遍历 VASpectrum")
        print("=" * 72)

    for path, kind in changed_spectrum:
        rel = path.relative_to(
            SOURCE_ROOT
        )

        out = output_all_dir(
            path,
            kind,
        )

        print()
        print("[VASpectrum]")
        print("输入：", rel)
        print("输出：", out)

        try:
            process_spectrum_file(
                path,
                out,
            )


            print("状态：完成")

        except Exception as exc:
            failures.append(
                (
                    path,
                    exc,
                    traceback.format_exc(),
                )
            )

            print("状态：失败")
            print("原因：", exc)

    # --------------------------------------------------------
    # 结束
    # --------------------------------------------------------

    print()
    print("=" * 72)

    if failures:
        print(
            f"完成，但有 "
            f"{len(failures)} 个文件失败。"
        )

        for path, exc, tb in failures:
            print("-" * 72)
            print(path)
            print(exc)
            print(tb)

    else:
        print(
            "所有缺失输出已补齐。"
        )

    print("=" * 72)


if __name__ == "__main__":
    main()
