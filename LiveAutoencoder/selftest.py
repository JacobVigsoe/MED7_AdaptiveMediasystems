"""
selftest.py - quick checks that the pieces work. Run:  python selftest.py
Checks: the line parser, the scaling, plasticity and shocks, save/load, and that the same seed gives
the same results. Uses made-up data and saves nothing in models/.
"""

import math
import socket
import struct
import tempfile
import time
from pathlib import Path

import numpy as np
import torch

torch.set_num_threads(1)

import model as M
from control import ControlInput, osc_message
from features import parse_line, scale
from online import LiveLearner, plasticity_to_lr, LR_MIN, LR_MAX

ok = 0


def check(cond, what):
    global ok
    if not cond:
        raise AssertionError(what)
    ok += 1
    print(f"  ok  {what}")


print("parser")
check(parse_line("ml -41.3 12 23.4 81 19.5 0.62\n") == ("ml", [-41.3, 12, 23.4, 81, 19.5, 0.62]), "good ml line")
check(parse_line("max 7 -38.2 12 0.234 81") == ("max", [7, -38.2, 12, 0.234, 81]), "good max line")
check(parse_line("td 7 -38.2 12 0.234") == ("td", [7, -38.2, 12, 0.234]), "good td line")
for junk in ["ph 2 1 0 0 1 0", "bd 1 0 3 4", "# hello", "", "garbage text", "l -41.3 12 23.4 81 19.5 0.62"]:
    check(parse_line(junk) is None, f"ignored: {junk!r}")
for bad in ["ml -41.3 12 23.4 81 19.5", "ml -41.3 12 x 81 19.5 0.62", "ml nan 12 23.4 81 19.5 0.62",
            "ml -41.3 12 23.4 81 19.5 0.62 7", "td 7 -38.2 12"]:
    check(parse_line(bad)[1] is None, f"counted as bad: {bad!r}")
check(parse_line("ml -41.3 12 23.4 8ml -40 1 2 3 4 5")[1] is None, "two lines glued together = bad")

print("scaling")
s, c = scale([-60, 0, 0, 5000, 0, 0])
check(np.allclose(s, [0, 0, 0, 1, 0, 0]) and not c, "quiet room -> 0 0 0 1 0 0, not clipped")
s, c = scale([-30, 50, 50, 5 * math.sqrt(1000), 25, 0.5])
check(np.allclose(s, 0.5, atol=1e-6) and not c, "middle of every range -> 0.5 (gap on the log axis)")
s, c = scale([5, 150, 50, 1, 80, 0.5])
check(c and s[0] == 1 and s[1] == 1 and s[3] == 0 and s[4] == 1, "out of range -> clipped to 0/1 and counted")

print("plasticity and shock")
check(plasticity_to_lr(0) == 0 and math.isclose(plasticity_to_lr(0.5), math.sqrt(LR_MIN * LR_MAX))
      and math.isclose(plasticity_to_lr(1), LR_MAX),
      f"plasticity 0 / 0.5 / 1 -> learning rate 0 / {math.sqrt(LR_MIN * LR_MAX):g} / {LR_MAX:g}")
L = LiveLearner(seed=1, save=False)
rows = np.random.default_rng(0).random((200, 6), dtype=np.float32)
for r in rows:
    L.step(r, 0)
L.set_plasticity(0)
w = [p.detach().clone() for p in L.model.parameters()]
for r in rows[:50]:
    L.step(r, 0)
check(all(torch.equal(a, b) for a, b in zip(w, L.model.parameters())), "plasticity 0 freezes the weights")
L.set_plasticity(0.5)

PORT = 17431
ctl = ControlInput(L, PORT)
tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
w = [p.detach().clone() for p in L.model.parameters()]
tx.sendto(osc_message("/shock", 0.7), ("127.0.0.1", PORT))
tx.sendto(osc_message("/shock", 0.9), ("127.0.0.1", PORT))              # inside the 2 s guard
time.sleep(0.05)
check(ctl.poll() is not None and L.n_shocks == 1 and ctl.n_shocks_ignored == 1, "one shock applied, the second ignored")
check(not all(torch.equal(a, b) for a, b in zip(w, L.model.parameters())), "the shock changed the weights")
w = [p.detach().clone() for p in L.model.parameters()]
check(ctl.poll() is None and all(torch.equal(a, b) for a, b in zip(w, L.model.parameters())),
      "no message -> nothing happens")
