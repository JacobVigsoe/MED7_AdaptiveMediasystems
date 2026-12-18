#!/usr/bin/env python3
"""LTE lattice tower model, ~50 cm, with the DK uplink logger in one panel antenna.

python3 make_tower.py  ->  stl/*.stl  (print orientation, Bambu H2S 340x320x340)

All dimensions in mm. Edit the parameters below and re-run.
"""
import os
import numpy as np
from meshlib import *

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stl")

# ============================================================ PARAMETERS
# --- fit / tolerances (tuned for a 0.4 nozzle on a Bambu H2S)
PIN_D, SOCKET_D = 3.9, 4.4          # lattice joint pins / sockets
PIPE_R = 5.0                        # octagonal mounting pipe, corner radius
PIPE_HOLE_R = 5.3                   # holes the pipe slides into (sleeves, bosses, frame)

# --- foot
FOOT = 280.0                        # square footprint
FOOT_RIB_H, FOOT_SLAB_TOP = 14.0, 20.0
PLINTH_BOT, PLINTH_TOP, PLINTH_Z = 180.0, 170.0, 30.0

# --- lattice
SEC_H, N_SEC = 90.0, 5
SPAN_BOT, SPAN_TOP = 150.0, 70.0    # leg centre-to-centre at bottom / top
LEG, BLOCK, BLOCK_H = 7.0, 11.0, 10.0
DIAG_W, DIAG_T, BAR_W, BAR_H = 3.5, 3.0, 4.0, 4.0

# --- head
PLATE, PLATE_T = 84.0, 4.0
MAST_R = 9.0
PIPE_RAD, PIPE_ANG = 32.0, (90.0, 210.0, 330.0)
BOSS_TOP = 14.0                     # panel bottoms rest here
FRAME_T = 6.0
RRU_ANG = (30.0, 150.0, 270.0)
RRU_Z = 80.0                        # bottom of RRU box body

# --- panel antenna (also the sensor enclosure)
PW, PD = 70.8, 54.8                 # outer width (x) / depth (y)
WALL = 2.4
IX, IY = PW / 2 - WALL, PD / 2 - WALL   # inner half sizes: 33.0, 25.0
H_BODY = 250.0                      # panel body height (cap adds 2)
SHELF = H_BODY - 58.0               # electronics bay floor
CH = 3.0                            # front vertical edge chamfer
CAP_T, CAP_OVER = 2.0, 1.0          # cap plate keeps the old 2.0 mm lid -> 6.5 mm SMA thread
PIPE_Y = PD / 2 + 1.0 + 7.5         # pipe axis behind the back face (local +y = towards mast)

# rev C board (49.9 x 45) hangs under the cap, SMA J1 up through it
REVC_HOLES = [(sx * (49.9 / 2 - 2.5), sy * (45 / 2 - 2.5)) for sx in (-1, 1) for sy in (-1, 1)]
J1 = (-49.9 / 2 + 4.6, 0.0)
BOSS_H, M2_HOLE, SMA_HOLE = 2.5, 2.4, 7.0

# StampS3 GroveBreakOut (47.5 x 38, M3 holes on 32 x 32) on 14.2 mm standoffs
STAMP_C = (-12.0, 0.0)              # 47.5 runs along y (front<->back)
STANDOFF_H, STANDOFF_R, STANDOFF_PILOT = 14.2, 3.0, 2.5
USB_WIN = (-12.0, SHELF + 19.0, 14.0, 9.0)     # front face: x, z, w, h
SWITCH_WIN = (-12.0, SHELF + 17.0, 16.0, 7.0)  # back face

# cap fixing: 2x M3 self-tappers horizontally through the side walls
SCREW_Z = H_BODY - 4.5
LIPBLK_X0, LIPBLK_X1 = 26.6, IX - 0.4

# ============================================================ derived
MAST_TOP = BOSS_TOP + H_BODY + CAP_T + 4.0       # top frame sits 4 mm above the caps
PIPE_LEN = MAST_TOP + FRAME_T - PLATE_T
LAT_H = SEC_H * N_SEC


def span(z):
    return SPAN_BOT + (SPAN_TOP - SPAN_BOT) * z / LAT_H


def corners(z):
    h = span(z) / 2
    return [np.array(c) for c in ((-h, -h), (h, -h), (h, h), (-h, h))]


def pipe_xy(a):
    return PIPE_RAD * np.cos(np.radians(a)), PIPE_RAD * np.sin(np.radians(a))


