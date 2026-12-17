"""
online.py - the model learns the room live, starting from nothing every run.

How it works, per ml line (every 20 ms):
  1. OUTPUT   the 6 scaled values go through the network -> x, y, z (with the weights as they are now)
  2. REMEMBER the row is added to the replay buffer: the last 10 minutes of rows
  3. LEARN    one small learning step on 64 random rows from the WHOLE buffer, so the model keeps
              revisiting older moments too, not only the newest ones
Shocks and plasticity come from outside (Max and TouchDesigner, see control.py).

The loss = how wrong the model's rebuilds are on the rows it learns from (the same number as
"train" when training a model offline), averaged over the last second of learning steps.
What is sent out is loss_rel = loss / the loss of the first learning second. So it always starts
at 1.0, whatever the room or the random start, and falls toward 0 as the model learns:
1.0 = as wrong as at the start, 0.1 = 10x better. A shock makes it jump up (even above 1).
The starting reference is measured once per run and never changes (a shock doesn't reset it).
"""

import copy
import json
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
from torch import nn

import model as M
from features import WINDOW_MS

# ---------------------------------------------------------------------------
# Learning settings
# ---------------------------------------------------------------------------
BUFFER_S = 600             # the replay buffer remembers the last 10 minutes
BUFFER_ROWS = BUFFER_S * 1000 // WINDOW_MS    # = 30,000 rows
LEARN_EVERY = 1            # learn after every line (every 20 ms)
STEPS_PER_UPDATE = 1       # learning steps each time
BATCH = 64                 # rows per learning step, picked at random from the buffer
GRAD_CLIP = 1.0            # safety: limit how big one nudge can be
LOSS_AVG_STEPS = 50        # the loss = average of the last 50 learning steps (= 1 s)

# Plasticity (from Max) -> learning rate. 0 = frozen, 0.5 = 1e-6, 1 = 1e-4. Each step up multiplies it.
LR_MIN = 1e-5
LR_MAX = 1e-4
START_PLASTICITY = 0.5     # used until Max sends a value

# Shock (from TouchDesigner), strength 0..1: a "soft reset". The weights are blended toward a brand-new
# random model: 0 = nothing, 0.5 = halfway back to a fresh start, 1 = a completely fresh random model.
# It can never be worse than a fresh model, so the model can always learn again.

SNAPSHOT_EVERY_S = 300     # save the weights every 5 minutes (and at the end)

HERE = Path(__file__).resolve().parent
RUNS_DIR = HERE / "models" / "runs"


def plasticity_to_lr(p):
    p = min(1.0, max(0.0, float(p)))
    return 0.0 if p == 0 else LR_MIN * (LR_MAX / LR_MIN) ** p


