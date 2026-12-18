"""Tiny numpy mesh library: closed, outward-oriented primitive shells.

Parts are unions of overlapping closed shells. Bambu Studio / Orca / PrusaSlicer
("Slicing mode: Regular") union overlapping shells per layer, so no boolean
engine is needed. Holes are built into the primitives themselves
(tubes, plates-with-holes), never subtracted.
"""
import struct
import numpy as np

TAU = 2 * np.pi


# ---------------------------------------------------------------- helpers
def _area2(poly):
    p = np.asarray(poly, float)
    x, y = p[:, 0], p[:, 1]
    return np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)


def ccw(poly):
    p = np.asarray(poly, float)
    return p if _area2(p) > 0 else p[::-1].copy()


def circle(cx, cy, r, n=48, phase=0.0):
    a = phase + np.arange(n) * TAU / n
    return np.c_[cx + r * np.cos(a), cy + r * np.sin(a)]


def rect(x0, x1, y0, y1):
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)


class Shell:
    def __init__(self, V, F):
        self.V = np.asarray(V, float)
        self.F = np.asarray(F, int)

    def signed_volume(self):
        a, b, c = (self.V[self.F[:, i]] for i in range(3))
        return np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0

    def orient(self):
        if self.signed_volume() < 0:
            self.F = self.F[:, ::-1]
        return self

    def transformed(self, M=np.eye(3), t=(0, 0, 0)):
        M = np.asarray(M, float)
        V = self.V @ M.T + np.asarray(t, float)
        F = self.F[:, ::-1] if np.linalg.det(M) < 0 else self.F
        return Shell(V, F.copy())

    def check_closed(self):
        e = np.vstack([self.F[:, [0, 1]], self.F[:, [1, 2]], self.F[:, [2, 0]]])
        fwd = {tuple(x) for x in e.tolist()}
        if len(fwd) != len(e):
            return False
        return all((b, a) in fwd for a, b in fwd)


