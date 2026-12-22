"""Shared report styling for offline calibration and cascade charts."""

NAVY = "#102C46"
TEAL = "#087E83"
BLUE = "#3759AF"
WARM = "#BD5929"
MUTED = "#4E6578"
GRID = "#DCE5EB"

STYLE = {
    "font.family": "DejaVu Sans", "font.size": 11,
    "text.color": NAVY, "axes.labelcolor": NAVY, "axes.labelpad": 7,
    "axes.titlecolor": NAVY, "axes.titleweight": "bold", "axes.titlesize": 12,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#B1C4D1",
    "axes.axisbelow": True, "xtick.color": MUTED, "ytick.color": MUTED,
    "xtick.labelsize": 10, "ytick.labelsize": 10,
    "xtick.major.size": 0, "ytick.major.size": 0, "legend.frameon": False,
    "grid.color": GRID, "grid.linewidth": .7, "pdf.fonttype": 42,
    "savefig.facecolor": "white", "figure.facecolor": "white",
}


def sheet(plt, report, title, height):
    fig = plt.figure(figsize=(10.5, height))
    fig.text(.05, 1 - .22 / height, title, fontsize=18, weight="bold", va="top")
    detail = f'{report["n"]:,} claims    /    {report["companies"]:,} companies'
    if report.get('method'):
        detail = f'{report["method"]}    /    {detail}'
    fig.text(.05, 1 - .61 / height, detail, color=MUTED, fontsize=10.5, va="top")
    if report["purpose"] == "DEBUG_ONLY":
        fig.text(.95, 1 - .30 / height, "Synthetic data • pipeline check only",
                 color=WARM, weight="bold", fontsize=10, va="top", ha="right",
                 bbox=dict(boxstyle="round,pad=.44", fc="#FFF1E8", ec="none"))
    return fig


def interval(ax, x, ci, color, *, transform=None):
    # 直接画分位数端点。点估计可能不落在百分位区间内。
    if ci is not None:
        transform = transform or ax.transData
        ax.plot([x, x], ci, marker="_", markersize=6, lw=1.4, color=color,
                alpha=.68, transform=transform, zorder=2)


def export(fig, plt, out, stem, report, note):
    height = fig.get_figheight()
    draws = report["bootstrap"]["draws"]
    caption = (f"Vertical bars show 95% company bootstrap intervals where estimable "
               f"({draws:,} draws).")
    fig.text(.05, .49 / height, note, fontsize=10, color=NAVY, va="center")
    fig.text(.05, .24 / height, caption, fontsize=10, color=MUTED, va="center")
    try:
        fig.savefig(out / f"{stem}.png", dpi=300)
        fig.savefig(out / f"{stem}.pdf", metadata={"CreationDate": None, "ModDate": None})
    finally:
        plt.close(fig)
