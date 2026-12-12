"""
paperplot_publication.py
========================

A deterministic publication plotting layer for materials / OLED research.

Default target
--------------
The default ``materials`` profile is intentionally journal-neutral and chosen
as a conservative common denominator for journals such as:

- Nature Communications
- Advanced Materials / Advanced Functional Materials (Wiley)
- ACS journals

It does NOT pretend that all journals have identical production dimensions.
Use the optional journal profiles only when you need final-size matching.

Core principles
---------------
1. Plot at final physical size; never let ``bbox_inches='tight'`` silently
   change the PDF page size.
2. Vector PDF is the primary publication output; PNG is a high-resolution
   convenience copy.
3. Sans-serif typography, embedded TrueType fonts, white background.
4. High-contrast, color-blind-aware colour cycle, plus marker/linestyle
   redundancy for multi-curve plots.
5. Invalid/non-finite/log-incompatible points are never removed silently.
6. Fits explicitly declare the fitting space and report R^2 and uncertainty.
7. No decorative grid/title by default; captions belong in the manuscript.

Required
--------
    numpy, pandas, matplotlib

Optional
--------
    openpyxl  # Excel input

Typical use
-----------
    from paperplot_publication import plot_oled_jv

    plot_oled_jv(
        "device.xlsx",
        x="Voltage",
        y="Current density",
        output="JV",
    )
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
import warnings

import numpy as np
import pandas as pd
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.text import Text
from matplotlib.ticker import AutoMinorLocator
from cycler import cycler


# ---------------------------------------------------------------------------
# Public data structures
# ---------------------------------------------------------------------------

@dataclass
class Curve:
    path: str | Path
    x: str | int
    y: str | int
    label: str | None = None
    sheet: str | int | None = 0
    color: str | None = None
    linestyle: str | None = None
    marker: str | None = None
    linewidth: float | None = None
    markersize: float | None = None
    markerfacecolor: str | None = None
    markeredgewidth: float | None = None
    alpha: float | None = None


@dataclass(frozen=True)
class PublicationProfile:
    single_width_mm: float
    double_width_mm: float
    font_size: float = 7.5
    label_size: float = 8.0
    tick_size: float = 7.0
    legend_size: float = 7.0
    panel_size: float = 8.0
    axes_linewidth: float = 1.0
    data_linewidth: float = 1.35
    marker_size: float = 4.2


# Common safe envelope: ACS single-column upper limit is ~3.33 in (84.6 mm),
# while Nature Communications / Wiley commonly use slightly wider columns.
# Specific profiles are supplied for exact final-size work.
PROFILES: dict[str, PublicationProfile] = {
    "materials": PublicationProfile(84.5, 177.8),
    "nature_communications": PublicationProfile(88.0, 180.0),
    "wiley_advanced": PublicationProfile(85.0, 180.0),
    "acs": PublicationProfile(84.5, 177.8),
}

_PROFILE_ALIASES = {
    "general": "materials",
    "publication": "materials",
    "science": "materials",       # backward-compatible alias
    "plain": "materials",
    "nature": "nature_communications",
    "naturecomms": "nature_communications",
    "nature_comm": "nature_communications",
    "wiley": "wiley_advanced",
    "advanced_materials": "wiley_advanced",
    "advanced_functional_materials": "wiley_advanced",
}

# Okabe-Ito-derived high-contrast palette. Information is additionally encoded
# with marker and linestyle, so colour is never the only differentiator.
_PUBLICATION_COLORS = [
    "#0072B2",  # blue
    "#D55E00",  # vermillion
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#56B4E9",  # sky blue
    "#E69F00",  # orange
    "#000000",  # black
    "#666666",  # dark grey
]

_DEFAULT_MARKERS = ["o", "s", "^", "D", "v", "P", "X", "<", ">"]
_DEFAULT_LINESTYLES = ["-", "--", "-.", ":"]

MM_PER_INCH = 25.4


# ---------------------------------------------------------------------------
# Style layer
# ---------------------------------------------------------------------------

def _resolve_profile(name: str) -> tuple[str, PublicationProfile]:
    key = name.strip().lower().replace("-", "_").replace(" ", "_")
    key = _PROFILE_ALIASES.get(key, key)
    if key not in PROFILES:
        valid = ", ".join(sorted(PROFILES))
        raise ValueError(f"Unknown profile {name!r}. Choose one of: {valid}.")
    return key, PROFILES[key]


def _best_sans_font() -> str:
    installed = {f.name for f in font_manager.fontManager.ttflist}
    for candidate in ("Arial", "Helvetica", "DejaVu Sans"):
        if candidate in installed:
            return candidate
    return "DejaVu Sans"


def _figure_width_inches(profile: PublicationProfile, column: str) -> float:
    if column == "single":
        mm = profile.single_width_mm
    elif column == "double":
        mm = profile.double_width_mm
    else:
        raise ValueError("column must be 'single' or 'double'.")
    return mm / MM_PER_INCH


def set_style(
    *,
    journal: str = "materials",
    profile: str | None = None,
    column: str = "single",
    use_tex: bool = False,
    venue: str | None = None,
) -> dict[str, Any]:
    """
    Apply a deterministic publication style.

    Parameters
    ----------
    journal / profile:
        ``materials`` (default), ``nature_communications``,
        ``wiley_advanced`` or ``acs``. ``profile`` takes precedence.

        ``journal`` is retained for compatibility with older plotting scripts.

    column:
        ``single`` or ``double``.

    use_tex:
        Off by default. Native Matplotlib text is more portable and keeps the
        figure independent of a local LaTeX installation.

    venue:
        Retained only for backward compatibility. External venue style bundles
        are deliberately not applied because they can overwrite publication
        geometry and typography unpredictably.
    """
    if column not in {"single", "double"}:
        raise ValueError("column must be 'single' or 'double'.")

    if venue is not None:
        warnings.warn(
            "venue= is ignored in the publication template. External style "
            "bundles are disabled to keep final geometry deterministic.",
            stacklevel=2,
        )

    requested = profile if profile is not None else journal
    profile_name, spec = _resolve_profile(requested)

    mpl.rcdefaults()
    sans = _best_sans_font()

    # Dynamic mathtext setup keeps ordinary and mathematical text visually
    # consistent on machines where Arial/Helvetica availability differs.
    rc: dict[str, Any] = {
        "font.family": "sans-serif",
        "font.sans-serif": [sans, "Arial", "Helvetica", "DejaVu Sans"],
        "font.size": spec.font_size,
        "axes.labelsize": spec.label_size,
        "axes.titlesize": spec.label_size,
        "axes.linewidth": spec.axes_linewidth,
        "axes.unicode_minus": True,
        "axes.formatter.use_mathtext": True,
        "axes.formatter.useoffset": False,
        "axes.formatter.limits": (-3, 4),
        "xtick.labelsize": spec.tick_size,
        "ytick.labelsize": spec.tick_size,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": True,
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "xtick.minor.size": 2.0,
        "ytick.minor.size": 2.0,
        "xtick.major.width": spec.axes_linewidth,
        "ytick.major.width": spec.axes_linewidth,
        "xtick.minor.width": spec.axes_linewidth,
        "ytick.minor.width": spec.axes_linewidth,
        "lines.linewidth": spec.data_linewidth,
        "lines.markersize": spec.marker_size,
        "legend.fontsize": spec.legend_size,
        "legend.frameon": False,
        "legend.handlelength": 1.8,
        "legend.borderaxespad": 0.4,
        "legend.labelspacing": 0.35,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "savefig.transparent": False,
        "savefig.dpi": 600,
        # Crucial: do not crop the canvas. Final physical dimensions stay exact.
        "savefig.bbox": None,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "axes.prop_cycle": cycler(color=_PUBLICATION_COLORS),
        "text.usetex": bool(use_tex),
    }

    if not use_tex:
        rc.update({
            "mathtext.fontset": "custom",
            "mathtext.rm": sans,
            "mathtext.it": f"{sans}:italic",
            "mathtext.bf": f"{sans}:bold",
        })

    mpl.rcParams.update(rc)

    width = _figure_width_inches(spec, column)
    mpl.rcParams["figure.figsize"] = (width, width * 0.72)

    return {
        "profile": profile_name,
        "column": column,
        "font": sans,
        "single_width_mm": spec.single_width_mm,
        "double_width_mm": spec.double_width_mm,
    }


# ---------------------------------------------------------------------------
# IO and data validation
# ---------------------------------------------------------------------------

def read_table(
    path: str | Path,
    *,
    sheet: str | int | None = 0,
) -> pd.DataFrame:
    """Read CSV / TSV / TXT / DAT / XLSX / XLS."""
    path = Path(path).expanduser()
    if not path.exists():
        raise FileNotFoundError(path)

    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix == ".tsv":
        return pd.read_csv(path, sep="\t")
    if suffix in {".txt", ".dat"}:
        return pd.read_csv(path, sep=None, engine="python")
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path, sheet_name=sheet)

    raise ValueError(
        f"Unsupported file type {suffix!r}. Use csv/tsv/txt/dat/xlsx/xls."
    )


def _column(df: pd.DataFrame, key: str | int) -> np.ndarray:
    """Select a dataframe column by name or zero-based integer index."""
    if isinstance(key, int):
        series = df.iloc[:, key]
    else:
        series = df[key]
    return pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)


def _handle_invalid(message: str, policy: str) -> None:
    if policy == "raise":
        raise ValueError(message)
    if policy == "warn":
        warnings.warn(message, RuntimeWarning, stacklevel=3)
    elif policy != "drop":
        raise ValueError("invalid must be 'warn', 'raise', or 'drop'.")


def _clean_xy(
    x: np.ndarray,
    y: np.ndarray,
    *,
    xscale: str = "linear",
    yscale: str = "linear",
    invalid: str = "warn",
    context: str = "dataset",
) -> tuple[np.ndarray, np.ndarray]:
    if len(x) != len(y):
        raise ValueError(f"{context}: x and y lengths differ ({len(x)} vs {len(y)}).")

    finite = np.isfinite(x) & np.isfinite(y)
    n_bad = int((~finite).sum())
    if n_bad:
        _handle_invalid(
            f"{context}: removed {n_bad} non-finite/non-numeric point(s).",
            invalid,
        )
    x2, y2 = x[finite], y[finite]

    if xscale == "log":
        keep = x2 > 0
        n_bad = int((~keep).sum())
        if n_bad:
            _handle_invalid(
                f"{context}: omitted {n_bad} point(s) with x <= 0 on a log x-axis.",
                invalid,
            )
        x2, y2 = x2[keep], y2[keep]

    if yscale == "log":
        keep = y2 > 0
        n_bad = int((~keep).sum())
        if n_bad:
            _handle_invalid(
                f"{context}: omitted {n_bad} point(s) with y <= 0 on a log y-axis.",
                invalid,
            )
        x2, y2 = x2[keep], y2[keep]

    if len(x2) == 0:
        raise ValueError(f"{context}: no valid points remain after validation.")

    return x2, y2


def _normalize_datasets(
    data: str | Path | Curve | Mapping[str, Any] | Sequence[Any],
    *,
    x: str | int | None,
    y: str | int | None,
    label: str | None,
    sheet: str | int | None,
) -> list[Curve]:
    if isinstance(data, (str, Path)):
        if x is None or y is None:
            raise ValueError("For a single path, x= and y= are required.")
        return [Curve(data, x, y, label=label, sheet=sheet)]

    if isinstance(data, Curve):
        return [data]
    if isinstance(data, Mapping):
        return [Curve(**data)]

    result: list[Curve] = []
    for item in data:
        if isinstance(item, Curve):
            result.append(item)
        elif isinstance(item, Mapping):
            result.append(Curve(**item))
        else:
            raise TypeError("Each dataset must be Curve or a mapping with path/x/y fields.")
    if not result:
        raise ValueError("No datasets were provided.")
    return result


# ---------------------------------------------------------------------------
# Figure helpers
# ---------------------------------------------------------------------------

def _new_axes(
    *,
    column: str,
    aspect: float,
    profile: str,
) -> tuple[plt.Figure, plt.Axes]:
    _, spec = _resolve_profile(profile)
    width = _figure_width_inches(spec, column)
    # Constrained layout adjusts the axes INSIDE the fixed-size canvas.
    # Unlike bbox_inches='tight', it does not change the PDF page size.
    fig, ax = plt.subplots(
        figsize=(width, width * aspect),
        constrained_layout=True,
    )
    return fig, ax


def _format_axes(
    ax: plt.Axes,
    *,
    xlabel: str,
    ylabel: str,
    title: str | None,
    xlim: tuple[float | None, float | None] | None,
    ylim: tuple[float | None, float | None] | None,
    xscale: str,
    yscale: str,
    minor_ticks: bool,
    grid: bool,
) -> None:
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)

    if title:
        warnings.warn(
            "A figure title is usually better placed in the manuscript caption. "
            "The supplied title will still be drawn.",
            UserWarning,
            stacklevel=3,
        )
        ax.set_title(title)

    ax.set_xscale(xscale)
    ax.set_yscale(yscale)

    if xlim is not None:
        ax.set_xlim(*xlim)
    if ylim is not None:
        ax.set_ylim(*ylim)

    ax.tick_params(which="both", direction="in", top=True, right=True)

    if minor_ticks:
        if xscale == "linear":
            ax.xaxis.set_minor_locator(AutoMinorLocator())
        if yscale == "linear":
            ax.yaxis.set_minor_locator(AutoMinorLocator())

    if grid:
        ax.grid(True, which="major", linewidth=1.0, alpha=0.22)


def add_panel_label(
    ax: plt.Axes,
    label: str,
    *,
    x: float = -0.16,
    y: float = 1.06,
    fontsize: float | None = None,
) -> Text:
    """Add a journal-style lowercase bold panel label such as ``a`` or ``b``."""
    if fontsize is None:
        fontsize = max(float(mpl.rcParams["font.size"]), 8.0)
    return ax.text(
        x,
        y,
        label,
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontweight="bold",
        fontsize=fontsize,
        clip_on=False,
    )


def validate_figure(
    fig: plt.Figure,
    *,
    min_font_size: float = 4.5,
    min_line_width: float = 0.5,
) -> list[str]:
    """
    Run lightweight publication checks.

    These are intentionally conservative common-denominator checks. Journal-
    specific production checks still take precedence at submission time.
    """
    issues: list[str] = []

    for text in fig.findobj(match=Text):
        if text.get_visible() and text.get_text().strip():
            size = float(text.get_fontsize())
            if size < min_font_size:
                issues.append(
                    f"Text {text.get_text()!r} is {size:.2f} pt (< {min_font_size:.1f} pt)."
                )

    for line in fig.findobj(match=Line2D):
        if line.get_visible() and line.get_linestyle() not in {"None", "", " ", None}:
            width = float(line.get_linewidth())
            if width < min_line_width:
                issues.append(
                    f"A visible line is {width:.2f} pt (< {min_line_width:.1f} pt)."
                )

    return list(dict.fromkeys(issues))


def save_figure(
    fig: plt.Figure,
    output: str | Path,
    *,
    formats: Sequence[str] = ("pdf", "png"),
    dpi: int = 600,
    validate: bool = True,
) -> list[Path]:
    """
    Save a figure while preserving its exact physical canvas dimensions.

    PDF is recommended as the publication master for plots/line art. PNG is a
    convenience raster copy; use TIFF if a target journal explicitly requests it.
    """
    output = Path(output).expanduser()
    stem = output.with_suffix("") if output.suffix else output
    stem.parent.mkdir(parents=True, exist_ok=True)

    if validate:
        issues = validate_figure(fig)
        if issues:
            warnings.warn(
                "Publication check:\n- " + "\n- ".join(issues),
                UserWarning,
                stacklevel=2,
            )

    saved: list[Path] = []
    for fmt in formats:
        fmt = fmt.lower().lstrip(".")
        target = stem.with_suffix("." + fmt)
        kwargs: dict[str, Any] = {
            "facecolor": "white",
            "transparent": False,
            # Explicitly preserve the canvas. Never use bbox_inches='tight' here.
            "bbox_inches": None,
        }
        if fmt in {"png", "jpg", "jpeg", "tif", "tiff"}:
            kwargs["dpi"] = dpi
        fig.savefig(target, **kwargs)
        saved.append(target)

    return saved


# ---------------------------------------------------------------------------
# Generic XY plot
# ---------------------------------------------------------------------------

def plot_xy(
    data: str | Path | Curve | Mapping[str, Any] | Sequence[Any],
    *,
    x: str | int | None = None,
    y: str | int | None = None,
    label: str | None = None,
    sheet: str | int | None = 0,
    xlabel: str,
    ylabel: str,
    title: str | None = None,
    xscale: str = "linear",
    yscale: str = "linear",
    xlim: tuple[float | None, float | None] | None = None,
    ylim: tuple[float | None, float | None] | None = None,
    legend: bool = True,
    legend_loc: str = "best",
    marker: bool = True,
    markevery: int | float | None = None,
    open_markers: bool = False,
    column: str = "single",
    aspect: float = 0.72,
    journal: str = "materials",
    profile: str | None = None,
    venue: str | None = None,
    use_tex: bool = False,
    grid: bool = False,
    minor_ticks: bool = True,
    invalid: str = "warn",
    output: str | Path = "figure",
    formats: Sequence[str] = ("pdf", "png"),
    dpi: int = 600,
    show: bool = True,
) -> tuple[plt.Figure, plt.Axes]:
    """General publication-quality XY plot."""
    requested = profile if profile is not None else journal
    style_info = set_style(
        journal=requested,
        column=column,
        use_tex=use_tex,
        venue=venue,
    )
    profile_name = str(style_info["profile"])

    curves = _normalize_datasets(data, x=x, y=y, label=label, sheet=sheet)
    fig, ax = _new_axes(column=column, aspect=aspect, profile=profile_name)

    for i, curve in enumerate(curves):
        df = read_table(curve.path, sheet=curve.sheet)
        xv = _column(df, curve.x)
        yv = _column(df, curve.y)
        xv, yv = _clean_xy(
            xv,
            yv,
            xscale=xscale,
            yscale=yscale,
            invalid=invalid,
            context=f"{Path(curve.path).name}:{curve.y}",
        )

        kwargs: dict[str, Any] = {
            "label": curve.label,
            "linestyle": curve.linestyle or _DEFAULT_LINESTYLES[i % len(_DEFAULT_LINESTYLES)],
            "linewidth": curve.linewidth or mpl.rcParams["lines.linewidth"],
            "alpha": 1.0 if curve.alpha is None else curve.alpha,
        }
        if curve.color is not None:
            kwargs["color"] = curve.color

        if marker:
            kwargs["marker"] = curve.marker or _DEFAULT_MARKERS[i % len(_DEFAULT_MARKERS)]
            kwargs["markersize"] = curve.markersize or mpl.rcParams["lines.markersize"]
            kwargs["markeredgewidth"] = (
                curve.markeredgewidth if curve.markeredgewidth is not None else 1.0
            )
            if curve.markerfacecolor is not None:
                kwargs["markerfacecolor"] = curve.markerfacecolor
            elif open_markers:
                kwargs["markerfacecolor"] = "white"
            if markevery is not None:
                kwargs["markevery"] = markevery
        else:
            kwargs["marker"] = None

        ax.plot(xv, yv, **kwargs)

    _format_axes(
        ax,
        xlabel=xlabel,
        ylabel=ylabel,
        title=title,
        xlim=xlim,
        ylim=ylim,
        xscale=xscale,
        yscale=yscale,
        minor_ticks=minor_ticks,
        grid=grid,
    )

    if legend and any(c.label for c in curves):
        ax.legend(loc=legend_loc, frameon=False)

    save_figure(fig, output, formats=formats, dpi=dpi)

    if show:
        plt.show()

    return fig, ax


# ---------------------------------------------------------------------------
# Error-bar plot
# ---------------------------------------------------------------------------

def plot_errorbar(
    path: str | Path,
    *,
    x: str | int,
    y: str | int,
    yerr: str | int | None = None,
    xerr: str | int | None = None,
    sheet: str | int | None = 0,
    xlabel: str,
    ylabel: str,
    label: str | None = None,
    title: str | None = None,
    xlim: tuple[float | None, float | None] | None = None,
    ylim: tuple[float | None, float | None] | None = None,
    error_type: str | None = None,
    n: int | None = None,
    column: str = "single",
    aspect: float = 0.72,
    journal: str = "materials",
    profile: str | None = None,
    invalid: str = "warn",
    output: str | Path = "errorbar",
    formats: Sequence[str] = ("pdf", "png"),
    dpi: int = 600,
    show: bool = True,
) -> tuple[plt.Figure, plt.Axes]:
    requested = profile if profile is not None else journal
    info = set_style(journal=requested, column=column, use_tex=False)
    profile_name = str(info["profile"])

    df = read_table(path, sheet=sheet)
    xv = _column(df, x)
    yv = _column(df, y)

    arrays = [xv, yv]
    yerr_v = _column(df, yerr) if yerr is not None else None
    xerr_v = _column(df, xerr) if xerr is not None else None
    if yerr_v is not None:
        arrays.append(yerr_v)
    if xerr_v is not None:
        arrays.append(xerr_v)

    mask = np.logical_and.reduce([np.isfinite(a) for a in arrays])
    if yerr_v is not None:
        mask &= yerr_v >= 0
    if xerr_v is not None:
        mask &= xerr_v >= 0

    removed = int((~mask).sum())
    if removed:
        _handle_invalid(
            f"{Path(path).name}: removed {removed} invalid point(s) from error-bar data.",
            invalid,
        )

    xv = xv[mask]
    yv = yv[mask]
    yerr_v = yerr_v[mask] if yerr_v is not None else None
    xerr_v = xerr_v[mask] if xerr_v is not None else None
    if len(xv) == 0:
        raise ValueError("No valid error-bar data remain.")

    if (yerr is not None or xerr is not None) and error_type is None:
        warnings.warn(
            "Error bars are plotted but error_type is unspecified. Define their "
            "meaning (e.g. SD, SEM, 95% CI) in the figure caption/methods.",
            UserWarning,
            stacklevel=2,
        )

    fig, ax = _new_axes(column=column, aspect=aspect, profile=profile_name)

    ax.errorbar(
        xv,
        yv,
        xerr=xerr_v,
        yerr=yerr_v,
        label=label,
        marker="o",
        markeredgewidth=1.0,
        linestyle="-",
        linewidth=1.35,
        markersize=4.2,
        capsize=2.2,
        elinewidth=1.0,
        capthick=1.0,
    )

    _format_axes(
        ax,
        xlabel=xlabel,
        ylabel=ylabel,
        title=title,
        xlim=xlim,
        ylim=ylim,
        xscale="linear",
        yscale="linear",
        minor_ticks=True,
        grid=False,
    )

    if label:
        ax.legend(frameon=False)

    # Keep statistical semantics accessible to scripts without cluttering figure.
    fig._paperplot_error_metadata = {  # type: ignore[attr-defined]
        "error_type": error_type,
        "n": n,
    }

    save_figure(fig, output, formats=formats, dpi=dpi)
    if show:
        plt.show()
    return fig, ax


# ---------------------------------------------------------------------------
# OLED thin wrappers
# ---------------------------------------------------------------------------

def plot_oled_jv(
    data,
    *,
    x: str | int | None = None,
    y: str | int | None = None,
    label: str | None = None,
    xlabel: str = "Voltage (V)",
    ylabel: str = r"Current density (mA cm$^{-2}$)",
    log_y: bool = True,
    **kwargs,
):
    """OLED J-V plot. Log-y is the default; non-positive points trigger a warning."""
    return plot_xy(
        data,
        x=x,
        y=y,
        label=label,
        xlabel=xlabel,
        ylabel=ylabel,
        yscale="log" if log_y else "linear",
        **kwargs,
    )


def plot_eqe_l(
    data,
    *,
    x: str | int | None = None,
    y: str | int | None = None,
    label: str | None = None,
    xlabel: str = r"Luminance (cd m$^{-2}$)",
    ylabel: str = "EQE (%)",
    log_x: bool = True,
    **kwargs,
):
    """OLED EQE-L plot. Log-x is the default."""
    return plot_xy(
        data,
        x=x,
        y=y,
        label=label,
        xlabel=xlabel,
        ylabel=ylabel,
        xscale="log" if log_x else "linear",
        **kwargs,
    )


def plot_oled_spectrum(
    data,
    *,
    x: str | int | None = None,
    y: str | int | None = None,
    label: str | None = None,
    normalize: bool = False,
    xlim: tuple[float | None, float | None] | None = (350, 800),
    xlabel: str = "Wavelength (nm)",
    ylabel: str | None = None,
    **kwargs,
):
    """OLED EL/PL spectrum. ``normalize=True`` uses each curve's positive maximum."""
    curves = _normalize_datasets(
        data,
        x=x,
        y=y,
        label=label,
        sheet=kwargs.pop("sheet", 0),
    )

    if ylabel is None:
        ylabel = "Normalized intensity (a.u.)" if normalize else "Intensity (a.u.)"

    if not normalize:
        return plot_xy(curves, xlabel=xlabel, ylabel=ylabel, xlim=xlim, **kwargs)

    journal = kwargs.pop("journal", "materials")
    profile = kwargs.pop("profile", None)
    requested = profile if profile is not None else journal
    column = kwargs.pop("column", "single")
    aspect = kwargs.pop("aspect", 0.72)
    title = kwargs.pop("title", None)
    output = kwargs.pop("output", "spectrum")
    formats = kwargs.pop("formats", ("pdf", "png"))
    dpi = kwargs.pop("dpi", 600)
    show = kwargs.pop("show", True)
    legend = kwargs.pop("legend", True)
    legend_loc = kwargs.pop("legend_loc", "best")
    marker = kwargs.pop("marker", False)
    invalid = kwargs.pop("invalid", "warn")

    if kwargs:
        raise TypeError(f"Unexpected arguments: {sorted(kwargs)}")

    info = set_style(journal=requested, column=column, use_tex=False)
    profile_name = str(info["profile"])
    fig, ax = _new_axes(column=column, aspect=aspect, profile=profile_name)

    for i, curve in enumerate(curves):
        df = read_table(curve.path, sheet=curve.sheet)
        xv = _column(df, curve.x)
        yv = _column(df, curve.y)
        xv, yv = _clean_xy(
            xv,
            yv,
            invalid=invalid,
            context=f"{Path(curve.path).name}:{curve.y}",
        )

        max_y = float(np.nanmax(yv))
        if not np.isfinite(max_y) or max_y <= 0:
            raise ValueError(
                f"Cannot normalize spectrum with non-positive/invalid maximum: {curve.path}"
            )
        yv = yv / max_y

        plot_kwargs: dict[str, Any] = {
            "label": curve.label,
            "linestyle": curve.linestyle or _DEFAULT_LINESTYLES[i % len(_DEFAULT_LINESTYLES)],
            "linewidth": curve.linewidth or mpl.rcParams["lines.linewidth"],
        }
        if curve.color is not None:
            plot_kwargs["color"] = curve.color
        if marker:
            plot_kwargs["marker"] = curve.marker or _DEFAULT_MARKERS[i % len(_DEFAULT_MARKERS)]
            plot_kwargs["markersize"] = curve.markersize or mpl.rcParams["lines.markersize"]
            plot_kwargs["markeredgewidth"] = 1.0

        ax.plot(xv, yv, **plot_kwargs)

    _format_axes(
        ax,
        xlabel=xlabel,
        ylabel=ylabel,
        title=title,
        xlim=xlim,
        ylim=(0, None),
        xscale="linear",
        yscale="linear",
        minor_ticks=True,
        grid=False,
    )

    if legend and any(c.label for c in curves):
        ax.legend(loc=legend_loc, frameon=False)

    save_figure(fig, output, formats=formats, dpi=dpi)
    if show:
        plt.show()
    return fig, ax


