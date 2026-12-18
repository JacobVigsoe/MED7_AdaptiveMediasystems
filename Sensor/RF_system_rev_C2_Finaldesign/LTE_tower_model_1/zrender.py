"""Minimal numpy z-buffer renderer for preview images."""
import numpy as np
from PIL import Image
import make_tower as T
from render import COL

LIGHT = np.array([0.35, -0.75, 0.55]); LIGHT /= np.linalg.norm(LIGHT)


def view_matrix(azim, elev):
    a, e = np.radians(azim), np.radians(elev)
    fwd = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])  # towards camera
    right = np.cross([0, 0, 1], fwd); right /= np.linalg.norm(right)
    up = np.cross(fwd, right)
    return np.array([right, up, fwd])


def render(items, azim, elev, W, H, pad=0.06, extra_lines=()):
    R = view_matrix(azim, elev)
    tris, cols = [], []
    for part, key in items:
        t = part.triangles()
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        d = np.clip(n @ LIGHT, 0, 1)
        shade = 0.38 + 0.52 * d + 0.10 * np.clip(n @ R[2], 0, 1)
        tris.append(t); cols.append(np.clip(np.outer(shade, COL[key]), 0, 1))
    tris = np.vstack(tris); cols = np.vstack(cols)
    P = tris @ R.T
    lo, hi = P.reshape(-1, 3).min(0), P.reshape(-1, 3).max(0)
    s = min(W * (1 - 2 * pad) / (hi[0] - lo[0]), H * (1 - 2 * pad) / (hi[1] - lo[1])) * 0.9
    ox = W / 2 - s * (lo[0] + hi[0]) / 2
    oy = H / 2 + s * (lo[1] + hi[1]) / 2 + 0.05 * H
    X = P[:, :, 0] * s + ox
    Y = oy - P[:, :, 1] * s
    Z = P[:, :, 2]
    img = np.ones((H, W, 3))
    zb = np.full((H, W), -np.inf)
    for i in range(len(P)):
        x, y, z = X[i], Y[i], Z[i]
        x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 1, W - 1)
        y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 1, H - 1)
        if x1 < x0 or y1 < y0:
            continue
        den = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(den) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / den
        w1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / den
        w2 = 1 - w0 - w1
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not m.any():
            continue
        zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
        sub = zb[y0:y1 + 1, x0:x1 + 1]
        upd = m & (zz > sub)
        sub[upd] = zz[upd]
        img[y0:y1 + 1, x0:x1 + 1][upd] = cols[i]
    for (p0, p1, w) in extra_lines:
        a, b = R @ p0, R @ p1
        for t in np.linspace(0, 1, 400):
            q = a + t * (b - a)
            px, py = int(q[0] * s + ox), int(oy - q[1] * s)
            if not (w <= px < W - w and w <= py < H - w):
                continue
            if q[2] >= zb[py, px] - 2:
                img[max(py - w, 0):py + w, max(px - w, 0):px + w] = 0.1
    return Image.fromarray((img * 255).astype(np.uint8))


if __name__ == "__main__":
    items = T.assembly()
    M, t = T.panel_pose(T.PIPE_ANG[0])
    p = M @ np.array([*T.J1, 0]) + t
    z0 = T.Z_HEAD + T.BOSS_TOP + T.H_BODY + T.CAP_T
    whip = [(np.array([p[0], p[1], z0]), np.array([p[0], p[1], z0 + 110]), 2)]
    a = render(items, -62, 12, 600, 1100, pad=0.06, extra_lines=whip)
    head = [(q, k) for q, k in items if q.bounds()[1][2] > T.Z_HEAD + 20]
    b = render(head, 35, 24, 800, 1100, extra_lines=whip)
    canvas = Image.new("RGB", (1420, 1100), "white")
    canvas.paste(a, (0, 0)); canvas.paste(b, (620, 0))
    canvas.save("preview_assembly.png")
    # exploded sensor panel
    body = T.make_panel_body(True)
    cap = T.make_panel_cap(True).transformed(t=(0, 0, 40))
    render([(body, "white"), (cap, "grey")], -125, 26, 700, 900).save("preview_panel.png")
    print("ok")
