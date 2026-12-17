"""
make_test_data.py - writes a MADE-UP recording for testing rf_hub.py without the board.

The values are invented to look roughly like a room: quiet, idle phones (a few short bursts),
data transfer (many long bursts) and voice calls (very regular bursts every 20 ms). It is NOT real data:
numbers measured with it (timing, learning speed, healing) must be checked again on a real recording.

    python make_test_data.py                          # 10 minutes -> data/synthetic_test.csv
    python make_test_data.py --minutes 30 --out data/synthetic_30min.csv
Then:  python rf_hub.py --replay data/synthetic_test.csv --realtime
"""

import argparse
import csv
from pathlib import Path

import numpy as np

from features import ML_FIELDS, MAX_FIELDS, TD_FIELDS, WINDOW_MS

# Typical values per state: level_1s_dbm, bursts_1s, duty_1s_pct, gap_1s_ms, blen_1s_ms, regular_1s
STATES = {
    "quiet":  [-60.0, 0.0, 0.0, 5000.0, 0.0, 0.0],
    "idle":   [-50.0, 2.0, 1.5, 600.0, 3.0, 0.1],
    "data":   [-28.0, 35.0, 55.0, 28.0, 16.0, 0.25],
    "voice":  [-38.0, 50.0, 18.0, 20.0, 3.6, 0.9],
}
WEIGHTS = {"quiet": 0.45, "idle": 0.25, "data": 0.18, "voice": 0.12}   # how often each state comes up
SMOOTH = 0.05     # the board's values are 1-second sliding windows, so they glide; this mimics that


def generate(minutes, seed):
    rng = np.random.default_rng(seed)
    n = int(minutes * 60 * 1000 / WINDOW_MS)
    names = list(STATES)
    cur = np.array(STATES["quiet"])
    rows, state, left = [], "quiet", 0
    for i in range(n):
        if left <= 0:                                   # pick the next state and how long it lasts
            state = rng.choice(names, p=[WEIGHTS[k] for k in names])
            left = int(rng.uniform(10, 90) * 1000 / WINDOW_MS)
        left -= 1
        target = np.array(STATES[state])
        noise = np.array([0.0, 0.15, 0.1, 0.05, 0.1, 0.05]) * target * rng.standard_normal(6)
        noise[0] = 1.5 * rng.standard_normal()           # level: a few dB of wobble
        cur = cur + SMOOTH * (target + noise - cur)
        level, bursts, duty, gap, blen, reg = cur
        if state == "quiet":
            level = -60.0 + abs(rng.normal(0, 0.3))
        level = max(-60.0, level)                        # the board never reports below -60 (= nothing)
        ml = [level, round(max(0, bursts)), max(0, duty), min(5000, max(1, gap)), max(0, blen),
              min(1, max(0, reg)) if bursts >= 3 else 0.0]
        level_mv = 2 + max(0, (ml[0] + 60) * 0.5) + abs(rng.normal(0, 1))
        mx = [level_mv, ml[0] + rng.normal(0, 2), ml[1], ml[2] / 100, ml[3]]
        td = mx[:4]
        rows.append((i * WINDOW_MS / 1000, ml, mx, td))
    return rows


def main():
    ap = argparse.ArgumentParser(description="Write a made-up recording for testing.")
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "data" / "synthetic_test.csv")
    args = ap.parse_args()
    rows = generate(args.minutes, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_s"] + ML_FIELDS + ["max_" + k for k in MAX_FIELDS] + ["td_" + k for k in TD_FIELDS])
        for t, ml, mx, td in rows:
            # same number formats as the board (rf_structs.h)
            w.writerow([f"{t:.3f}", f"{ml[0]:.1f}", f"{ml[1]:d}" if isinstance(ml[1], int) else f"{ml[1]:.0f}",
                        f"{ml[2]:.1f}", f"{ml[3]:.0f}", f"{ml[4]:.1f}", f"{ml[5]:.2f}",
                        f"{mx[0]:.0f}", f"{mx[1]:.1f}", f"{mx[2]:.0f}", f"{mx[3]:.3f}", f"{mx[4]:.0f}",
                        f"{td[0]:.0f}", f"{td[1]:.1f}", f"{td[2]:.0f}", f"{td[3]:.3f}"])
    print(f"Wrote {len(rows)} lines ({args.minutes} min, MADE-UP data) to {args.out}")


if __name__ == "__main__":
    main()