class LiveLearner:
    def __init__(self, seed=None, load_path=None, runs_dir=RUNS_DIR, save=True):
        # A new random seed every run (unless one is given), so every run starts from a different random model
        self.seed = int(seed) if seed is not None else int(time.time_ns() % 2**31)
        torch.manual_seed(self.seed)
        self.rng = np.random.default_rng(self.seed)

        # Start from random weights, or from a saved run if --load was given
        self.load_path = str(load_path) if load_path else None
        self.model = M.load(load_path) if load_path else M.Autoencoder()
        self.params = list(self.model.parameters())     # kept as a list: faster than asking the model every step
        self.plasticity = START_PLASTICITY
        self.optimizer = self._new_optimizer(plasticity_to_lr(START_PLASTICITY))
        self.loss_fn = nn.MSELoss()

        # Replay buffer: a ring of the last BUFFER_ROWS scaled rows
        self.buffer = np.zeros((BUFFER_ROWS, M.N_FEATURES), dtype=np.float32)
        self.n_rows = 0            # rows stored so far (max BUFFER_ROWS)
        self.next_row = 0          # where the next row goes

        self.recent_losses = deque(maxlen=LOSS_AVG_STEPS)
        self.loss_ref = None       # the loss of the first learning second: loss_rel = loss / loss_ref
        self.n_lines = 0
        self.n_learn_steps = 0
        self.n_skipped_steps = 0
        self.n_shocks = 0

        # Where this run is saved
        self.started = datetime.now()
        self.run_dir = None
        if save:
            self.run_dir = Path(runs_dir) / self.started.strftime("%Y-%m-%d_%H%M%S")
            self.run_dir.mkdir(parents=True, exist_ok=True)
            (self.run_dir / "meta.json").write_text(json.dumps(self.meta(), indent=2))
        self.last_snapshot_s = 0.0

        self._warm_up()

    def _new_optimizer(self, lr):
        # foreach=True updates all weights in one go: noticeably faster for a network this small
        return torch.optim.Adam(self.params, lr=lr, foreach=True)

    def meta(self):
        return {
            **M.describe(),
            "seed": self.seed,
            "loaded_from": self.load_path,
            "started": self.started.isoformat(timespec="seconds"),
            "settings": {
                "BUFFER_S": BUFFER_S, "LEARN_EVERY": LEARN_EVERY, "STEPS_PER_UPDATE": STEPS_PER_UPDATE,
                "BATCH": BATCH, "LR_MIN": LR_MIN, "LR_MAX": LR_MAX, "START_PLASTICITY": START_PLASTICITY,
                "SHOCK": "blend toward a fresh random model", "GRAD_CLIP": GRAD_CLIP, "WINDOW_MS": WINDOW_MS,
            },
        }

    def _warm_up(self):
        """PyTorch is slow the very first time (~0.5-1 s). Do that now on a throwaway copy, not live."""
        scratch = copy.deepcopy(self.model)
        opt = torch.optim.Adam(scratch.parameters(), lr=1e-4)
        x = torch.zeros(BATCH, M.N_FEATURES)
        with torch.no_grad():
            self.model(x[:1])
        recon, _ = scratch(x)
        self.loss_fn(recon, x).backward()
        torch.nn.utils.clip_grad_norm_(scratch.parameters(), GRAD_CLIP)
        opt.step()

    # ------------------------------------------------------------------
    def step(self, row, now_s):
        """
        One ml line. row = the 6 values scaled 0..1. now_s = seconds since the run started
        (used for snapshot timing). Returns {"latent": [x, y, z], "loss": l, "learned": bool}.
        """
        x = torch.from_numpy(row.reshape(1, -1))

        # 1) output, with the weights as they are now
        with torch.no_grad():
            recon, z = self.model(x)
            row_error = self.loss_fn(recon, x).item()

        # 2) remember the row
        self.buffer[self.next_row] = row
        self.next_row = (self.next_row + 1) % BUFFER_ROWS
        self.n_rows = min(self.n_rows + 1, BUFFER_ROWS)
        self.n_lines += 1

        # 3) learn (once the buffer has enough rows for one batch)
        learned = False
        if self.n_rows >= BATCH and self.n_lines % LEARN_EVERY == 0:
            for _ in range(STEPS_PER_UPDATE):
                learned = self._learn_step() or learned

        # snapshots now and then (documentation only, never loaded automatically)
        if self.run_dir and now_s - self.last_snapshot_s >= SNAPSHOT_EVERY_S:
            self.last_snapshot_s = now_s
            self.save(f"snapshot_{int(now_s):06d}s.pt")

        # Until the first learning step there is no training loss yet: use this row's error instead
        loss = float(np.mean(self.recent_losses)) if self.recent_losses else row_error
        # loss_rel: 1.0 until the reference is known, then loss / reference
        loss_rel = loss / self.loss_ref if self.loss_ref else 1.0
        return {"latent": z[0].tolist(), "loss": loss, "loss_rel": loss_rel, "learned": learned,
                "row_error": row_error}

    def _learn_step(self):
        """One Adam step on BATCH random rows from the whole buffer. Returns True if applied."""
        if self.optimizer.param_groups[0]["lr"] == 0:
            return False                                  # plasticity 0 = frozen
        idx = self.rng.integers(0, self.n_rows, size=BATCH)
        batch = torch.from_numpy(self.buffer[idx])

        recon, _ = self.model(batch)
        loss = self.loss_fn(recon, batch)
        if not torch.isfinite(loss):
            return self._skip(f"loss is {loss.item()}")
        self.optimizer.zero_grad()
        loss.backward()
        grad_norm = torch.nn.utils.clip_grad_norm_(self.params, GRAD_CLIP, foreach=True)
        if not torch.isfinite(grad_norm):
            self.optimizer.zero_grad()
            return self._skip("gradient is NaN/inf")

        backup = [p.detach().clone() for p in self.params]   # so a bad step can be undone
        self.optimizer.step()
        if not self._weights_ok():
            self._restore(backup)
            return self._skip("weights became NaN/inf (step undone)")

        self.recent_losses.append(loss.item())
        self.n_learn_steps += 1
        if self.loss_ref is None and len(self.recent_losses) == LOSS_AVG_STEPS:
            # the first full second of learning: this is "1.0" for the rest of the run
            self.loss_ref = max(float(np.mean(self.recent_losses)), 1e-12)
        return True

    def _skip(self, why):
        self.n_skipped_steps += 1
        print(f"[model] WARNING: skipped a learning step: {why}")
        return False

    def _weights_ok(self):
        return bool(torch.isfinite(torch.cat([p.detach().reshape(-1) for p in self.params])).all())

    def _restore(self, backup):
        with torch.no_grad():
            for p, b in zip(self.params, backup):
                p.copy_(b)

    # ------------------------------------------------------------------
    def set_plasticity(self, p):
        """How fast the model learns, 0..1 (from Max). Used from the next learning step on."""
        self.plasticity = min(1.0, max(0.0, float(p)))
        for g in self.optimizer.param_groups:
            g["lr"] = plasticity_to_lr(self.plasticity)

    def shock(self, s):
        """
        A soft reset (from TouchDesigner). s = strength 0..1, 0 = nothing.
        Every weight becomes  (1 - s) x its current value  +  s x the same weight in a brand-new random model,
        so s = 1 is a completely fresh start. The memory (replay buffer) is kept, so the model then
        relearns the room from what it remembers. Returns True if a shock was applied.
        """
        s = min(1.0, max(0.0, float(s)))
        if s == 0:
            return False
        backup = [p.detach().clone() for p in self.params]
        fresh = M.Autoencoder()                          # new random weights, made the same way as at the start
        with torch.no_grad():
            for p, q in zip(self.params, fresh.parameters()):
                p.mul_(1 - s).add_(s * q)
        if not self._weights_ok():
            self._restore(backup)
            print("[model] WARNING: shock made weights NaN/inf (undone)")
            return False
        # Forget Adam's memory of earlier steps, so healing starts fresh. Keep the current learning rate.
        self.optimizer = self._new_optimizer(self.optimizer.param_groups[0]["lr"])
        self.n_shocks += 1
        return True

    # ------------------------------------------------------------------
    def save(self, name):
        path = self.run_dir / name
        M.save(self.model, path, extra={"seed": self.seed, "lines": self.n_lines, "shocks": self.n_shocks,
                                        "loss_ref": self.loss_ref})
        return path

    def close(self):
        """Call when the program stops: saves final.pt."""
        if self.run_dir:
            path = self.save("final.pt")
            print(f"[model] saved {path}")
