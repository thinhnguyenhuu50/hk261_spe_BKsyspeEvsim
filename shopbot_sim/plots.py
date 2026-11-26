"""Figures of doc/validation_evaluation.md, drawn from results/*.csv.

Needs matplotlib (``python -m pip install matplotlib``); the simulator does
not. Labels are Vietnamese with decimal commas, as in the design report.
Simulated values are markers with 95% confidence intervals; analytic
(Jackson network) values are solid lines; thresholds are dashed.
"""
from __future__ import annotations

import math
import statistics
from pathlib import Path
from typing import Callable, Dict, List, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from . import analytic  # noqa: E402
from .config import DEADLINE_S2, DEADLINE_S3, ShopBotConfig  # noqa: E402
from .experiments import RESULTS_DIR, read_csv  # noqa: E402

FIG_DIR = Path(__file__).resolve().parents[1] / "doc" / "figures"

# Reference palette (light mode): surfaces, ink, two categorical slots, gray.
SURFACE, INK, INK2, MUTED = "#fcfcfb", "#0b0b0b", "#52514e", "#898781"
GRID, AXIS, CONTEXT = "#e1e0d9", "#c3c2b7", "#b4b2aa"
BLUE, ORANGE = "#2a78d6", "#eb6834"   # S2 (and the emphasised series), S3

FACTOR_LABELS = {"c_llm": "c_LLM", "c_read": "c_read", "lam": "λ", "q": "q", "p": "p"}


def vn(x: float, digits: int = 2) -> str:
    """Format a number with a decimal comma (Vietnamese convention)."""
    return f"{x:.{digits}f}".replace(".", ",")


def _comma_axis(ax, digits: int = 1, axis: str = "y") -> None:
    """Use decimal commas on an axis, dropping a trailing ',0'."""
    def fmt(value: float, _pos: int) -> str:
        text = vn(value, digits)
        return text[:-2] if text.endswith(",0") else text
    getattr(ax, f"{axis}axis").set_major_formatter(FuncFormatter(fmt))


def style() -> None:
    """Apply the quiet chart style: hairline grid, thin marks, muted chrome."""
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": AXIS, "axes.linewidth": 0.6,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "grid.linestyle": "-",
        "axes.axisbelow": True, "axes.labelcolor": INK2, "axes.titlecolor": INK,
        "axes.titlesize": 10.5, "axes.titlelocation": "left", "axes.titlepad": 8,
        "xtick.color": AXIS, "ytick.color": AXIS, "xtick.labelcolor": INK2,
        "ytick.labelcolor": INK2, "xtick.major.size": 3, "ytick.major.size": 0,
        "font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "DejaVu Sans", "Arial"],
        "font.size": 9, "legend.frameon": False, "legend.fontsize": 8.5,
        "legend.labelcolor": INK2, "lines.linewidth": 1.0, "lines.solid_capstyle": "round",
        "savefig.dpi": 160, "savefig.bbox": "tight", "savefig.pad_inches": 0.12,
    })


def sim_points(ax, xs, rows, metric: str, color: str, label: str = "Mô phỏng (TB ± 95% CI)"):
    """Draw simulated means with 95% CI error bars (2 px surface ring on markers)."""
    means = [r[f"{metric}_mean"] for r in rows]
    cis = [0.0 if math.isnan(r[f"{metric}_ci"]) else r[f"{metric}_ci"] for r in rows]
    ax.errorbar(xs, means, yerr=cis, fmt="o", ms=4.8, color=color, mec=SURFACE, mew=1.0,
                elinewidth=0.9, capsize=2.5, capthick=0.9, label=label, zorder=3)


def deadline(ax, value: float, text: str, where: str = "right") -> None:
    """Draw a dashed threshold line with its label at the ``where`` end."""
    ax.axhline(value, color=INK2, lw=0.8, ls=(0, (4, 3)), zorder=1)
    x, dx, ha = (1.0, -2, "right") if where == "right" else (0.0, 4, "left")
    ax.annotate(text, xy=(x, value), xycoords=("axes fraction", "data"),
                xytext=(dx, 3), textcoords="offset points", ha=ha, va="bottom",
                color=INK2, fontsize=8)


