#!/usr/bin/env python3
"""
rf_hub.py - one USB port for everything: reads the board, passes its data on to Max and TouchDesigner,
and runs the live autoencoder, which learns the room from nothing every run.

    board (USB) -> rf_hub.py -> OSC -> Max            (port 9000)
                             -> OSC -> TouchDesigner  (port 9001)
                             <- OSC <- Max / TouchDesigner on port 7401 (/plasticity, /shock)

Sent every 20 ms (each line the moment it arrives from the board):
  Max  (9000)  /rf/max  <level_mv> <level_dbm> <bursts_1s> <duty_1s> <gap_ms>    raw, one message, 5 floats
               /rf/ae/latent <x> <y> <z>                                          the model's position, -1..1
               /rf/ae/loss_rel <l>                                                how wrong it still is, 1.0 at the start
  TD   (9001)  /rf/td/level_mv  /rf/td/level_dbm  /rf/td/bursts_1s  /rf/td/duty_1s   raw, one float each
               /rf/ae/latent0  /rf/ae/latent1  /rf/ae/latent2                     x, y, z, one float each
               /rf/ae/loss_rel
Control in (7401):  /plasticity p (Max, 0..1)   /shock s (TouchDesigner, 0..1). Nothing happens until one arrives.

Run:   python rf_hub.py --list                       (shows the serial ports)
       python rf_hub.py --port COM5                  (Windows)    python rf_hub.py --port /dev/ttyACM0  (Linux)
       python rf_hub.py --replay test.csv --realtime (test without the board)
Each run is saved in models/runs/<date_time>/. Start from a saved run with --load models/runs/<run>/final.pt
Only one program can open the board's port: close the test page / Serial Monitor first.
"""

import argparse
import csv
import sys
import time

from features import MAX_FIELDS, TD_FIELDS, ML_FIELDS, MAX_LINE_BYTES, WINDOW_MS, parse_line, scale

MAX_PORT = 9000
TD_PORT = 9001
BAUD = 921600
BACKLOG_BYTES = 6000      # more than ~1 s of the board's text waiting = we fell behind: skip it and catch up
STATUS_EVERY_S = 1.0


class Stats:
    """Counters, shared between the reader and the main loop."""
    def __init__(self):
        self.ml = 0               # good ml lines
        self.bad = 0              # broken max/td/ml lines, or junk longer than MAX_LINE_BYTES
        self.dropped = 0          # times we fell behind and skipped the waiting text
        self.clipped = 0          # ml lines with a value outside its 0..1 scaling range


# ---------------------------------------------------------------------------
# Reading: the board over USB serial, or a recording (CSV)
# ---------------------------------------------------------------------------
def lines_from_serial(port, baud, stats):
    import serial                              # pyserial
    while True:
        try:
            with serial.Serial(port, baud, timeout=1) as s:
                print(f"# reading {port}")
                s.reset_input_buffer()
                while True:
                    if s.in_waiting > BACKLOG_BYTES:       # we fell behind (e.g. the computer stalled)
                        s.reset_input_buffer()
                        stats.dropped += 1
                        print(f"# WARNING: fell behind, skipped the waiting data ({stats.dropped} times so far)")
                    raw = s.readline()
                    if raw:
                        yield raw.decode("ascii", "ignore")
        except serial.SerialException as e:      # wrong port, port busy, or board unplugged: wait and try again
            print(f"# {port}: {e}\n#   Only one program can open the port (close the test page / Serial Monitor)."
                  f" Retrying in 1 s.")
            time.sleep(1)


def lines_from_file(path, realtime, loop):
    """A CSV saved with --csv: time, the 6 ml values, then max (5) and td (4) if present."""
    t0, i = time.perf_counter(), 0
    while True:
        with open(path) as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                vals = row[1:]
                if len(vals) >= 15:              # same order as the board: max, td, ml
                    yield "max " + " ".join(vals[6:11]) + "\n"
                    yield "td " + " ".join(vals[11:15]) + "\n"
                yield "ml " + " ".join(vals[:6]) + "\n"
                i += 1
                if realtime:                     # keep to the 20 ms rhythm without drifting
                    delay = t0 + i * WINDOW_MS / 1000 - time.perf_counter()
                    if delay > 0:
                        time.sleep(delay)
        if not loop:
            return
        print("# recording finished - starting over (the model keeps what it learned)")


