# LiveAutoencoder

One program, `rf_hub.py`, for the whole installation. It:

- reads the board over USB,
- passes the board's raw data on to Max and TouchDesigner,
- runs a small autoencoder that **starts from nothing every run** and **learns the room live**,
- lets Max and TouchDesigner change how the model learns (`/plasticity`) and soft-reset it (`/shock`).

Everything runs on the same computer.

```
board (USB, 921600 baud) ─▶ rf_hub.py ─┬─ max line (raw)            ─▶ Max            :9000
                                       ├─ td line (raw)             ─▶ TouchDesigner  :9001
                                       └─ ml line ─▶ model ─▶ x y z, loss_rel ─▶ Max and TouchDesigner
                           Max ─ /plasticity ─┐
                           TouchDesigner ─ /shock ─┴─▶ :7401 ─▶ model
```

This replaces `../SimpleAutoencoder/` (the v1 with a pre-trained base model, 3 inputs and a 2D latent). That folder is left untouched.

## Setup

```
python -m venv .venv
.venv\Scripts\Activate.ps1             (Windows PowerShell)
source .venv/bin/activate.fish         (Arch, fish)
pip install -r requirements.txt
python selftest.py                     (quick check: "all 41 checks passed")
```

## Run

```
python rf_hub.py --list                 shows the serial ports
python rf_hub.py --port COM5            Windows
python rf_hub.py --port /dev/ttyACM0    Linux (your user must be in the uucp group)
```

**Only one program can open the board's port.** Close the test page, the Arduino Serial Monitor and `rf_ml_reader.py` first. Max and TouchDesigner get their data from `rf_hub.py` now, not from the port.

Stop with Ctrl+C. The model is then saved (see *Saved runs*).

**Without the board:**
```
python make_test_data.py                                   writes data/synthetic_test.csv (10 min, MADE-UP data)
python rf_hub.py --replay data/synthetic_test.csv --realtime --loop
```
Without `--realtime`, a replay runs as fast as possible (≈ 550 lines/s), which floods Max and TouchDesigner. That's only useful for tests.

**Options:**

| option | what it does |
|---|---|
| `--max-port 9000`, `--td-port 9001` | change the output ports; `0` turns one off |
| `--host 127.0.0.1` | the computer running Max and TouchDesigner |
| `--control-port 7401` | the port for `/plasticity` and `/shock`; `0` turns it off |
| `--load models/runs/<run>/final.pt` | start from a saved run instead of random |
| `--seed 42` | force the random start (for tests); default: a new one every run |
| `--csv file.csv` | also record every line (ml, max, td), e.g. to replay a real evening later |
| `--no-save` | don't create a run folder (for tests) |
| `--print` | print every ml line and the model's output |
| `--quiet` | no status line |

## What goes in: the board's lines

The board sends one packet every 20 ms as text lines (`reference/rf_structs.h`). `rf_hub.py` uses three of them and ignores `ph`, `bd` and `#` messages:

| line | values (in this order) | goes to |
|---|---|---|
| `max` | level_mv, level_dbm, bursts_1s, duty_1s, gap_ms | Max, unchanged |
| `td` | level_mv, level_dbm, bursts_1s, duty_1s | TouchDesigner, unchanged |
| `ml` | level_1s_dbm, bursts_1s, duty_1s_pct, gap_1s_ms, blen_1s_ms, regular_1s | the model |

The 6 `ml` values (the board computes them; nothing is recomputed here). Each covers **the last 1 second as a sliding window** and is updated every 20 ms:

| value | meaning |
|---|---|
| `level_1s_dbm` | average RF power above the quiet floor over the last 1 s, all bands. −60 = nothing |
| `bursts_1s` | bursts that started in the last 1 s |
| `duty_1s_pct` | % of the last 1 s with a burst going on |
| `gap_1s_ms` | average time between burst starts. With fewer than 2 bursts: time since the last one, max 5000 |
| `blen_1s_ms` | average burst length: long = data transfer, short = signalling or voice. 0 with no bursts |
| `regular_1s` | how evenly the bursts are spaced: 1 = clockwork (a voice call), 0 = random. 0 with fewer than 3 bursts |

**Broken lines** are skipped and counted (`bad`): the wrong number of values, text instead of numbers, NaN/inf, or junk longer than 300 characters. A line glued to another one is broken too. None of this stops the program.

**Falling behind:** if more than ~1 s of the board's text is waiting (e.g. the computer froze for a moment), it is skipped so the output is live again. This is counted as `dropped`.

## Scaling (inside the model only)

The model sees each `ml` value scaled to 0..1 with **fixed ranges** (`SCALES` in `features.py`). There's no running average, so it works from the very first line:

