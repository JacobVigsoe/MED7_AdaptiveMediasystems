#!/usr/bin/env python3
"""
Offline ablation + baselines for the live autoencoder.

Replays a recorded session row by row (50 Hz) through:
  full         your LiveLearner from ../online.py, unchanged (10 min replay buffer, plasticity 0.5)
  frozen_Nmin  the same run, weights locked after N = 1, 2, 5 minutes
  no_buffer    your LiveLearner, but each learning step uses only the newest 64 rows (1.28 s)
  vae          same layer sizes as your AE, variational, same buffer / batch / learning rate
  pca_online   PCA (3 components), refitted every second on the same buffer
  pca_frozen   PCA (3 components), fitted once on the first 2 minutes

Two errors are measured (MSE on the 6 features scaled 0..1, lower = better):
  new_data     error on each incoming row BEFORE the model learns from it, averaged over minute 5 -> end
               (from minute 5, so that every frozen variant is frozen for the whole window)
  all_heard    error on everything heard so far, measured at every full minute from minute 5 -> end

It also runs the Shock test: at minute 5 the full model gets the same shock (strength 0.6), and then
continues on the same data with plasticity locked at 0, 0.5 and 1.

Usage (from this folder):
  python run_tests.py                  everything: 2 sessions x 10 seeds (about 30-60 min)
  python run_tests.py --seeds 2        quicker check
Then:  python make_figures.py
"""
import argparse, copy, os, sys
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))          # your online.py, model.py, features.py

import numpy as np
import pandas as pd
import torch
from torch import nn

import model as M
from features import ML_FIELDS, scale
from online import LiveLearner, BATCH, BUFFER_ROWS, GRAD_CLIP, plasticity_to_lr

SESSIONS = {"session1": "session1_rf_only_50hz.csv", "session2": "session2_max_td_50hz.csv"}
HZ = 50
MIN = 60 * HZ
EVAL_FROM = 5 * MIN
FREEZE_MIN = (1, 2, 5)
SHOCK_AT = 5 * MIN
SHOCK_STRENGTH = 0.6
PLASTICITIES = (0.0, 0.5, 1.0)


def load_rows(name):
    d = pd.read_csv(HERE / "data" / SESSIONS[name], usecols=["ml_" + f for f in ML_FIELDS])
    raw = d[["ml_" + f for f in ML_FIELDS]].to_numpy()
    return np.stack([scale(r)[0] for r in raw]).astype(np.float32)


class NoBufferLearner(LiveLearner):
    """Identical to LiveLearner, except a learning step only sees the newest BATCH rows."""
    def _learn_step(self):
        real = self.rng
        newest = (self.next_row - 1 - np.arange(BATCH)) % BUFFER_ROWS
        class Pick:
            def integers(self, *a, **k): return newest
        self.rng = Pick()
        try:
            return super()._learn_step()
        finally:
            self.rng = real


class VAE(nn.Module):
    def __init__(self):
        super().__init__()
        self.enc = nn.Sequential(nn.Linear(6, 16), nn.LeakyReLU(), nn.Linear(16, 6))
        self.dec = nn.Sequential(nn.Linear(3, 16), nn.LeakyReLU(), nn.Linear(16, 6))

    def forward(self, x, sample=False):
        mu, logvar = self.enc(x).chunk(2, dim=1)
        mu, logvar = torch.tanh(mu), logvar.clamp(-10, 4)
        z = mu + torch.randn_like(mu) * (0.5 * logvar).exp() if sample else mu
        return self.dec(z), mu, logvar


BETA = 1e-3   # weight of the KL term


def model_errors(model, x):
    with torch.no_grad():
        recon = model(torch.from_numpy(x))[0].numpy()
    return ((recon - x) ** 2).mean(1)


def minute_marks(n):
    return [m * MIN for m in range(5, n // MIN + 1)]


def run_ae(cls, X, seed, keep=()):
    """Stream X through a LiveLearner. keep = row counts at which to keep a copy of the learner."""
    L = cls(seed=seed, save=False)
    err = np.empty(len(X), np.float32)
    marks, heard, kept = minute_marks(len(X)), [], {}
    for i, row in enumerate(X):
        err[i] = model_errors(L.model, row[None])[0]        # before learning from this row
        L.step(row, 0.0)
        n = i + 1
        if n in keep:
            kept[n] = copy.deepcopy(L)
        if n in marks:
            heard.append(model_errors(L.model, X[:n]).mean())
    return err, float(np.mean(heard)), kept


def run_vae(X, seed):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    net = VAE()
    opt = torch.optim.Adam(net.parameters(), lr=plasticity_to_lr(0.5))
    err = np.empty(len(X), np.float32)
    marks, heard = minute_marks(len(X)), []
    for i, row in enumerate(X):
        err[i] = model_errors(net, row[None])[0]
        n = i + 1
        if n >= BATCH:
            have = min(n, BUFFER_ROWS)
            idx = rng.integers(n - have, n, size=BATCH)
            b = torch.from_numpy(X[idx])
            recon, mu, logvar = net(b, sample=True)
            kl = -0.5 * (1 + logvar - mu ** 2 - logvar.exp()).sum(1).mean()
            loss = nn.functional.mse_loss(recon, b) + BETA * kl
            opt.zero_grad(); loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), GRAD_CLIP)
            opt.step()
        if n in marks:
            heard.append(model_errors(net, X[:n]).mean())
    return err, float(np.mean(heard))