def rows_of(summary: List[Dict], experiment: str) -> List[Dict]:
    """Return the summary rows of one experiment, ordered by level."""
    return sorted((r for r in summary if r["experiment"] == experiment), key=lambda r: r["level"])


def curve(xs: Sequence[float], cfg_of: Callable[[float], ShopBotConfig], key: str) -> List[float]:
    """Return an analytic metric along ``xs`` (NaN where the network is unstable)."""
    out = []
    for x in xs:
        th = analytic.analyze(cfg_of(x))
        out.append(th[key] if th["stable"] else math.nan)
    return out


def save(fig, name: str) -> Path:
    """Write the figure to doc/figures/<name>.png and close it."""
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    path = FIG_DIR / f"{name}.png"
    fig.savefig(path)
    plt.close(fig)
    print("  wrote", path)
    return path


# -------------------------------------------------------------------- figures
def fig_e1(summary: List[Dict], base: ShopBotConfig) -> Path:
    """E1: response times of S2 and S3 against the number of LLM servers."""
    rows = rows_of(summary, "E1")
    xs = [r["level"] for r in rows]
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.1))
    cs = list(range(7, 13))
    for ax, metric, color, title, d, dtext in (
            (axes[0], "E_R_S2", BLUE, "E[R_S2] – câu hỏi không cần dữ liệu (s)", DEADLINE_S2, "D_S2 = 3 s"),
            (axes[1], "E_R_S3", ORANGE, "E[R_S3] – câu hỏi có đọc dữ liệu (s)", DEADLINE_S3, "D_S3 = 9 s")):
        ax.plot(cs, curve(cs, lambda c: base.replace(c_llm=int(c)), metric), color=color,
                label="Giải tích (mạng Jackson)", zorder=2)
        sim_points(ax, xs, rows, metric, color)
        deadline(ax, d, dtext)
        ax.set_title(title)
        ax.set_xlabel("Số server LLM c_LLM")
        ax.set_xticks(cs)
        ax.set_ylim(0, d * 1.3)
        _comma_axis(ax)
    axes[0].legend(loc="lower left")
    fig.tight_layout(w_pad=2.5)
    return save(fig, "fig_e1_c_llm")


def fig_e2_response(summary: List[Dict], base: ShopBotConfig) -> Path:
    """E2: E[R_S2], E[R_S3] and E[T_err] against the arrival rate lambda."""
    rows = rows_of(summary, "E2")
    xs = [r["level"] for r in rows]
    grid = [0.5 + 0.02 * i for i in range(305)]  # 0.5 .. 6.58 msg/s
    lam_max = analytic.lambda_max(base)

    def cfg_of(lam: float) -> ShopBotConfig:
        return base.replace(n_chat=1, lambda_chat=lam)

    fig, axes = plt.subplots(1, 3, figsize=(11.4, 3.2))
    panels = (
        (axes[0], "E_R_S2", BLUE, "E[R_S2] (s)", DEADLINE_S2, "D_S2 = 3 s", 10.5),
        (axes[1], "E_R_S3", ORANGE, "E[R_S3] (s)", DEADLINE_S3, "D_S3 = 9 s", 30.0),
    )
    for ax, metric, color, title, d, dtext, top in panels:
        ax.plot(grid, curve(grid, cfg_of, metric), color=color, label="Giải tích", zorder=2)
        sim_points(ax, xs, rows, metric, color)
        deadline(ax, d, dtext, where="left")
        ax.axvline(lam_max, color=MUTED, lw=0.8, zorder=1)
        ax.annotate(f"λ_max ≈ {vn(lam_max)}", xy=(lam_max, top * 0.93), xytext=(-4, 0),
                    textcoords="offset points", ha="right", color=INK2, fontsize=8)
        ax.set_ylim(0, top)
        ax.set_title(title)
    ax = axes[2]
    ax.plot(grid, curve(grid, cfg_of, "E_T_err"), color=INK2, label="Giải tích", zorder=2)
    sim_points(ax, xs, rows, "E_T_err", INK2)
    ax.set_title("E[T_err] – thời gian giữa hai lần báo lỗi (s)")
    ax.set_ylim(0, 200)
    for ax in axes:
        ax.set_xlabel("λ (tin/s); N_chat = 10·λ")
        ax.set_xlim(0, 7)
        _comma_axis(ax, axis="x")
        _comma_axis(ax)
    axes[0].legend(loc="upper left")
    fig.tight_layout(w_pad=2.0)
    return save(fig, "fig_e2_response")


