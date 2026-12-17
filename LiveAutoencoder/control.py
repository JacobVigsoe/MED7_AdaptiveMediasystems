"""
control.py - OSC (sending and reading), and the control input from Max and TouchDesigner.

Control input (UDP port 7401). The messages are told apart by their OSC address, not by who sent them:
    /plasticity p    (Max)            0..1: how fast the model learns. Sent whenever it changes; the latest counts.
    /shock s         (TouchDesigner)  0..1: every message = one shock of that strength. 0 = nothing.
Nothing happens until a message arrives.
"""

import socket
import struct
import time

CONTROL_PORT = 7401
SHOCK_COOLDOWN_S = 2.0    # safety net: a shock less than 2 s after the last one is ignored (a stuck button)
MAX_DATAGRAM = 2048


# ---------------------------------------------------------------------------
# OSC: simple enough to write by hand, no extra library needed
# ---------------------------------------------------------------------------
def _osc_string(s):
    b = s.encode() + b"\0"
    return b + b"\0" * (-len(b) % 4)       # pad to a multiple of 4 bytes


def osc_message(address, *values):
    """An OSC message with 32-bit float values."""
    return (_osc_string(address) + _osc_string("," + "f" * len(values))
            + b"".join(struct.pack(">f", float(v)) for v in values))


def parse_osc(data):
    """
    Read one OSC message with numbers (int, float or double).
    Returns (address, [numbers]) or None if it is not something we understand.
    """
    try:
        end = data.index(b"\0")
        address = data[:end].decode()
        pos = (end + 4) & ~3
        if not address.startswith("/") or data[pos:pos + 1] != b",":
            return None
        end = data.index(b"\0", pos)
        tags = data[pos + 1:end].decode()
        pos = (end + 4) & ~3
        values = []
        for t in tags:
            if t == "f":
                values.append(struct.unpack(">f", data[pos:pos + 4])[0]); pos += 4
            elif t == "i":
                values.append(struct.unpack(">i", data[pos:pos + 4])[0]); pos += 4
            elif t == "d":
                values.append(struct.unpack(">d", data[pos:pos + 8])[0]); pos += 8
            else:
                return None
        return address, values
    except (ValueError, struct.error, UnicodeDecodeError):
        return None


class OscOut:
    """Sends OSC to one program (host, port). port 0 = off."""
    def __init__(self, host, port):
        self.addr = (host, port)
        self.on = port != 0
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sent = 0
        self.errors = 0

    def send(self, address, *values):
        if not self.on:
            return
        try:
            self.sock.sendto(osc_message(address, *values), self.addr)
            self.sent += 1
        except OSError:
            self.errors += 1                    # e.g. network trouble: keep going


# ---------------------------------------------------------------------------
# Control input
# ---------------------------------------------------------------------------
class ControlInput:
    def __init__(self, learner, port=CONTROL_PORT, host="0.0.0.0"):
        self.learner = learner
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.setblocking(False)
        self.last_shock_t = None
        self.n_plasticity = 0
        self.n_shocks_ignored = 0
        self.n_bad = 0
        self.unknown = set()

    def poll(self):
        """
        Act on every control message that arrived since the last call.
        Returns the strength of a shock applied now, or None.
        """
        plasticity, shocked = None, None
        while True:
            try:
                data, _ = self.sock.recvfrom(MAX_DATAGRAM)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break                              # e.g. Windows reports a closed port this way
            msg = parse_osc(data)
            if msg is None or not msg[1]:
                self.n_bad += 1
                continue
            address, values = msg
            if address == "/plasticity":
                plasticity = values[0]             # only the latest one counts
                self.n_plasticity += 1
            elif address == "/shock":
                s = self._shock(values[0])         # every message counts
                if s is not None:
                    shocked = s
            else:
                self.n_bad += 1
                if address not in self.unknown:
                    self.unknown.add(address)
                    print(f"CONTROL: unknown address {address} (ignored)")
        if plasticity is not None:
            self.learner.set_plasticity(plasticity)
        return shocked

    def _shock(self, s):
        now = time.monotonic()
        if self.last_shock_t is not None and now - self.last_shock_t < SHOCK_COOLDOWN_S:
            self.n_shocks_ignored += 1
            return None
        s = min(1.0, max(0.0, s))
        if not self.learner.shock(s):
            return None                            # strength 0 (or undone): nothing happened
        self.last_shock_t = now
        print(f"CONTROL: shock {s:.2f}  (plasticity {self.learner.plasticity:.2f})")
        return s

    def close(self):
        self.sock.close()