# ============================================================ FOOT
def make_foot():
    p = Part("foot")
    h = FOOT / 2
    w = 4.0
    # waffle underside: perimeter + rib grid (cells take ballast)
    p.add([box(-h, h, -h, -h + w, 0, FOOT_RIB_H), box(-h, h, h - w, h, 0, FOOT_RIB_H),
           box(-h, -h + w, -h, h, 0, FOOT_RIB_H), box(h - w, h, -h, h, 0, FOOT_RIB_H)])
    pitch = (FOOT - 2 * w) / 8
    for k in range(1, 8):
        c = -h + w + k * pitch
        p.add(box(c - 1.2, c + 1.2, -h + 1, h - 1, 0, FOOT_RIB_H + 0.02))
        p.add(box(-h + 1, h - 1, c - 1.2, c + 1.2, 0, FOOT_RIB_H + 0.02))
    # slab with chamfered top edge
    p.add(box(-h, h, -h, h, FOOT_RIB_H - 0.02, FOOT_SLAB_TOP - 1.5))
    p.add(loft(rect(-h, h, -h, h), FOOT_SLAB_TOP - 1.52, rect(-h + 1.5, h - 1.5, -h + 1.5, h - 1.5), FOOT_SLAB_TOP))
    # tapered concrete plinth
    a, b = PLINTH_BOT / 2, PLINTH_TOP / 2
    p.add(loft(rect(-a, a, -a, a), FOOT_SLAB_TOP - 0.02, rect(-b, b, -b, b), PLINTH_Z))
    # anchor pins + bolt detail
    for c in corners(0):
        p.add(cyl(*c, PIN_D / 2, PLINTH_Z - 0.02, PLINTH_Z + 7.5, 24))
        p.add(box(c[0] - 8, c[0] + 8, c[1] - 8, c[1] + 8, PLINTH_Z - 0.02, PLINTH_Z + 1.0))
        for dx in (-6, 6):
            for dy in (-6, 6):
                p.add(cyl(c[0] + dx, c[1] + dy, 1.0, PLINTH_Z + 0.98, PLINTH_Z + 3.0, 12))
    return p


# ============================================================ LATTICE SECTION
def make_section(k):
    p = Part("lattice_section_%d" % (k + 1))
    zg0, zg1 = k * SEC_H, (k + 1) * SEC_H
    C0, C1, Cb = corners(zg0), corners(zg1), corners(zg0 + BLOCK_H)
    H = SEC_H
    for i in range(4):
        # socket block (hole open at the bottom) + leg + top pin
        c = C0[i]
        hb = BLOCK / 2
        p.add(plate((c[0] - hb, c[0] + hb, c[1] - hb, c[1] + hb), [("c", c[0], c[1], SOCKET_D / 2)], 0, BLOCK_H))
        p.add(column(Cb[i], BLOCK_H - 0.02, C1[i], H, LEG))
        p.add(cyl(*C1[i], PIN_D / 2, H - 0.02, H + 7.5, 24))
    for i in range(4):
        a0, b0 = C0[i], C0[(i + 1) % 4]
        a1, b1 = C1[i], C1[(i + 1) % 4]
        d0 = (b0 - a0) / np.linalg.norm(b0 - a0)
        m0, m1 = (a0 + b0) / 2, (a1 + b1) / 2
        # bottom horizontal (on the bed; the section above sits on the Λ apex)
        p.add(hbar(a0 + 4.5 * d0, b0 - 4.5 * d0, BAR_W, 0, BAR_H))
        # Λ + V bracing -> X pattern, every member >= 55° so no supports
        p.add(strut(a0 + 5.5 * d0, 0, m1, H, DIAG_W, DIAG_T))
        p.add(strut(b0 - 5.5 * d0, 0, m1, H, DIAG_W, DIAG_T))
        p.add(strut(m0, 0, a1, H, DIAG_W, DIAG_T))
        p.add(strut(m0, 0, b1, H, DIAG_W, DIAG_T))
    return p


# ============================================================ HEAD BASE
def make_head():
    p = Part("head_base")
    h = PLATE / 2
    C = corners(LAT_H)
    p.add(plate((-h, h, -h, h), [("c", c[0], c[1], SOCKET_D / 2) for c in C], 0, PLATE_T))
    for c in C:
        hb = BLOCK / 2
        p.add(plate((c[0] - hb, c[0] + hb, c[1] - hb, c[1] + hb), [("c", c[0], c[1], SOCKET_D / 2)],
                    PLATE_T - 0.02, BLOCK_H))
    # mast + top pin
    p.add(cyl(0, 0, MAST_R, 0, MAST_TOP, 64))
    p.add(cyl(0, 0, 4.0, MAST_TOP - 0.02, MAST_TOP + FRAME_T, 32))
    # pipe sockets (bosses) — panel bottoms rest on top
    for a in PIPE_ANG:
        x, y = pipe_xy(a)
        p.add(tube(x, y, PIPE_HOLE_R, 8.0, PLATE_T - 0.02, BOSS_TOP))
    # RRU boxes on the mast, 45° underside, little cooling fins
    for a in RRU_ANG:
        M = rotz(a)
        z = RRU_Z
        body = mapped(prism(ccw([(8, z - 13), (21, z), (21, z + 53), (8, z + 53)]), -11, 11), UVW_XZ)
        p.add(body.transformed(M))
        for f in (-7.5, -2.5, 2.5, 7.5):
            fin = box(20.9, 23.0, f - 0.8, f + 0.8, z + 4, z + 49)
            p.add(fin.transformed(M))
        p.add(box(14, 17, -2, 2, z + 53 - 0.02, z + 57).transformed(M))  # cable gland stub
    return p


