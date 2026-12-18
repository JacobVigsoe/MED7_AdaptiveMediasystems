import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import make_tower as T

COL = {"concrete": (0.62, 0.62, 0.60), "red": (0.80, 0.12, 0.10), "white": (0.93, 0.93, 0.91),
       "grey": (0.70, 0.72, 0.74)}
LIGHT = np.array([0.4, -0.6, 0.7]); LIGHT /= np.linalg.norm(LIGHT)


def draw(ax, items, whip=True):
    tris, cols = [], []
    for part, key in items:
        t = part.triangles()
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        shade = 0.45 + 0.55 * np.clip(n @ LIGHT, 0, 1)
        tris.append(t)
        cols.append(np.clip(np.outer(shade, COL[key]), 0, 1))
    pc = Poly3DCollection(np.vstack(tris), facecolors=np.vstack(cols), edgecolor="none")
    ax.add_collection3d(pc)
    if whip:  # SMA whip antenna on the sensor panel (not printed)
        M, t = T.panel_pose(T.PIPE_ANG[0])
        p = M @ np.array([*T.J1, 0]) + t
        z0 = T.Z_HEAD + T.BOSS_TOP + T.H_BODY + T.CAP_T
        ax.plot([p[0], p[0]], [p[1], p[1]], [z0, z0 + 110], color="k", lw=2.2)


def setup(ax, lo, hi, elev, azim):
    c = (lo + hi) / 2
    r = (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev, azim)
    ax.set_axis_off()


items = T.assembly()
fig = plt.figure(figsize=(14, 10))
ax = fig.add_subplot(1, 2, 1, projection="3d")
draw(ax, items)
setup(ax, np.array([-130, -130, 0]), np.array([130, 130, 560]), 12, -60)
ax.set_title("Assembled — 500 mm to the top frame (+ rod and whip)", fontsize=10)

ax2 = fig.add_subplot(1, 2, 2, projection="3d")
head = [(p, k) for p, k in items if p.bounds()[1][2] > T.Z_HEAD + 20]
draw(ax2, head)
setup(ax2, np.array([-100, -100, T.Z_HEAD - 10]), np.array([100, 100, T.Z_HEAD + 260]), 22, -50)
ax2.set_title("Head: 3 sectors, sensor panel carries the whip", fontsize=10)
fig.tight_layout()
fig.savefig("preview_assembly.png", dpi=110)

# sensor panel close-up, cap lifted
fig = plt.figure(figsize=(8, 8))
ax = fig.add_subplot(projection="3d")
body = T.make_panel_body(True)
cap = T.make_panel_cap(True).transformed(t=(0, 0, 45))
draw(ax, [(body, "white"), (cap, "grey")], whip=False)
setup(ax, np.array([-60, -60, 60]), np.array([60, 60, 230]), 28, -125)
ax.set_title("Sensor panel — cap lifted (rev C hangs under it)", fontsize=10)
fig.savefig("preview_panel.png", dpi=100)