class Part:
    def __init__(self, name):
        self.name = name
        self.shells = []

    def add(self, s):
        if isinstance(s, (list, tuple)):
            for x in s:
                self.add(x)
        else:
            self.shells.append(s.orient())
        return self

    def transformed(self, M=np.eye(3), t=(0, 0, 0)):
        p = Part(self.name)
        p.shells = [s.transformed(M, t) for s in self.shells]
        return p

    def bounds(self):
        V = np.vstack([s.V for s in self.shells])
        return V.min(0), V.max(0)

    def drop_to_bed(self):
        lo, hi = self.bounds()
        c = (lo + hi) / 2
        return self.transformed(t=(-c[0], -c[1], -lo[2]))

    def triangles(self):
        return np.vstack([s.V[s.F] for s in self.shells])

    def write_stl(self, path):
        T = self.triangles()
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        with open(path, "wb") as f:
            f.write(self.name.encode()[:80].ljust(80, b" "))
            f.write(struct.pack("<I", len(T)))
            rec = np.zeros(len(T), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            rec["n"], rec["v"] = n, T
            f.write(rec.tobytes())


# ---------------------------------------------------------------- primitives
def loft(polyA, zA, polyB, zB):
    """Closed prism between two star-shaped polygons with equal vertex count
    (horizontal end faces). Handles straight, tapered and sheared prisms."""
    A, B = np.asarray(polyA, float), np.asarray(polyB, float)
    if _area2(A) < 0:
        A, B = A[::-1], B[::-1]
    n = len(A)
    V = np.vstack([np.c_[A, np.full(n, zA)], np.c_[B, np.full(n, zB)],
                   [[*A.mean(0), zA]], [[*B.mean(0), zB]]])
    cb, ct = 2 * n, 2 * n + 1
    F = []
    for i in range(n):
        j = (i + 1) % n
        F += [(cb, j, i), (ct, n + i, n + j), (i, j, n + j), (i, n + j, n + i)]
    return Shell(V, F)


def prism(poly, z0, z1):
    return loft(poly, z0, poly, z1)


def box(x0, x1, y0, y1, z0, z1):
    return prism(rect(x0, x1, y0, y1), z0, z1)


def cyl(cx, cy, r, z0, z1, n=48):
    return prism(circle(cx, cy, r, n), z0, z1)


def cone(cx, cy, r0, r1, z0, z1, n=48):
    return loft(circle(cx, cy, r0, n), z0, circle(cx, cy, r1, n), z1)


def annulus(outer, inner, z0, z1):
    """Prism of the ring between outer and inner polygons (matched vertices,
    both star-shaped around the same point)."""
    O, I = np.asarray(outer, float), np.asarray(inner, float)
    if _area2(O) < 0:
        O, I = O[::-1], I[::-1]
    n = len(O)
    V = np.vstack([np.c_[O, np.full(n, z0)], np.c_[I, np.full(n, z0)],
                   np.c_[O, np.full(n, z1)], np.c_[I, np.full(n, z1)]])
    o0, i0, o1, i1 = 0, n, 2 * n, 3 * n
    F = []
    for a in range(n):
        b = (a + 1) % n
        F += [(o1 + a, o1 + b, i1 + b), (o1 + a, i1 + b, i1 + a)]      # top
        F += [(o0 + a, i0 + b, o0 + b), (o0 + a, i0 + a, i0 + b)]      # bottom
        F += [(o0 + a, o0 + b, o1 + b), (o0 + a, o1 + b, o1 + a)]      # outer
        F += [(i0 + a, i1 + b, i0 + b), (i0 + a, i1 + a, i1 + b)]      # inner
    return Shell(V, F)


def tube(cx, cy, r_in, r_out, z0, z1, n=48):
    return annulus(circle(cx, cy, r_out, n), circle(cx, cy, r_in, n), z0, z1)


def revolve(profile, cx=0.0, cy=0.0, n=48):
    """Revolve a closed (r, z) polygon (all r > 0) around the vertical axis."""
    P = np.asarray(profile, float)
    m = len(P)
    a = np.arange(n) * TAU / n
    V = np.array([[cx + r * np.cos(t), cy + r * np.sin(t), z] for t in a for r, z in P])
    F = []
    for i in range(n):
        ii = (i + 1) % n
        for k in range(m):
            kk = (k + 1) % m
            p, q, r_, s = i * m + k, i * m + kk, ii * m + kk, ii * m + k
            F += [(p, q, r_), (p, r_, s)]
    return Shell(V, F)


# ---------------------------------------------------------------- plates with holes
def _ray_rect(cx, cy, th, R):
    x0, x1, y0, y1 = R
    dx, dy = np.cos(th), np.sin(th)
    ts = []
    if dx > 1e-12: ts.append((x1 - cx) / dx)
    if dx < -1e-12: ts.append((x0 - cx) / dx)
    if dy > 1e-12: ts.append((y1 - cy) / dy)
    if dy < -1e-12: ts.append((y0 - cy) / dy)
    t = min(ts)
    return cx + t * dx, cy + t * dy


def _hole_ext(h):
    if h[0] == "c":
        _, cx, cy, r = h
        return cx - r, cx + r, cy - r, cy + r
    _, cx, cy, w, hh = h
    return cx - w / 2, cx + w / 2, cy - hh / 2, cy + hh / 2


def _single_hole_plate(R, h, z0, z1, n=48):
    x0, x1, y0, y1 = R
    cx, cy = h[1], h[2]
    angs = list(np.arange(n) * TAU / n)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if h[0] == "r":
        hx0, hx1, hy0, hy1 = _hole_ext(h)
        corners += [(hx0, hy0), (hx1, hy0), (hx1, hy1), (hx0, hy1)]
    angs += [np.arctan2(py - cy, px - cx) % TAU for px, py in corners]
    angs = np.unique(np.round(np.array(angs) % TAU, 9))
    O = np.array([_ray_rect(cx, cy, t, R) for t in angs])
    if h[0] == "c":
        I = np.c_[cx + h[3] * np.cos(angs), cy + h[3] * np.sin(angs)]
    else:
        I = np.array([_ray_rect(cx, cy, t, _hole_ext(h)) for t in angs])
    return annulus(O, I, z0, z1)


def _partition(R, holes):
    if len(holes) <= 1:
        return [(R, holes)]
    for axis in (0, 1):
        ex = sorted(holes, key=lambda h: _hole_ext(h)[2 * axis])
        hi = -1e9
        for i in range(len(ex) - 1):
            hi = max(hi, _hole_ext(ex[i])[2 * axis + 1])
            lo_next = _hole_ext(ex[i + 1])[2 * axis]
            if lo_next - hi > 0.8:
                cut = (hi + lo_next) / 2
                left = [h for h in holes if _hole_ext(h)[2 * axis + 1] < cut]
                right = [h for h in holes if _hole_ext(h)[2 * axis] > cut]
                R1, R2 = list(R), list(R)
                R1[2 * axis + 1] = cut + 0.02
                R2[2 * axis] = cut - 0.02
                return _partition(tuple(R1), left) + _partition(tuple(R2), right)
    raise ValueError("holes cannot be separated: %r" % (holes,))


def plate(R, holes, z0, z1, n=48):
    """Rectangular plate R=(x0,x1,y0,y1), thickness z0..z1, with through-holes:
    ('c', cx, cy, r) or ('r', cx, cy, w, h)."""
    out = []
    for r, hs in _partition(tuple(R), list(holes)):
        out.append(box(*r, z0, z1) if not hs else _single_hole_plate(r, hs[0], z0, z1, n))
    return out


# plane mappings: build in local (u, v, w=thickness) then map to world
UVW_XY = np.eye(3)                                    # u=x v=y w=z
UVW_YZ = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]])  # u=y v=z w=x
UVW_XZ = np.array([[1, 0, 0], [0, 0, 1], [0, 1, 0]])  # u=x v=z w=y