# ---------------------------------------------------------------------------
# Linear fit helper
# ---------------------------------------------------------------------------

def _fit_transform(
    x: np.ndarray,
    y: np.ndarray,
    fit_space: str,
) -> tuple[np.ndarray, np.ndarray]:
    if fit_space == "linear":
        return x, y
    if fit_space == "log_y":
        if np.any(y <= 0):
            raise ValueError("fit_space='log_y' requires y > 0 in the fit range.")
        return x, np.log10(y)
    if fit_space == "log_x":
        if np.any(x <= 0):
            raise ValueError("fit_space='log_x' requires x > 0 in the fit range.")
        return np.log10(x), y
    if fit_space == "loglog":
        if np.any(x <= 0) or np.any(y <= 0):
            raise ValueError("fit_space='loglog' requires x > 0 and y > 0.")
        return np.log10(x), np.log10(y)
    raise ValueError("fit_space must be 'linear', 'log_y', 'log_x', or 'loglog'.")


def _fit_inverse_prediction(x: np.ndarray, slope: float, intercept: float, fit_space: str) -> np.ndarray:
    if fit_space == "linear":
        return slope * x + intercept
    if fit_space == "log_y":
        return 10.0 ** (slope * x + intercept)
    if fit_space == "log_x":
        if np.any(x <= 0):
            raise ValueError("Prediction range contains x <= 0 for fit_space='log_x'.")
        return slope * np.log10(x) + intercept
    if fit_space == "loglog":
        if np.any(x <= 0):
            raise ValueError("Prediction range contains x <= 0 for fit_space='loglog'.")
        return 10.0 ** (slope * np.log10(x) + intercept)
    raise AssertionError(fit_space)