def fig_e2_utilization(summary: List[Dict], base: ShopBotConfig) -> Path:
    """E2: utilisation of the four finite-server nodes; the LLM is emphasised."""
    rows = rows_of(summary, "E2")
    xs = [r["level"] for r in rows]
    grid = [0.05 * i for i in range(1, 135)]  # up to 6.7 msg/s
    fig, ax = plt.subplots(figsize=(6.6, 3.5))
    nodes = (("write", "Write Database"), ("read", "Read Database"),
             ("classifier", "Classifier"), ("llm", "LLM"))
    for node, label in nodes:
        color = BLUE if node == "llm" else CONTEXT
        unit = analytic.traffic(base.replace(n_chat=1, lambda_chat=1.0))[node]
        ys = [lam * unit * base.mean_service(node) / base.servers(node) for lam in grid]
        ax.plot(grid, ys, color=color, lw=1.0 if node == "llm" else 0.9, zorder=2)
        sim_points(ax, xs, rows, f"{node}_U", color,
                   label="Mô phỏng (TB ± 95% CI)" if node == "llm" else None)
        ax.annotate(label, xy=(grid[-1], ys[-1]), xytext=(5, -9 if node == "llm" else 0),
                    textcoords="offset points", va="center",
                    color=INK if node == "llm" else INK2, fontsize=8.5)
    ax.axhline(1.0, color=INK2, lw=0.8, ls=(0, (4, 3)), zorder=1)
    ax.annotate("U = 1: bão hòa", xy=(0.02, 1.0), xycoords=("axes fraction", "data"),
                xytext=(0, 3), textcoords="offset points", color=INK2, fontsize=8)
    limit = analytic.stability_limit(base)["llm"]
    ax.axvline(limit, color=MUTED, lw=0.8, zorder=1)
    ax.annotate(f"LLM bão hòa\nkhi λ = {vn(limit)}", xy=(limit, 0.55), xytext=(-4, 0),
                textcoords="offset points", ha="right", color=INK2, fontsize=8)
    ax.plot([], [], color=INK2, label="Giải tích")
    ax.set_title("Mức sử dụng U_i theo λ – LLM là nút thắt cổ chai")
    ax.set_xlabel("λ (tin/s); N_chat = 10·λ")
    ax.set_ylabel("U_i")
    ax.set_xlim(0, 8.2)
    ax.set_ylim(0, 1.12)
    _comma_axis(ax, axis="x")
    _comma_axis(ax)
    ax.legend(loc="upper left", bbox_to_anchor=(0.0, 0.86))
    fig.tight_layout()
    return save(fig, "fig_e2_utilization")