def pca_fit(x):
    mu = x.mean(0, dtype=np.float64)
    _, v = np.linalg.eigh(np.cov((x - mu).T))
    return mu, v[:, -3:]


def pca_errors(fit, x):
    mu, v = fit
    c = x - mu
    return ((c @ v @ v.T - c) ** 2).mean(1)


def run_pca(X, freeze_at=None):
    err = np.full(len(X), np.nan, np.float32)
    marks, heard, fit = minute_marks(len(X)), [], None
    for start in range(0, len(X), HZ):
        end = min(start + HZ, len(X))
        if fit is not None:
            err[start:end] = pca_errors(fit, X[start:end])
        if end >= BATCH:
            if freeze_at is None:
                fit = pca_fit(X[max(0, end - BUFFER_ROWS):end])
            elif end == freeze_at:
                fit = pca_fit(X[:end])
        if end in marks:
            heard.append(pca_errors(fit, X[:end]).mean())
    return err, float(np.mean(heard))


def shock_test(state, X, seed):
    probe = X[:SHOCK_AT:10]              # fixed test set: what it had heard before the shock
    out = {}
    conditions = [("no_shock", 0.5, False)] + [(f"p{p:g}", p, True) for p in PLASTICITIES]
    for name, p, do_shock in conditions:
        L = copy.deepcopy(state)
        curve = [model_errors(L.model, probe).mean()]
        if do_shock:
            torch.manual_seed(seed + 1000)          # the same shock in all three conditions
            L.shock(SHOCK_STRENGTH)
        L.set_plasticity(p)
        curve.append(model_errors(L.model, probe).mean())
        for j, row in enumerate(X[SHOCK_AT:], 1):
            L.step(row, 0.0)
            if j % HZ == 0:
                curve.append(model_errors(L.model, probe).mean())
        out[name] = np.array(curve, np.float32)     # [before, right after, then once per second]
    return out


def one(job):
    session, seed, out_dir = job
    torch.set_num_threads(1)
    X = load_rows(session)
    res = {}
    keep = {m * MIN for m in FREEZE_MIN}
    err, heard, kept = run_ae(LiveLearner, X, seed, keep)
    res["full/err"], res["full/heard"] = err, heard
    marks = minute_marks(len(X))
    for m in FREEZE_MIN:
        k, net = m * MIN, kept[m * MIN].model
        e = err.copy()
        e[k:] = model_errors(net, X[k:])
        res[f"frozen_{m}min/err"] = e
        res[f"frozen_{m}min/heard"] = float(np.mean([model_errors(net, X[:n]).mean() for n in marks]))
    res["no_buffer/err"], res["no_buffer/heard"], _ = run_ae(NoBufferLearner, X, seed)
    res["vae/err"], res["vae/heard"] = run_vae(X, seed)
    for name, c in shock_test(kept[SHOCK_AT], X, seed).items():
        res[f"shock/{name}"] = c
    np.savez_compressed(Path(out_dir) / f"{session}_seed{seed}.npz", **res)
    print(f"done: {session} seed {seed}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2)))
    a = ap.parse_args()
    out = HERE / "results" / "raw"
    out.mkdir(parents=True, exist_ok=True)
    for s in SESSIONS:
        X = load_rows(s)
        d = {}
        d["pca_online/err"], d["pca_online/heard"] = run_pca(X)
        d["pca_frozen/err"], d["pca_frozen/heard"] = run_pca(X, freeze_at=2 * MIN)
        np.savez_compressed(out / f"{s}_pca.npz", **d)
    jobs = [(s, seed, str(out)) for seed in range(a.seeds) for s in SESSIONS
            if not (out / f"{s}_seed{seed}.npz").exists()]
    with Pool(a.jobs) as pool:
        for _ in pool.imap_unordered(one, jobs):
            pass
    print("all done")