# ---------------------------------------------------------------------------
def main(args):
    import torch
    torch.set_num_threads(1)                     # fastest for this tiny network
    from control import OscOut, ControlInput
    from online import LiveLearner

    stats = Stats()
    to_max = OscOut(args.host, args.max_port)
    to_td = OscOut(args.host, args.td_port)
    try:
        learner = LiveLearner(seed=args.seed, load_path=args.load, save=not args.no_save)
    except ValueError as e:
        sys.exit(f"ERROR: {e}")
    control = None
    if args.control_port:
        try:
            control = ControlInput(learner, args.control_port)
        except OSError as e:
            sys.exit(f"ERROR: cannot open control port {args.control_port}: {e}")

    print(f"Model: 6 -> 16 -> 3 -> 16 -> 6, {'loaded from ' + args.load if args.load else 'random start'}, "
          f"seed {learner.seed}")
    print(f"Run folder: {learner.run_dir or '(not saved: --no-save)'}")
    print(f"OSC out: Max {args.host}:{args.max_port}, TouchDesigner {args.host}:{args.td_port}"
          + (f"   control in: UDP {args.control_port}" if control else "   (control input off)"))

    src = (lines_from_file(args.replay, args.realtime, args.loop) if args.replay
           else lines_from_serial(args.port, args.baud, stats))
    writer = fh = None
    if args.csv:
        fh = open(args.csv, "w", newline="")
        writer = csv.writer(fh)
        writer.writerow(["time_s"] + ML_FIELDS + ["max_" + f for f in MAX_FIELDS] + ["td_" + f for f in TD_FIELDS]
                        + ["x", "y", "z", "loss_rel", "row_error", "plasticity", "shocks"])
    log_fh = open(learner.run_dir / "log.csv", "w", newline="") if learner.run_dir else None
    log = csv.writer(log_fh) if log_fh else None
    if log:
        log.writerow(["run_s", "ml_lines", "bad", "dropped", "clipped", "loss_rel", "loss_raw", "plasticity", "shocks",
                      "buffer_rows"])

    t0 = time.perf_counter()
    last_max, last_td = [""] * len(MAX_FIELDS), [""] * len(TD_FIELDS)
    # per-second window for the status line and log.csv
    t_status, n_ml_window, losses, rels, proc = t0, 0, [], [], []
    out = None
    try:
        for line in src:
            if len(line) > MAX_LINE_BYTES:
                stats.bad += 1
                continue
            parsed = parse_line(line)
            if parsed is None:
                continue                          # ph, bd, # messages, other text: ignored
            kind, v = parsed
            if v is None:
                stats.bad += 1
                continue

            if kind == "max":
                to_max.send("/rf/max", *v)
                last_max = line.split()[1:]
            elif kind == "td":
                for name, x in zip(TD_FIELDS, v):
                    to_td.send("/rf/td/" + name, x)
                last_td = line.split()[1:]
            else:                                 # ml: the model
                t_start = time.perf_counter()
                row, clipped = scale(v)
                stats.ml += 1
                stats.clipped += clipped
                # run time: the data's own clock for a fast replay, the real clock otherwise
                now_s = stats.ml * WINDOW_MS / 1000 if (args.replay and not args.realtime) else t_start - t0
                out = learner.step(row, now_s)
                x, y, z = out["latent"]
                to_max.send("/rf/ae/latent", x, y, z)
                to_max.send("/rf/ae/loss_rel", out["loss_rel"])
                to_td.send("/rf/ae/latent0", x)
                to_td.send("/rf/ae/latent1", y)
                to_td.send("/rf/ae/latent2", z)
                to_td.send("/rf/ae/loss_rel", out["loss_rel"])
                if control:
                    control.poll()                # a shock lands now, so the next line already uses it
                proc.append((time.perf_counter() - t_start) * 1000)
                n_ml_window += 1
                losses.append(out["loss"])
                rels.append(out["loss_rel"])
                if writer:
                    writer.writerow([f"{t_start - t0:.3f}"] + line.split()[1:] + last_max + last_td
                                    + [x, y, z, out["loss_rel"], out["row_error"], learner.plasticity, learner.n_shocks])
                if args.print:
                    print(" ".join(f"{s:.2f}" for s in row), f"| xyz {x:+.3f} {y:+.3f} {z:+.3f} | loss_rel {out['loss_rel']:.4f}")

            now = time.perf_counter()
            if now - t_status >= STATUS_EVERY_S:
                dt = now - t_status
                loss_mean = sum(losses) / len(losses) if losses else float("nan")
                rel_mean = sum(rels) / len(rels) if rels else float("nan")
                run_s = now - t0
                if log:
                    log.writerow([f"{run_s:.1f}", stats.ml, stats.bad, stats.dropped, stats.clipped,
                                  f"{rel_mean:.6f}", f"{loss_mean:.8f}", f"{learner.plasticity:.3f}", learner.n_shocks,
                                  learner.n_rows])
                    log_fh.flush()
                if not args.quiet:
                    # the values exactly as just sent to Max and TouchDesigner (no averaging)
                    xyz = " ".join(f"{c:+.3f}" for c in out["latent"]) if out else "-"
                    rel_now = f"{out['loss_rel']:.4f}" if out else "-"
                    pm = f"{sum(proc) / len(proc):.2f}/{max(proc):.2f}" if proc else "-"
                    print(f"ml/s {n_ml_window / dt:5.1f} | bad {stats.bad} | dropped {stats.dropped} | "
                          f"clipped {100 * stats.clipped / max(1, stats.ml):.0f}% | proc {pm} ms | xyz {xyz} | "
                          f"loss_rel {rel_now} | plast {learner.plasticity:.2f} | shocks {learner.n_shocks} | "
                          f"buffer {learner.n_rows * WINDOW_MS / 1000:.0f} s | run {run_s / 60:.1f} min")
                t_status, n_ml_window, losses, proc = now, 0, [], []
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        learner.close()
        if control:
            control.close()
        if fh:
            fh.close()
            print(f"# saved {stats.ml} lines to {args.csv}")
        if log_fh:
            log_fh.close()

    print("\nSUMMARY")
    print(f"  ml lines:              {stats.ml}  ({learner.n_learn_steps} learning steps, "
          f"{learner.n_skipped_steps} skipped)")
    print(f"  bad lines:             {stats.bad}")
    print(f"  fell behind:           {stats.dropped} times")
    print(f"  clipped ml lines:      {stats.clipped}  ({100 * stats.clipped / max(1, stats.ml):.1f}%)")
    print(f"  OSC sent:              Max {to_max.sent}, TouchDesigner {to_td.sent}"
          + (f"  (errors {to_max.errors + to_td.errors})" if to_max.errors + to_td.errors else ""))
    if control:
        print(f"  shocks:                {learner.n_shocks}  (ignored by the 2 s guard: {control.n_shocks_ignored})")
        print(f"  plasticity messages:   {control.n_plasticity}  (final plasticity {learner.plasticity:.2f})")
        print(f"  bad control messages:  {control.n_bad}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port of rf_sender or rf_receiver (see --list)")
    ap.add_argument("--baud", type=int, default=BAUD)
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--replay", help="play a CSV saved with --csv instead of reading the board")
    ap.add_argument("--realtime", action="store_true", help="with --replay: play at 50 lines per second "
                                                            "(without it: as fast as possible)")
    ap.add_argument("--loop", action="store_true", help="with --replay: start over at the end")
    ap.add_argument("--host", default="127.0.0.1", help="computer running Max and TouchDesigner")
    ap.add_argument("--max-port", type=int, default=MAX_PORT, help=f"default {MAX_PORT}; 0 = off")
    ap.add_argument("--td-port", type=int, default=TD_PORT, help=f"default {TD_PORT}; 0 = off")
    ap.add_argument("--control-port", type=int, default=7401, help="/plasticity and /shock in; 0 = off")
    ap.add_argument("--load", help="start from a saved model (models/runs/<run>/final.pt) instead of random")
    ap.add_argument("--seed", type=int, help="force the random start (for tests); default: new every run")
    ap.add_argument("--no-save", action="store_true", help="don't create a run folder (for tests)")
    ap.add_argument("--csv", help="also save every line (ml, max, td) to this CSV file")
    ap.add_argument("--print", action="store_true", help="print every ml line and the model output")
    ap.add_argument("--quiet", action="store_true", help="no status line")
    args = ap.parse_args()
    if args.list:
        from serial.tools import list_ports
        for p in list_ports.comports():
            print(p.device, "-", p.description)
        sys.exit()
    if bool(args.port) == bool(args.replay):
        ap.error("give either --port (the board, see --list) or --replay (a saved CSV)")
    main(args)