tx.sendto(b"/plasticity\0,i\0\0" + struct.pack(">i", 1), ("127.0.0.1", PORT))   # an int, like Max sends a typed 1
tx.sendto(osc_message("/shok", 0.5), ("127.0.0.1", PORT))
time.sleep(0.05)
ctl.poll()
check(L.plasticity == 1.0 and ctl.n_bad == 1, "int /plasticity 1 works; unknown address counted")
ctl.close()

print("shock = soft reset")
old = [p.detach().clone() for p in L.params]
rng_state = torch.get_rng_state()
L.shock(0.5)
torch.set_rng_state(rng_state)
fresh = M.Autoencoder()                                  # the same "fresh random model" the shock used
check(all(torch.allclose(p, 0.5 * o + 0.5 * q) for p, o, q in zip(L.params, old, fresh.parameters())),
      "shock 0.5 = exactly halfway between the current weights and a fresh random model")
rng_state = torch.get_rng_state()
L.shock(1.0)
torch.set_rng_state(rng_state)
fresh = M.Autoencoder()
check(all(torch.allclose(p, q) for p, q in zip(L.params, fresh.parameters())), "shock 1.0 = a completely fresh random model")
check(L.shock(0) is False, "shock 0 does nothing")

print("save and load")
with tempfile.TemporaryDirectory() as tmp:
    L2 = LiveLearner(seed=3, runs_dir=tmp)
    for r in rows:
        L2.step(r, 0)
    L2.close()
    final = L2.run_dir / "final.pt"
    check(final.exists() and (L2.run_dir / "meta.json").exists(), "run folder has meta.json and final.pt")
    L3 = LiveLearner(seed=9, load_path=final, save=False)
    with torch.no_grad():
        x = torch.from_numpy(rows[:5])
        check(torch.allclose(L2.model(x)[1], L3.model(x)[1]), "--load gives the same x, y, z for the same input")
    data = torch.load(final, weights_only=True)
    data["model"]["latent_dim"] = 2
    bad = Path(tmp) / "bad.pt"
    torch.save(data, bad)
    try:
        M.load(bad)
        check(False, "mismatching model refused")
    except ValueError:
        check(True, "a saved model with a different setup is refused")

print("same seed = same run")
outs = []
for _ in range(2):
    L = LiveLearner(seed=42, save=False)
    outs.append([L.step(r, 0)["latent"] for r in rows])
check(outs[0] == outs[1], "same seed and same data give identical x, y, z")
L = LiveLearner(seed=43, save=False)
check([L.step(r, 0)["latent"] for r in rows] != outs[0], "another seed gives another random start")

print("loss_rel")
# learnable data: 6 values driven by one hidden number (like a room that is more or less busy)
t = np.random.default_rng(5).random((3000, 1), dtype=np.float32)
easy = np.clip(np.hstack([t, t ** 2, 0.5 * t, 1 - t, t * 0.8, 0.2 + 0.5 * t]), 0, 1).astype(np.float32)
rels = []
for seed in (1, 2):
    L = LiveLearner(seed=seed, save=False)
    L.set_plasticity(1.0)
    out = [L.step(r, 0) for r in easy]
    rels.append(out)
    first_ref = 63 + 50                      # learning starts at row 64; the reference is ready after 50 steps
    check(all(o["loss_rel"] == 1.0 for o in out[:first_ref]), f"seed {seed}: loss_rel is exactly 1.0 until the reference is known")
    check(abs(out[first_ref]["loss_rel"] - 1.0) < 0.05, f"seed {seed}: no jump when the reference is set")
    check(out[-1]["loss_rel"] < 1.0, f"seed {seed}: loss_rel falls below 1.0 as it learns")
    ref = L.loss_ref
    L.shock(1.0)
    after = [L.step(r, 0)["loss_rel"] for r in easy[:60]]
    check(L.loss_ref == ref and max(after) > out[-1]["loss_rel"], f"seed {seed}: a shock raises loss_rel, the reference stays")
check(rels[0][0]["loss"] != rels[1][0]["loss"] and rels[0][0]["loss_rel"] == rels[1][0]["loss_rel"] == 1.0,
      "different random starts: different raw loss, but loss_rel starts at 1.0 for both")

print(f"\nall {ok} checks passed")