def make_pipe():
    p = Part("mount_pipe")
    octo = circle(0, 0, PIPE_R, 8, phase=np.pi / 8)
    p.add(mapped(prism(octo, 0, PIPE_LEN), UVW_YZ))   # lying along x, flat face down
    return p.drop_to_bed()


def make_frame():
    p = Part("top_frame")
    p.add(tube(0, 0, 4.25, 8.0, 0, FRAME_T, 48))
    P = [np.array(pipe_xy(a)) for a in PIPE_ANG]
    for c in P:
        p.add(tube(*c, PIPE_HOLE_R, 8.5, 0, FRAME_T, 48))
        u = c / np.linalg.norm(c)
        p.add(hbar(6.0 * u, (PIPE_RAD - 6.5) * u, 6.0, 0, FRAME_T - 1))
    for i in range(3):
        a, b = P[i], P[(i + 1) % 3]
        d = (b - a) / np.linalg.norm(b - a)
        p.add(hbar(a + 7 * d, b - 7 * d, 5.0, 0, FRAME_T - 1))
    # lightning rod
    p.add(cyl(0, 0, 4.0, FRAME_T - 0.02, FRAME_T + 10, 32))
    p.add(cyl(0, 0, 1.75, FRAME_T + 9.98, FRAME_T + 38, 16))
    p.add(cone(0, 0, 1.75, 0.5, FRAME_T + 37.98, FRAME_T + 42, 16))
    return p


# ============================================================ PANEL ANTENNA
def make_panel_body(sensor=True):
    p = Part("panel_body_sensor" if sensor else "panel_body_dummy")
    X, Y = PW / 2, PD / 2
    outline = [(-X + CH, -Y), (X - CH, -Y), (X, -Y + CH), (X, Y), (-X, Y), (-X, -Y + CH)]
    p.add(prism(outline, 0, SHELF + 0.05))                         # solid lower body
    z0, z1 = SHELF, H_BODY
    usb = [("r", USB_WIN[0], USB_WIN[1], USB_WIN[2], USB_WIN[3])] if sensor else []
    sw = [("r", SWITCH_WIN[0], SWITCH_WIN[1], SWITCH_WIN[2], SWITCH_WIN[3])] if sensor else []
    p.add(mapped(plate((-X + CH, X - CH, z0, z1), usb, -Y, -IY), UVW_XZ))       # front
    p.add(mapped(plate((-X, X, z0, z1), sw, IY, Y), UVW_XZ))                     # back
    scr = [("c", 0.0, SCREW_Z, 1.7)]
    p.add(mapped(plate((-Y + CH, Y, z0, z1), scr, IX, X), UVW_YZ))              # +x side
    p.add(mapped(plate((-Y + CH, Y, z0, z1), scr, -X, -IX), UVW_YZ))            # -x side
    for s in (1, -1):                                                            # chamfered corners
        poly = [(s * (X - CH - 0.05), -Y), (s * X, -Y + CH + 0.05),
                (s * IX, -Y + CH + 0.1), (s * (IX - 0.7), -IY)]
        p.add(prism(ccw(poly), z0, z1))
    if sensor:
        for dx in (-16, 16):
            for dy in (-16, 16):
                p.add(tube(STAMP_C[0] + dx, STAMP_C[1] + dy, STANDOFF_PILOT / 2, STANDOFF_R,
                           SHELF - 0.05, SHELF + STANDOFF_H, 32))
    # pipe sleeves on the back (bottom one prints from the bed, top one has a 45° skirt)
    p.add(tube(0, PIPE_Y, PIPE_HOLE_R, 7.5, 0, 35))
    p.add(box(-3, 3, Y - 0.4, PIPE_Y - 6.4, 0, 35))
    zs0, zs1 = H_BODY - 48, H_BODY - 8
    p.add(revolve([(PIPE_HOLE_R, zs0), (6.3, zs0), (7.5, zs0 + 1.2), (7.5, zs1), (PIPE_HOLE_R, zs1)], 0, PIPE_Y))
    web = ccw([(Y - 0.4, zs0 - 2.6), (PIPE_Y - 5.9, zs0), (PIPE_Y - 5.9, zs1), (Y - 0.4, zs1)])
    p.add(mapped(prism(web, -3, 3), UVW_YZ))
    # radome styling: two shallow raised ribs across the front (real panels have seams)
    for zc in (40.0, H_BODY / 2, H_BODY - 18.0):
        p.add(box(-X + CH, X - CH, -Y - 0.6, -Y + 0.02, zc - 1.0, zc + 1.0))
    return p


