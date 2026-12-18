"""Slice parts like a slicer does (union of shells) and plot cross-sections."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.path import Path
import make_tower as T


def shell_mask(s, z, X, Y):
    tri = s.V[s.F]
    zs = tri[:, :, 2]
    m = (zs.min(1) < z) & (zs.max(1) > z)
    segs = []
    for t in tri[m]:
        pts = []
        for i in range(3):
            a, b = t[i], t[(i + 1) % 3]
            if (a[2] - z) * (b[2] - z) < 0:
                k = (z - a[2]) / (b[2] - a[2])
                pts.append(a[:2] + k * (b[:2] - a[:2]))
        if len(pts) == 2:
            segs.append(pts)
    if not segs:
        return np.zeros_like(X, bool)
    S = np.array(segs)
    # even-odd ray cast along +x per grid point (vectorised over segments)
    x1, y1, x2, y2 = S[:, 0, 0], S[:, 0, 1], S[:, 1, 0], S[:, 1, 1]
    P = np.c_[X.ravel(), Y.ravel()]
    inside = np.zeros(len(P), bool)
    for i in range(0, len(P), 4000):
        px, py = P[i:i + 4000, 0:1], P[i:i + 4000, 1:2]
        cond = (y1 > py) != (y2 > py)
        xi = x1 + (py - y1) * (x2 - x1) / (y2 - y1 + 1e-12)
        inside[i:i + 4000] = (np.sum(cond & (px < xi), 1) % 2) == 1
    return inside.reshape(X.shape)


def section(part, z, res=0.25):
    lo, hi = part.bounds()
    xs = np.arange(lo[0] - 2, hi[0] + 2, res)
    ys = np.arange(lo[1] - 2, hi[1] + 2, res)
    X, Y = np.meshgrid(xs, ys)
    m = np.zeros_like(X, bool)
    for s in part.shells:
        m |= shell_mask(s, z, X, Y)
    return xs, ys, m


def plot(ax, part, z, title, res=0.25):
    xs, ys, m = section(part, z, res)
    ax.imshow(m, origin="lower", extent=(xs[0], xs[-1], ys[0], ys[-1]), cmap="Greys")
    ax.set_title(title, fontsize=8)
    ax.set_aspect("equal")
    ax.tick_params(labelsize=6)


if __name__ == "__main__":
    body = T.make_panel_body(True)
    cap = T.make_panel_cap(True)
    sec = T.make_section(0).drop_to_bed()
    head = T.make_head()
    foot = T.make_foot()
    frame = T.make_frame()
    fig, axs = plt.subplots(3, 4, figsize=(16, 12))
    jobs = [
        (body, 5, "body z=5: lower sleeve + web"),
        (body, T.SHELF + 2, "body: bay floor, standoffs"),
        (body, T.USB_WIN[1] + 0.013, "body: USB window (front) / switch slot (back)"),
        (body, T.SCREW_Z + 0.013, "body: side screw holes"),
        (cap, T.H_BODY + 1, "cap plate: M2 + SMA holes"),
        (cap, T.H_BODY - 2, "cap: bosses, lip, screw blocks"),
        (cap, T.H_BODY - 8, "cap: screw blocks only"),
        (sec, 2, "section 1 z=2: sockets + bottom bars"),
        (sec, 50, "section 1 z=50: legs + X bracing"),
        (head, 2, "head z=2: plate + socket holes"),
        (head, 8, "head z=8: socket blocks + pipe bosses"),
        (frame, 3, "top frame z=3"),
    ]
    for ax, (p, z, t) in zip(axs.ravel(), jobs):
        plot(ax, p, z, t, 0.2 if p is not sec else 0.35)
    fig.tight_layout()
    fig.savefig("check_slices.png", dpi=110)
    # foot separately (big)
    fig, ax = plt.subplots(1, 2, figsize=(10, 5))
    plot(ax[0], foot, 7, "foot z=7: ballast cells", 0.6)
    plot(ax[1], foot, 25, "foot z=25: plinth", 0.6)
    fig.savefig("check_foot.png", dpi=90)