def fig_sensitivity(summary: List[Dict], base: ShopBotConfig) -> Path:
    """E3-E5: response times against q, p and c_read (shared y axis)."""
    fig, axes = plt.subplots(1, 3, figsize=(11.0, 3.3), sharey=True)
    specs = (
        ("E3", "q", "Tỉ lệ câu hỏi q", [0.05 + 0.005 * i for i in range(61)],
         lambda x: base.replace(q=x)),
        ("E4", "p", "Xác suất cần đọc dữ liệu p", [0.1 + 0.0025 * i for i in range(209)],
         lambda x: base.replace(p=x)),
        ("E5", "c_read", "Số lượt đọc đồng thời c_read", [1, 2, 3, 4],
         lambda x: base.replace(c_read=int(x))),
    )
    for ax, (exp, factor, xlabel, grid, cfg_of) in zip(axes, specs):
        rows = rows_of(summary, exp)
        xs = [r["level"] for r in rows]
        for metric, color, name in (("E_R_S2", BLUE, "S2"), ("E_R_S3", ORANGE, "S3")):
            ax.plot(grid, curve(grid, cfg_of, metric), color=color, zorder=2,
                    label=f"E[R_{name}] giải tích")
            sim_points(ax, xs, rows, metric, color, label=f"E[R_{name}] mô phỏng")
        ax.axhline(DEADLINE_S2, color=INK2, lw=0.8, ls=(0, (4, 3)), zorder=1)
        ax.axhline(DEADLINE_S3, color=INK2, lw=0.8, ls=(0, (4, 3)), zorder=1)
        ax.set_xlabel(xlabel)
        ax.set_xticks(xs)
        _comma_axis(ax, digits=1 if factor == "q" else (1 if factor == "p" else 0), axis="x")
        _comma_axis(ax)
        ax.set_title(f"{exp}: thay đổi {FACTOR_LABELS[factor]}")
    for value, text in ((DEADLINE_S2, "D_S2 = 3 s"), (DEADLINE_S3, "D_S3 = 9 s")):
        axes[-1].annotate(text, xy=(1.0, value), xycoords=("axes fraction", "data"),
                          xytext=(-2, 3), textcoords="offset points", ha="right",
                          color=INK2, fontsize=8)
    axes[0].set_ylabel("Thời gian phản hồi trung bình (s)")
    axes[0].set_ylim(0, 18.5)
    axes[0].legend(loc="upper left", ncols=1)
    fig.tight_layout(w_pad=1.5)
    return save(fig, "fig_sensitivity")


def fig_factorial(effects: List[Dict]) -> Path:
    """E6: share of the variation explained by each effect (ranked bars)."""
    responses = (("E_R_S2", "E[R_S2]"), ("E_R_S3", "E[R_S3]"), ("llm_U", "U_LLM"))
    fig, axes = plt.subplots(1, 3, figsize=(11.2, 3.3))
    for ax, (response, title) in zip(axes, responses):
        rows = [r for r in effects if r["response"] == response and r["effect"] != "I"]
        error = next(r for r in rows if r["effect"] == "error")
        terms = sorted((r for r in rows if r["effect"] != "error"), key=lambda r: -r["share"])
        top, rest = terms[:5], terms[5:]
        labels = ["×".join(FACTOR_LABELS[f] for f in str(r["factors"]).split(":")) for r in top]
        shares = [100 * r["share"] for r in top]
        labels += ["Các hiệu ứng khác", "Sai số (lặp lại)"]
        shares += [100 * sum(r["share"] for r in rest), 100 * error["share"]]
        colors = [BLUE] * len(top) + [CONTEXT, CONTEXT]
        ypos = list(range(len(labels)))[::-1]
        ax.barh(ypos, shares, height=0.42, color=colors, zorder=2)
        for y, s in zip(ypos, shares):
            ax.annotate(f"{vn(s, 1)}%", xy=(s, y), xytext=(3, 0), textcoords="offset points",
                        va="center", color=INK2, fontsize=8)
        ax.set_yticks(ypos, labels)
        ax.tick_params(axis="y", length=0)
        ax.set_xlim(0, max(shares) * 1.25)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("% biến thiên được giải thích")
        ax.set_title(f"{title}")
        _comma_axis(ax, digits=0, axis="x")
    fig.tight_layout(w_pad=2.0)
    return save(fig, "fig_factorial")


