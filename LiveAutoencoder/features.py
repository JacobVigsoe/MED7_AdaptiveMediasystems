"""
features.py - the lines the board sends, and the fixed 0..1 scaling for the model.

The board (rf_sender or rf_receiver) writes these text lines every 20 ms (see reference/rf_structs.h):

    max <level_mv> <level_dbm> <bursts_1s> <duty_1s> <gap_ms>                          -> Max
    td  <level_mv> <level_dbm> <bursts_1s> <duty_1s>                                    -> TouchDesigner
    ml  <level_1s_dbm> <bursts_1s> <duty_1s_pct> <gap_1s_ms> <blen_1s_ms> <regular_1s>  -> the model
    ph ... / bd ... / # ...                                                              -> ignored

The board already computes every value. Nothing here recomputes or reinterprets them:
the raw values go to Max/TouchDesigner unchanged, and the model only sees them scaled to 0..1.
"""

import math

import numpy as np

WINDOW_MS = 20            # the board sends one packet every 20 ms
MAX_LINE_BYTES = 300      # a longer "line" is junk (lost newline): dropped

# The lines we use, with their values in the board's order
MAX_FIELDS = ["level_mv", "level_dbm", "bursts_1s", "duty_1s", "gap_ms"]
TD_FIELDS = ["level_mv", "level_dbm", "bursts_1s", "duty_1s"]
ML_FIELDS = ["level_1s_dbm", "bursts_1s", "duty_1s_pct", "gap_1s_ms", "blen_1s_ms", "regular_1s"]
LINE_FIELDS = {"max": MAX_FIELDS, "td": TD_FIELDS, "ml": ML_FIELDS}

# Fixed 0..1 scaling for the model: (value - lo) / (hi - lo), then clipped to 0..1.
# "log" = scaled on a log axis (gap goes from a few ms to 5000 ms, so a log axis spreads it out evenly).
SCALES = {
    "level_1s_dbm": (-60.0, 0.0, "lin"),     # -60 = nothing
    "bursts_1s":    (0.0, 100.0, "lin"),
    "duty_1s_pct":  (0.0, 100.0, "lin"),
    "gap_1s_ms":    (5.0, 5000.0, "log"),    # 5000 = no bursts for 5 s or more
    "blen_1s_ms":   (0.0, 50.0, "lin"),
    "regular_1s":   (0.0, 1.0, "lin"),
}


def parse_line(line):
    """
    One text line from the board.
    Returns (kind, values) for a good max/td/ml line,
            (kind, None)   for a max/td/ml line that is broken (wrong count, not numbers, NaN/inf),
            None           for anything we ignore (ph, bd, # messages, empty lines, other text).
    """
    parts = line.strip().split()
    if not parts or parts[0] not in LINE_FIELDS:
        return None
    kind, rest = parts[0], parts[1:]
    if len(rest) != len(LINE_FIELDS[kind]):
        return kind, None
    try:
        values = [float(v) for v in rest]
    except ValueError:
        return kind, None
    if not all(math.isfinite(v) for v in values):
        return kind, None
    return kind, values


def scale(ml_values):
    """
    The 6 ml values -> 6 numbers 0..1 for the model.
    Returns (scaled float32 array, clipped) where clipped = True if any value was outside its range.
    """
    out, clipped = [], False
    for name, v in zip(ML_FIELDS, ml_values):
        lo, hi, kind = SCALES[name]
        if kind == "log":
            v, lo, hi = math.log(max(v, lo)), math.log(lo), math.log(hi)
        s = (v - lo) / (hi - lo)
        if s < 0.0 or s > 1.0:
            clipped = True
            s = min(1.0, max(0.0, s))
        out.append(s)
    return np.asarray(out, dtype=np.float32), clipped