| value | 0 at | 1 at | axis |
|---|---|---|---|
| level_1s_dbm | −60 | 0 | linear |
| bursts_1s | 0 | 100 | linear |
| duty_1s_pct | 0 | 100 | linear |
| gap_1s_ms | 5 | 5000 | **log**: spreads out "a few ms" vs "seconds" evenly |
| blen_1s_ms | 0 | 50 | linear |
| regular_1s | 0 | 1 | linear |

Values outside a range are clipped to 0 or 1, and counted (`clipped` in the status line). If `clipped` is often high on real data, the ranges should be looked at, not silently changed.

## The model

```
6 values ─▶ 16 ─▶ 3 (x, y, z) ─▶ 16 ─▶ 6 values
           LeakyReLU   tanh      LeakyReLU
```

- The **encoder** squeezes the 6 numbers into 3: the position x, y, z, each −1..1.
- The **decoder** tries to rebuild the 6 numbers from only those 3.
- Learning makes the rebuild better. With only 3 numbers in the middle, the model has to find the main patterns of the room.

**A new random start every run.** The weights start as small random numbers, with a new random seed each time (printed at start, saved in `meta.json`). They can't start at zero: then all 16 neurons in a layer would be identical, get identical nudges and stay identical forever. So "starting from nothing" means "starting from random".

Because of that, **the map is different every run**. "Quiet" may sit in one corner one evening and somewhere else the next. TouchDesigner and Max shouldn't rely on a fixed region meaning something; it's the movement and the learning that carry meaning.

## How it learns live (`online.py`)

For every `ml` line (every 20 ms):

1. **Output:** the 6 scaled values go through the network → x, y, z, with the weights as they are right now.
2. **Remember:** the row goes into the **replay buffer**, a memory of the last 10 minutes (30,000 rows). When it's full, the oldest row is forgotten.
3. **Learn:** one small learning step on **64 random rows from the whole buffer**:
   - the model tries to rebuild those 64 rows
   - it measures how wrong it was (the loss)
   - it nudges all weights slightly so it would do better

   Because the rows are picked from the whole 10 minutes, the model keeps revisiting older moments too, not just the last second. So it learns the room, not only what's happening right now.
4. **Control:** a waiting `/shock` or `/plasticity` from Max/TouchDesigner is applied now, so the next line already uses it.

Learning starts once the buffer holds 64 rows (≈ 1.3 s).

**Safety:** one nudge can't be bigger than a set limit (gradient clipping at 1.0). If a learning step or a shock makes a weight NaN/infinite, it's undone with a warning. PyTorch's slow first run happens before the live loop starts (warm-up).

## What comes out

Every 20 ms, each message the moment its line arrives:

**Max (port 9000)**

| address | values |
|---|---|
| `/rf/max` | level_mv level_dbm bursts_1s duty_1s gap_ms (raw, 5 floats) |
| `/rf/ae/latent` | x y z (3 floats, −1..1) |
| `/rf/ae/loss_rel` | l (float, 1.0 at the start) |

`[udpreceive 9000]` → `[route /rf/max /rf/ae/latent /rf/ae/loss_rel]` → `[unpack f f f f f]` for `/rf/max`, `[unpack f f f]` for the latent.

**TouchDesigner (port 9001)**, one float per address. In an OSC In CHOP on port 9001 these become channels:

| address | value |
|---|---|
| `/rf/td/level_mv`, `/rf/td/level_dbm`, `/rf/td/bursts_1s`, `/rf/td/duty_1s` | raw |
| `/rf/ae/latent0`, `/rf/ae/latent1`, `/rf/ae/latent2` | x, y, z (−1..1) |
| `/rf/ae/loss_rel` | l (1.0 at the start) |

All values are 32-bit floats; `bursts_1s` arrives as e.g. `12.0`.

**`loss_rel` = "how much the model has learned the room", always starting at 1.0.**
- **The loss** is the same number as `train` when a model is trained offline: the average squared difference between the input and the model's rebuild, on the rows it learns from, in the scaled 0..1 units. It's averaged over the last second of learning steps (50 steps).
- The raw loss starts at a different value every run, because it depends on the random start and the room's first data. So what's sent is **`loss_rel` = loss ÷ the loss of the first learning second**.
- That reference is measured once per run and never changes: a shock doesn't reset it.
- **1.0** = as wrong as at the start. It's exactly 1.0 for the first ≈ 2.3 s (1.3 s until learning starts, then 1 s to measure the reference), and continues smoothly from there.
- **0.5** = half as wrong as at the start. **0.01** = 100× better.
- It rises again after a shock, possibly **above 1** (worse than the start), and a little when the room does something the model hasn't seen in its 10-minute memory. A single unusual moment barely moves it, because it's 1 row among up to 30,000.
- Lower is better. If you want "goes up as it learns", use `1 − loss_rel` in TouchDesigner/Max. It drops by factors of 10, so `log10(loss_rel)` (0, −1, −2, …) often maps more evenly than the plain value.
- The raw loss is still written to `log.csv` (`loss_raw`) for documentation; it's not sent.