def fig_warmup(warm: List[Dict], base: ShopBotConfig) -> Path:
    """Warm-up study: mean jobs at the LLM over time, starting from an empty system."""
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.0))
    for ax, lam in zip(axes, (5.0, 6.5)):
        rows = sorted((r for r in warm if r["lam"] == lam), key=lambda r: r["t"])
        ts = [r["t"] for r in rows]
        ys = [r["jobs_at_llm"] for r in rows]
        k = 10  # 100 s moving average of the mean across replications
        smooth = [statistics.fmean(ys[max(0, i - k + 1):i + 1]) for i in range(len(ys))]
        ax.plot(ts, smooth, color=BLUE, zorder=2)
        level = analytic.analyze(base.with_lambda(lam))["nodes"]["llm"]["E_n"]
        ax.axhline(level, color=INK2, lw=0.8, ls=(0, (4, 3)), zorder=1)
        ax.annotate(f"đường đứt: E[n_LLM] giải tích = {vn(level, 1)}", xy=(0.98, 0.06),
                    xycoords="axes fraction", ha="right", color=INK2, fontsize=8)
        ax.axvline(base.warmup, color=MUTED, lw=0.8, zorder=1)
        ax.annotate("hết warm-up\n(1000 s)", xy=(base.warmup, level * 0.2), xytext=(4, 0),
                    textcoords="offset points", color=INK2, fontsize=8)
        rho = analytic.analyze(base.with_lambda(lam))["nodes"]["llm"]["U"]
        ax.set_title(f"λ = {vn(lam, 1)} tin/s (U_LLM = {vn(rho)})")
        ax.set_xlabel("Thời gian mô phỏng t (s)")
        ax.set_ylim(0, level * 1.35)
        _comma_axis(ax)
    axes[0].set_ylabel("Số câu hỏi ở LLM (TB 10 lần lặp)")
    fig.tight_layout(w_pad=2.0)
    return save(fig, "fig_warmup")


def fig_parity(summary: List[Dict]) -> Path:
    """Validation: simulated against analytic E[R_S2] and E[R_S3], every configuration."""
    seen, rows = set(), []
    for r in summary:
        key = (r["lam"], r["c_llm"], r["c_read"], r["q"], r["p"])
        if key not in seen:
            seen.add(key)
            rows.append(r)
    fig, ax = plt.subplots(figsize=(4.6, 4.2))
    worst = 0.0
    for metric, color, label in (("E_R_S2", BLUE, "E[R_S2]"), ("E_R_S3", ORANGE, "E[R_S3]")):
        th = [r[f"{metric}_th"] for r in rows]
        sim_points(ax, th, rows, metric, color, label=label)
        worst = max(worst, max(abs(r[f"{metric}_mean"] / r[f"{metric}_th"] - 1) for r in rows))
    ax.plot([2, 30], [2, 30], color=INK2, lw=0.8, zorder=1, label="mô phỏng = giải tích")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ticks = [2, 3, 5, 10, 20, 30]
    ax.set_xticks(ticks, [str(t) for t in ticks])
    ax.set_yticks(ticks, [str(t) for t in ticks])
    ax.minorticks_off()
    ax.set_xlim(2, 32)
    ax.set_ylim(2, 32)
    ax.set_xlabel("Giá trị giải tích (s)")
    ax.set_ylabel("Giá trị mô phỏng (s)")
    ax.set_title(f"{len(rows)} cấu hình E1–E5; sai số lớn nhất {vn(100 * worst, 1)}%")
    ax.legend(loc="upper left")
    fig.tight_layout()
    return save(fig, "fig_validation_parity")


def make_all(results_dir: Path = RESULTS_DIR) -> List[Path]:
    """Draw every figure from the CSV files written by ``experiments``."""
    style()
    base = ShopBotConfig()
    summary = read_csv(Path(results_dir) / "summary.csv")
    effects = read_csv(Path(results_dir) / "factorial_effects.csv")
    warm = read_csv(Path(results_dir) / "warmup.csv")
    return [fig_e1(summary, base), fig_e2_response(summary, base),
            fig_e2_utilization(summary, base), fig_sensitivity(summary, base),
            fig_factorial(effects), fig_warmup(warm, base), fig_parity(summary)]