def mapped(shells, M):
    if isinstance(shells, Shell):
        return shells.transformed(M)
    return [s.transformed(M) for s in shells]


def rotz(deg):
    a = np.radians(deg)
    return np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])


def rotx(deg):
    a = np.radians(deg)
    return np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])


def roty(deg):
    a = np.radians(deg)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


# ---------------------------------------------------------------- members
def hbar(p0, p1, w, z0, z1):
    """Horizontal bar of width w between two XY points."""
    p0, p1 = np.asarray(p0[:2], float), np.asarray(p1[:2], float)
    d = p1 - p0
    d /= np.linalg.norm(d)
    nrm = np.array([-d[1], d[0]]) * w / 2
    return prism(np.array([p0 - nrm, p1 - nrm, p1 + nrm, p0 + nrm]), z0, z1)


def strut(p0, z0, p1, z1, w, t):
    """Inclined member with horizontal end faces (prints flat on the bed,
    meets the next section flush). w = true width in the run direction,
    t = thickness across."""
    p0, p1 = np.asarray(p0[:2], float), np.asarray(p1[:2], float)
    d = p1 - p0
    L = np.linalg.norm(d)
    u = d / L
    nrm = np.array([-u[1], u[0]])
    s = np.sin(np.arctan2(z1 - z0, L))
    a = w / s / 2
    sec = lambda c: np.array([c - a * u - t / 2 * nrm, c + a * u - t / 2 * nrm,
                              c + a * u + t / 2 * nrm, c - a * u + t / 2 * nrm])
    return loft(sec(p0), z0, sec(p1), z1)


def column(c0, z0, c1, z1, size):
    """Square column (axis-aligned section) from c0@z0 to c1@z1 — sheared prism."""
    h = size / 2
    sq = lambda c: rect(c[0] - h, c[0] + h, c[1] - h, c[1] + h)
    return loft(sq(c0), z0, sq(c1), z1)