## Control from Max and TouchDesigner (port 7401)

Both send to UDP **7401**. The messages are told apart by their address, not by who sent them. **Nothing happens until a message arrives.**

| address | from | value | what happens |
|---|---|---|---|
| `/plasticity p` | Max | 0..1 | how big each learning nudge is, from the next step on. 0 = frozen, 0.5 ≈ 3.2e-5 (the default until Max sends anything), 1 = 1e-4. Each step up the scale multiplies the learning rate. Send it whenever it changes; the latest value counts. |
| `/shock s` | TouchDesigner | 0..1 | **every message = one shock, a soft reset**: every weight becomes (1 − s) × its current value + s × the same weight in a brand-new random model. 0 = nothing, 0.5 = halfway back to a fresh start, 1 = a completely fresh random model. `loss_rel` jumps up, and learning heals the model from its 10-minute memory, which the shock keeps. It can never be worse than a fresh model, so the model can always learn again. A shock less than 2 s after the last one is ignored (a safety net against a stuck button, not the rhythm). |

- Ints and floats both work (Max sends a typed `1` as an int).
- **TouchDesigner:** send `/shock` as single messages, e.g. from a script with an OSC Out DAT: `op('oscout1').sendOSC('/shock', [0.7])`. Don't stream it from an OSC Out CHOP: every message that arrives is a shock.
- **Max:** `… → [line] → /plasticity $1 → [udpsend 127.0.0.1 7401]`.
- An unknown address (a typo like `/shok`) prints a warning once and is counted.
- The bridge checks the control port after every `ml` line, so a shock lands within ≈ 20 ms. Without board data (unplugged), control messages wait until data comes in.
- **Check that it arrives:** a shock prints `CONTROL: shock 0.70` straight away. The status line shows `plast` and `shocks`, and the summary at Ctrl+C counts everything.

## The status line (once per second, terminal only)

```
ml/s  50.0 | bad 0 | dropped 0 | clipped 0% | proc 1.70/2.30 ms | xyz -0.312 +0.021 +0.287 | loss_rel 0.8281 | plast 0.50 | shocks 0 | buffer 34 s | run 0.6 min
```
- `xyz` and `loss_rel` are the latest values, exactly as just sent to Max and TouchDesigner (no averaging). `log.csv` keeps per-second averages instead.
- `ml/s` should be ≈ 50.
- `proc` is the average and slowest time per `ml` line (model, learning and sending) in the last second. It must stay well under 20 ms.
- `buffer` is how much of the 10-minute memory is filled.

## Saved runs

Each start creates `models/runs/<YYYY-MM-DD_HHMMSS>/`:

| file | what |
|---|---|
| `meta.json` | features, scaling ranges, network size, the random seed, `--load` source, all learning settings, start time |
| `snapshot_000300s.pt` … | the weights every 5 minutes |
| `final.pt` | the weights when the program stopped (Ctrl+C, end of a replay, or an error) |
| `log.csv` | one row per second: run time, lines, bad, dropped, clipped, `loss_rel`, the raw loss (`loss_raw`), plasticity, shocks, buffer rows. Useful for the report. |

Saved models are **never** loaded automatically. To continue from one: `python rf_hub.py --port COM5 --load models/runs/<run>/final.pt`. It's refused with a clear message if it was made for other features, scaling or network size. Only the weights continue: the replay buffer and plasticity start fresh.

## Settings (constants at the top of the files)

| file | constant | value | meaning |
|---|---|---|---|
| `online.py` | `BUFFER_S` | 600 | replay buffer length (s) |
| | `LEARN_EVERY` | 1 | learn after every line |
| | `STEPS_PER_UPDATE` | 1 | learning steps each time |
| | `BATCH` | 64 | rows per learning step |
| | `LR_MIN` / `LR_MAX` | 1e-5 / 1e-4 | the plasticity range (lowered from 1e-5 / 1e-3 for slower learning) |
| | `START_PLASTICITY` | 0.5 | until Max sends a value (≈ 3.2e-5) |
| | `SNAPSHOT_EVERY_S` | 300 | snapshot interval |
| `control.py` | `CONTROL_PORT` | 7401 | |
| | `SHOCK_COOLDOWN_S` | 2.0 | the safety guard |
| `features.py` | `SCALES` | see above | the fixed 0..1 ranges |
| `rf_hub.py` | `MAX_PORT` / `TD_PORT` | 9000 / 9001 | |

