#!/usr/bin/env python3
"""Makes the tables and figures in results/ from results/raw/ (run run_tests.py first) and the live recordings."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW, FIG, TAB = HERE / "results" / "raw", HERE / "results" / "figures", HERE / "results" / "tables"
FIG.mkdir(exist_ok=True); TAB.mkdir(exist_ok=True)
HZ, MIN = 50, 3000
SEEDS = sorted({int(p.stem.split("seed")[1]) for p in RAW.glob("session1_seed*.npz")})
SESS = {"session1": "Session 1 (RF only)", "session2": "Session 2 (with Max and TouchDesigner)"}
BLUE, ORANGE, AQUA, VIOLET, GREY = "#257de0", "#f47230", "#00b894", "#6a4ce2", "#52514e"
plt.rcParams.update({"font.size": 8.5, "axes.edgecolor": "#c3c2b7", "axes.linewidth": .6,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 9, "axes.titlelocation": "left",
    "axes.labelcolor": GREY, "xtick.color": GREY, "ytick.color": GREY, "svg.fonttype": "none",
    "legend.frameon": False, "axes.grid": True, "grid.color": "#ecebe4", "grid.linewidth": .5})

def save(fig, name):
    fig.savefig(FIG / f"{name}.png", dpi=250, facecolor="white")
    fig.savefig(FIG / f"{name}.svg", facecolor="white")
    plt.close(fig)

def seeds(s):
    return [np.load(RAW / f"{s}_seed{i}.npz") for i in SEEDS]

# ---------- Table ----------
rows = [("Autoencoder, full (ours)", "full"), ("Frozen after 1 min", "frozen_1min"),
        ("Frozen after 2 min", "frozen_2min"), ("Frozen after 5 min", "frozen_5min"),
        ("No replay buffer", "no_buffer"), ("VAE", "vae"),
        ("PCA, refitted every second", "pca_online"), ("PCA, fitted on first 2 min", "pca_frozen")]
out = []
for label, key in rows:
    r = {"Model": label}
    for s, short in (("session1", "S1"), ("session2", "S2")):
        if key.startswith("pca"):
            d = np.load(RAW / f"{s}_pca.npz")
            r[f"{short} new data"] = f"{1000 * np.nanmean(d[key + '/err'][5 * MIN:]):.2f}"
            r[f"{short} all heard"] = f"{1000 * float(d[key + '/heard']):.2f}"
        else:
            ds = seeds(s)
            a = 1000 * np.array([np.nanmean(d[key + "/err"][5 * MIN:]) for d in ds])
            b = 1000 * np.array([float(d[key + "/heard"]) for d in ds])
            sd = lambda v: v.std(ddof=1) if len(v) > 1 else 0
            r[f"{short} new data"] = f"{a.mean():.2f} ± {sd(a):.2f}"
            r[f"{short} all heard"] = f"{b.mean():.2f} ± {sd(b):.2f}"
    out.append(r)
t = pd.DataFrame(out)
t.to_csv(TAB / "ablation.csv", index=False)
cols = list(t.columns)
md = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)] + ["| " + " | ".join(v) + " |" for v in t.values]
(TAB / "ablation.md").write_text("Reconstruction error, MSE x 10^-3, lower is better. Mean ± SD over %d seeds (PCA is deterministic).\n\n" % len(SEEDS) + "\n".join(md) + "\n")
typ = ["#figure(", "  table(", "    columns: 5,", "    align: (left, right, right, right, right),",
       "    table.header([*Model*], [*S1 new data*], [*S1 all heard*], [*S2 new data*], [*S2 all heard*]),"]
typ += ["    " + " ".join(f"[{c}]," for c in v) for v in t.values]
typ += ["  ),", "  caption: [Reconstruction error (MSE $times 10^(-3)$, lower is better), mean $plus.minus$ SD over %d seeds. PCA is deterministic. _New data_: error on each incoming sample before the model learns from it. _All heard_: error on all samples received so far. Both from minute 5 to the end of the session.]," % len(SEEDS), ") <tab-ablation>"]
(TAB / "ablation.typ").write_text("\n".join(typ) + "\n")

# ---------- Fig 1: adaptation, live recording ----------
d = pd.read_csv(HERE / "data" / "session1_rf_only_live.csv")
sec = d.groupby(d.time_s.astype(int))[["row_error", "loss_rel", "x", "y", "z"]].mean()
m = sec.index / 60
fig, ax = plt.subplots(3, 1, figsize=(7.2, 5.6), sharex=True, layout="constrained", height_ratios=[1, 1, 1.25])
ax[0].plot(m, sec.row_error, color=BLUE, lw=1); ax[0].set_yscale("log"); ax[0].set_ylabel("MSE (log)")
ax[0].set_title("(a) Reconstruction error on each new sample (row_error)")
ax[1].plot(m, sec.loss_rel, color=BLUE, lw=1.1); ax[1].set_ylabel("loss_rel"); ax[1].set_ylim(0)
ax[1].set_title("(b) Relative training loss, as sent to Max and TouchDesigner (loss_rel)")
for c, col in zip("xyz", (BLUE, ORANGE, AQUA)):
    ax[2].plot(m, sec[c], color=col, lw=1, label=c)
ax[2].set_ylim(-1, 1.35); ax[2].set_yticks([-1, 0, 1]); ax[2].legend(ncol=3, loc="upper right")
ax[2].set_ylabel("Latent position"); ax[2].set_xlabel("Time (min)")
ax[2].set_title("(c) Latent trajectories (x, y, z), 1 s means")
save(fig, "fig1_adaptation")

# ---------- Fig 2: ablation over time ----------
fig, axes = plt.subplots(1, 2, figsize=(10, 3.7), sharey=True, layout="constrained")
B = 15 * HZ
def binned(e):
    n = len(e) // B
    return e[:n * B].reshape(n, B).mean(1)
for ax_, s in zip(axes, SESS):
    ds, p = seeds(s), np.load(RAW / f"{s}_pca.npz")
    lines = [("full", "Autoencoder, full", BLUE, "-", 1.8), ("frozen_2min", "Frozen after 2 min", ORANGE, "-", 1.2),
             ("no_buffer", "No replay buffer", AQUA, "-", 1.2), ("vae", "VAE", VIOLET, "-", 1.2)]
    for key, label, col, ls, lw in lines:
        v = np.median([binned(x[key + "/err"]) for x in ds], 0)
        ax_.plot((np.arange(len(v)) + .5) * B / MIN, v, color=col, ls=ls, lw=lw, label=label)
    v = binned(p["pca_online/err"])
    ax_.plot((np.arange(len(v)) + .5) * B / MIN, v, color=GREY, ls=(0, (4, 2)), lw=1, label="PCA, refitted every second")
    ax_.axvline(2, color="#898781", lw=.6, ls=":"); ax_.axvspan(5, len(ds[0]["full/err"]) / MIN, color="#f3f2ec", zorder=0)
    ax_.text(5.1, .98, "evaluation window", transform=ax_.get_xaxis_transform(), va="top", color=GREY, fontsize=7.5)
    ax_.text(2.1, .98, "freeze", transform=ax_.get_xaxis_transform(), va="top", color=GREY, fontsize=7.5)
    ax_.set_yscale("log"); ax_.set_xlabel("Time (min)"); ax_.set_title(SESS[s])
axes[0].set_ylabel("Error on new samples (MSE, log)")
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="outside lower center", ncol=5, fontsize=8)
save(fig, "fig2_ablation")

# ---------- Fig 3: shock x plasticity ----------
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True, layout="constrained")
cond = [("p0", "Shock, Plasticity 0 (frozen)", "#86b6ef", "-"), ("p0.5", "Shock, Plasticity 0.5", BLUE, "-"),
        ("p1", "Shock, Plasticity 1", "#0d366b", "-"), ("no_shock", "No shock, Plasticity 0.5", GREY, (0, (4, 2)))]
for ax_, s in zip(axes, SESS):
    ds = seeds(s)
    for key, label, col, ls in cond:
        v = np.stack([x["shock/" + key][1:] for x in ds])
        tt = np.arange(v.shape[1]) / 60
        ax_.plot(tt, np.median(v, 0), color=col, ls=ls, lw=1.4, label=label)
        ax_.fill_between(tt, np.quantile(v, .25, 0), np.quantile(v, .75, 0), color=col, alpha=.13, lw=0)
    ax_.set_yscale("log"); ax_.set_xlabel("Minutes after Shock"); ax_.set_title(SESS[s])
axes[0].set_ylabel("Error on pre-Shock data (MSE, log)")
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="outside lower center", ncol=4, fontsize=8)
save(fig, "fig3_shock_plasticity")

# ---------- Fig 4: live closed loop ----------
d = pd.read_csv(HERE / "data" / "session2_max_td_live.csv")
g = d.groupby(d.time_s.astype(int))[["row_error", "plasticity"]].mean()
m = g.index / 60
sh = d.time_s[d.shocks.diff() > 0] / 60
fig, ax = plt.subplots(2, 1, figsize=(7.2, 3.9), sharex=True, layout="constrained", height_ratios=[1.6, 1])
ax[0].plot(m, g.row_error, color=BLUE, lw=1); ax[0].set_yscale("log"); ax[0].set_ylabel("MSE (log)")
ax[0].set_title("(a) Reconstruction error on each new sample; dashed lines = Shock")
ax[1].plot(m, g.plasticity, color=BLUE, lw=1); ax[1].set_ylim(-.05, 1.05); ax[1].set_ylabel("Plasticity"); ax[1].set_xlabel("Time (min)")
ax[1].set_title("(b) Plasticity received live from Max")
for a_ in ax:
    for x_ in sh: a_.axvline(x_, color="#898781", lw=.6, ls=(0, (3, 3)), zorder=0)
save(fig, "fig4_closed_loop")

# ---------- Shock numbers ----------
rr = []
for s in SESS:
    ds = seeds(s)
    for key, label, *_ in cond:
        v = np.stack([x["shock/" + key] for x in ds])
        rr.append({"Session": SESS[s], "Condition": label, "Before": f"{1000 * np.median(v[:, 0]):.1f}",
                   "Right after": f"{1000 * np.median(v[:, 1]):.1f}", "After 1 min": f"{1000 * np.median(v[:, 61]):.1f}",
                   "After 2 min": f"{1000 * np.median(v[:, 121]):.1f}", "End (~5 min)": f"{1000 * np.median(v[:, -1]):.1f}"})
q = pd.DataFrame(rr)
q.to_csv(TAB / "shock_plasticity.csv", index=False)
c2 = list(q.columns)
(TAB / "shock_plasticity.md").write_text("Error on the data from before the shock, MSE x 10^-3, median of %d seeds.\n\n" % len(SEEDS) +
    "\n".join(["| " + " | ".join(c2) + " |", "|" + "---|" * len(c2)] + ["| " + " | ".join(map(str, v)) + " |" for v in q.values]) + "\n")
print("tables and figures written to", HERE / "results")