def make_panel_cap(sensor=True):
    """Built in assembled position (cap plate z = H_BODY..H_BODY+CAP_T), then flipped."""
    p = Part("panel_cap_sensor" if sensor else "panel_cap_blank")
    X, Y = PW / 2 + CAP_OVER, PD / 2 + CAP_OVER
    holes = []
    if sensor:
        holes = [("c", x, y, M2_HOLE / 2) for x, y in REVC_HOLES] + [("c", J1[0], J1[1], SMA_HOLE / 2)]
    p.add(plate((-X, X, -Y, Y), holes, H_BODY, H_BODY + CAP_T))
    # locating lip along the long walls (clear of the board edges at ±22.5)
    for s in (1, -1):
        y0, y1 = sorted((s * (IY - 0.35), s * (IY - 0.35 - 1.6)))
        p.add(box(-25, 25, y0, y1, H_BODY - 4, H_BODY + 0.02))
    # screw blocks at both ends: horizontal M3 pilot holes line up with the side-wall holes
    for s in (1, -1):
        x0, x1 = sorted((s * LIPBLK_X0, s * LIPBLK_X1))
        p.add(mapped(plate((-10, 10, H_BODY - 9, H_BODY + 0.02), [("c", 0, SCREW_Z, 1.25)], x0, x1), UVW_YZ))
    if sensor:
        for x, y in REVC_HOLES:
            p.add(tube(x, y, M2_HOLE / 2, 2.5, H_BODY - BOSS_H, H_BODY + 0.02, 32))
    return p


# ============================================================ ASSEMBLY (for preview)
def panel_pose(a):
    M = rotz(a + 90)
    r = PIPE_RAD + PIPE_Y
    t = (r * np.cos(np.radians(a)), r * np.sin(np.radians(a)), 0)
    return M, np.array(t)


Z_HEAD = PLINTH_Z + LAT_H


def assembly():
    """Returns list of (Part, colour-key) in world coordinates."""
    out = [(make_foot(), "concrete")]
    for k in range(N_SEC):
        out.append((make_section(k).transformed(t=(0, 0, PLINTH_Z + k * SEC_H)), "red" if k % 2 == 0 else "white"))
    out.append((make_head().transformed(t=(0, 0, Z_HEAD)), "grey"))
    pipe = Part("pipe").add(prism(circle(0, 0, PIPE_R, 8, np.pi / 8), 0, PIPE_LEN))
    for a in PIPE_ANG:
        out.append((pipe.transformed(t=(*pipe_xy(a), Z_HEAD + PLATE_T)), "grey"))
    for i, a in enumerate(PIPE_ANG):
        M, t = panel_pose(a)
        t = t + (0, 0, Z_HEAD + BOSS_TOP)
        out.append((make_panel_body(i == 0).transformed(M, t), "white"))
        out.append((make_panel_cap(i == 0).transformed(M, t), "white"))
    out.append((make_frame().transformed(t=(0, 0, Z_HEAD + MAST_TOP)), "grey"))
    return out


# ============================================================ EXPORT
def print_parts():
    flip = lambda part: part.transformed(rotx(180)).drop_to_bed()
    parts = [(make_foot(), 1)]
    parts += [(make_section(k), 1) for k in range(N_SEC)]
    parts += [(make_head(), 1), (make_pipe(), 3), (make_frame(), 1),
              (make_panel_body(True), 1), (make_panel_body(False), 2),
              (flip(make_panel_cap(True)), 1), (flip(make_panel_cap(False)), 2)]
    return [(p.drop_to_bed(), n) for p, n in parts]


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for part, n in print_parts():
        bad = [i for i, s in enumerate(part.shells) if not s.check_closed()]
        lo, hi = part.bounds()
        size = hi - lo
        fn = os.path.join(OUT, "%s.stl" % part.name)
        part.write_stl(fn)
        print("%-22s x%d  %6.1f x %6.1f x %6.1f mm  shells=%3d  tris=%6d  %s"
              % (part.name, n, *size, len(part.shells), len(part.triangles()),
                 "OK" if not bad else "OPEN SHELLS %s" % bad))