## Measurements (2026-11-25, on MADE-UP data)

⚠️ Speed and *learning from scratch* were measured **before** the learning rate was lowered (`LR_MIN`/`LR_MAX` were 1e-5/1e-3), so learning is now slower than shown there, and they used the raw loss, not `loss_rel`. The shock table below is up to date (2026-11-26). There's no real recording of the `ml` data yet. These numbers come from `make_test_data.py`: invented quiet / idle / data / voice-call phases that glide like 1-second windows. Measure again on a real recording (`--csv`).

**Speed** (Arch laptop, one thread): about **1.3 ms** per `ml` line for model + learning (99 % under 1.9 ms, slowest 3.3 ms). Inside `rf_hub.py`, including the OSC sends: about **1.7 ms** average, slowest ≈ 3.3 ms. The budget is 20 ms.

**Learning from scratch** (30-minute made-up recording, one run each):
- The loss falls from ≈ 0.06–0.26 to below 0.001 within the first 30 s. On this made-up data it then stays around 0.00001–0.0004, with a bump each time a new kind of activity appears. Real data is noisier, so expect higher values.
- The map keeps settling: how far 4 reference inputs (quiet / idle / data / voice) move between checkpoints dropped from ≈ 0.6–0.7 in the first 10 minutes to ≈ 0.13–0.25 between 20 and 30 minutes. It never fully freezes, because learning never stops (that's intended).
- x, y, z never got stuck at ±1 (0 % of the time beyond ±0.95).
- Plasticity 1.0 didn't learn noticeably better than 0.5 here, so `START_PLASTICITY` stays 0.5.

**Shock (soft reset)**, 2026-11-26, with `LR_MIN`/`LR_MAX` = 1e-5/1e-4. After 5 minutes of learning (`loss_rel` ≈ 0.01 at plasticity 0.5, ≈ 0.003 at 1.0). "Back to normal" = within 10 % of an unshocked copy, followed for 5 minutes; one run each:

| shock | `loss_rel` peak | after 1 min (plast. 0.5 / 1.0) | back to normal (plast. 0.5 / 1.0) |
|---|---|---|---|
| 0.3 | ≈ 0.33 | 0.06 / 0.007 | ≈ 105 s / ≈ 95 s |
| 0.6 | ≈ 0.75 | 0.46 / 0.08 | > 5 min / ≈ 130 s |
| 1.0 | ≈ 0.61 | 0.30 / 0.02 | > 5 min / ≈ 85 s |

- Even a 0.3 shock makes a clear jump now (from ≈ 0.01 to ≈ 0.33). The old noise shock barely moved `loss_rel` at all.
- A full reset (1.0) peaks at ≈ 0.6, not 1.0. The reference was measured in the very first second, on different data, and a fresh model happens to do somewhat better on later data.
- **0.6 hit harder than 1.0 here.** Halfway between two unrelated networks can be worse than either of them. So the jump grows with s up to around 0.5–0.6, then levels off. Treat s as "how hard", not as an exact percentage.
- Healing is much faster than a real restart, because the 10-minute memory is kept. Max's plasticity decides how fast: at 1.0 everything healed within ≈ 2 minutes.

## Files

| file | role |
|---|---|
| `rf_hub.py` | the program: reading, forwarding, model, OSC, status, saving |
| `features.py` | line formats, field names, `parse_line()`, the fixed `SCALES` and `scale()` |
| `model.py` | the network, `save()` / `load()` with the setup check |
| `online.py` | `LiveLearner`: replay buffer, learning, plasticity, shock, run folders |
| `control.py` | OSC sending/reading, `ControlInput` for port 7401 |
| `make_test_data.py` | a MADE-UP recording for testing without the board |
| `selftest.py` | 41 quick checks (parser, scaling, control, shock, save/load, seeds, loss_rel) |
| `reference/` | copies of the board's `rf_structs.h` and `rf_sender_two_esp.ino`, for reference only |

## Windows notes

- The port is `COMx` (`python rf_hub.py --list`).
- The firewall may ask about Python the first time, because of the control port 7401. Allow it (Private networks are enough). Max, TouchDesigner and `rf_hub.py` all run on the same computer, so nothing needs to be reachable from outside.

## Open points

- Check the fixed ranges on the first real recording, especially bursts 0–100 and blen 0–50. Watch `clipped`.
- The board only remembers its last 64 burst starts. Above 64 bursts per second, `gap` and `regular` describe less than the full second, while `bursts_1s` still counts all.
- `regular_1s = 0` means both "random" and "fewer than 3 bursts".
- Rerun the measurements on real data.
