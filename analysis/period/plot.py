"""구간별 '필요한 주기' 분포를 그린다. 인자: 자르기 전 csv, 자른 후 csv, 출력 png, 목표 주기(ns)"""
import csv, re, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, INK2, GRID, GRAY, BLUE, SURF = "#191919", "#666666", "#e4e4e4", "#b3b3b3", "#257de0", "#ffffff"
IO = 0.2                      # 입출력 지연은 주기의 20% (syn/constraint.sdc)
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10, "text.color": INK})

RULES = [                     # 도착점 이름 -> 구간
    (r"bank_mem\[", "Buffer write"),
    (r"\.rdata\[", "Buffer read"),
    (r"u_pe\.acc_out", "PE multiply + accumulate"),
    (r"u_pe\.", "PE operand forwarding"),
    (r"^u_(req|rsp)_seq", "Load counters"),
    (r"^u_[ab]feed", "Edge feeders"),
    (r"^sel_acc", "STORE 1: select result"),
    (r"^u_requant\.product", "STORE 2: multiply"),
    (r"^wr_data", "STORE out"),
    (r"^(sel|out)_", "STORE control"),
    (r"^(wr|rd|mem|done|busy|cmd|req|rsp)\w*(\[\d+\])?$", "Other outputs"),
]


def load(path, target):
    worst = {}
    for r in csv.DictReader(open(path, encoding="utf-8")):
        n = ("/" not in r["start"]) + ("/" not in r["end"])           # 포트이면 '/'가 없다
        need = (target * (1 - IO * n) - float(r["slack"])) / (1 - IO * n)
        ff = r["end"].rsplit("/", 1)[0]
        if need > worst.get(ff, (0,))[0]:
            worst[ff] = (need, r["start"])
    groups = {}
    for ff, (need, start) in worst.items():
        g = next((g for pat, g in RULES if re.search(pat, ff)), "Tile control")
        groups.setdefault(g, []).append((need, start, ff))
    return groups


BASE = ["Buffer write", "PE operand forwarding", "Edge feeders", "Load counters", "Tile control",
        "PE multiply + accumulate", "Buffer read"]


def draw(ax, groups, rows, title, bins, xmax):
    top = max(max(v)[0] for v in groups.values())
    for i, (key, label) in enumerate(rows):
        y0 = len(rows) - 1 - i
        v = np.array([x[0] for x in groups[key]])
        h, _ = np.histogram(v, bins)
        color = BLUE if key.startswith("STORE") else GRAY
        w = bins[1] - bins[0]
        ax.bar(bins[:-1] + w / 2, h / h.max() * 0.72, w * 0.86, bottom=y0, color=color, linewidth=0, zorder=3)
        ax.plot([0, xmax], [y0, y0], color=GRID, lw=0.8, zorder=1)
        ax.text(v.max() + 0.16, y0 + 0.08, f"{v.max():.1f}", color=INK, fontsize=9.5, zorder=4,
                fontweight="bold" if v.max() == top else "normal",
                bbox=dict(facecolor=SURF, edgecolor="none", pad=0.8))
        ax.text(-0.15, y0 + 0.30, label, ha="right", va="center", color=INK, fontsize=10)
        ax.text(-0.15, y0 + 0.02, f"{len(v):,} endpoint{'s' if len(v) > 1 else ''}", ha="right", va="center",
                color=INK2, fontsize=8)
    ax.axvline(top, color=INK2, lw=1.5, ls=(0, (4, 2.7)), zorder=2)
    ax.text(top, len(rows) + 0.02, f"Slowest path {top:.1f} ns = {1000 / top:.0f} MHz", ha="right" if top > xmax * .6 else "left",
            va="bottom", fontsize=10, color=INK)
    ax.set_title(title, loc="left", fontsize=11.5, fontweight="bold", color=INK, pad=20)
    ax.set_xlim(0, xmax); ax.set_ylim(-0.15, len(rows))
    ax.set_yticks([]); ax.xaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
    ax.tick_params(axis="x", colors=INK2, length=0)
    for s in ax.spines.values():
        s.set_visible(False)


def main():
    before, after, out, target = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
    note = sys.argv[5] if len(sys.argv) > 5 else ""
    b, a = load(before, target), load(after, target)
    rb = [(k, k) for k in BASE if k in b] + [("STORE out", "STORE: all steps in one cycle")]
    ra = [(k, k) for k in BASE if k in a] + [(k, l) for k, l in [
        ("STORE 1: select result", "STORE 1: select"), ("STORE 2: multiply", "STORE 2: multiply"),
        ("STORE out", "STORE 3: round, shift, clamp")] if k in a]
    xmax = np.ceil(max(max(v)[0] for g in (a, b) for v in g.values()) + 1.2)
    bins = np.arange(0, xmax + 0.2, 0.2)
    fig, axes = plt.subplots(2, 1, figsize=(9.2, 0.46 * (len(rb) + len(ra)) + 2.3), sharex=True, facecolor=SURF,
                             gridspec_kw={"height_ratios": [len(rb), len(ra)], "hspace": 0.24})
    draw(axes[0], b, rb, "Before: the whole STORE path in one cycle", bins, xmax)
    draw(axes[1], a, ra, "After: two register stages in the STORE path", bins, xmax)
    axes[1].set_xlabel("Clock period needed by each endpoint (ns)", color=INK2)
    fig.text(0.02, 0.008, note.replace("|", "\n"), fontsize=8, color=INK2, va="bottom", linespacing=1.4)
    fig.subplots_adjust(left=0.25, right=0.98, top=0.93, bottom=0.115)
    fig.savefig(out, dpi=160)
    for name, g in (("before", b), ("after", a)):
        print(name)
        for k, v in sorted(g.items(), key=lambda x: -max(x[1])[0]):
            m = max(v); q = np.percentile([x[0] for x in v], 50)
            print(f"  {k:26} n={len(v):6} median {q:5.2f} worst {m[0]:5.2f}  {m[1]} -> {m[2]}")


if __name__ == "__main__":
    main()