def plot_linear_fit(
    path: str | Path,
    *,
    x: str | int,
    y: str | int,
    fit_range: tuple[float, float],
    extend_range: tuple[float, float] | None = None,
    fit_space: str = "linear",
    sheet: str | int | None = 0,
    xlabel: str,
    ylabel: str,
    data_label: str = "Data",
    fit_label: str = "Linear fit",
    xscale: str = "linear",
    yscale: str = "linear",
    column: str = "single",
    aspect: float = 0.72,
    journal: str = "materials",
    profile: str | None = None,
    invalid: str = "warn",
    output: str | Path = "fit",
    formats: Sequence[str] = ("pdf", "png"),
    dpi: int = 600,
    show: bool = True,
):
    """
    Plot raw data plus an explicitly defined least-squares fit.

    fit_space
    ---------
    linear : y = a*x + b
    log_y  : log10(y) = a*x + b
    log_x  : y = a*log10(x) + b
    loglog : log10(y) = a*log10(x) + b

    The returned slope/intercept refer to the selected fitting space.
    """
    requested = profile if profile is not None else journal
    info = set_style(journal=requested, column=column, use_tex=False)
    profile_name = str(info["profile"])

    df = read_table(path, sheet=sheet)
    xv = _column(df, x)
    yv = _column(df, y)
    xv, yv = _clean_xy(
        xv,
        yv,
        xscale=xscale,
        yscale=yscale,
        invalid=invalid,
        context=f"{Path(path).name}:{y}",
    )

    lo, hi = fit_range
    if hi <= lo:
        raise ValueError("fit_range must satisfy high > low.")
    mask = (xv >= lo) & (xv <= hi)
    n = int(mask.sum())
    if n < 2:
        raise ValueError("fit_range contains fewer than two valid points.")

    xfit_raw = xv[mask]
    yfit_raw = yv[mask]
    tx, ty = _fit_transform(xfit_raw, yfit_raw, fit_space)

    coeff, cov = np.polyfit(tx, ty, deg=1, cov=True) if n > 2 else (np.polyfit(tx, ty, deg=1), None)
    slope, intercept = map(float, coeff)

    pred_t = slope * tx + intercept
    ss_res = float(np.sum((ty - pred_t) ** 2))
    ss_tot = float(np.sum((ty - np.mean(ty)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0

    slope_stderr = None
    intercept_stderr = None
    if cov is not None and np.all(np.isfinite(cov)):
        slope_stderr = float(np.sqrt(cov[0, 0]))
        intercept_stderr = float(np.sqrt(cov[1, 1]))

    if extend_range is None:
        extend_range = fit_range
    elo, ehi = extend_range
    if ehi <= elo:
        raise ValueError("extend_range must satisfy high > low.")
    if fit_space in {"log_x", "loglog"} and elo <= 0:
        raise ValueError(f"fit_space={fit_space!r} requires extend_range x > 0.")

    xf = np.linspace(elo, ehi, 300)
    yf = _fit_inverse_prediction(xf, slope, intercept, fit_space)

    fig, ax = _new_axes(column=column, aspect=aspect, profile=profile_name)
    ax.plot(
        xv,
        yv,
        linestyle="none",
        marker="o",
        markersize=4.2,
        markeredgewidth=1.0,
        label=data_label,
    )
    ax.plot(xf, yf, "-", linewidth=1.35, label=fit_label)

    _format_axes(
        ax,
        xlabel=xlabel,
        ylabel=ylabel,
        title=None,
        xlim=None,
        ylim=None,
        xscale=xscale,
        yscale=yscale,
        minor_ticks=True,
        grid=False,
    )
    ax.legend(frameon=False)

    save_figure(fig, output, formats=formats, dpi=dpi)
    if show:
        plt.show()

    return fig, ax, {
        "slope": slope,
        "intercept": intercept,
        "slope_stderr": slope_stderr,
        "intercept_stderr": intercept_stderr,
        "r2": float(r2),
        "n": n,
        "fit_range": tuple(map(float, fit_range)),
        "extend_range": tuple(map(float, extend_range)),
        "fit_space": fit_space,
    }


__all__ = [
    "Curve",
    "PublicationProfile",
    "PROFILES",
    "set_style",
    "read_table",
    "add_panel_label",
    "validate_figure",
    "save_figure",
    "plot_xy",
    "plot_errorbar",
    "plot_oled_jv",
    "plot_eqe_l",
    "plot_oled_spectrum",
    "plot_linear_fit",
]
