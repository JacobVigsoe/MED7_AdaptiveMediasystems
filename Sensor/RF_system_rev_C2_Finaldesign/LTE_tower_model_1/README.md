# LTE lattice tower model with built-in DK uplink logger

The tower stands 756 mm from the table to the top frame. The lightning rod adds about 40 mm and the SMA whip adds about 110 mm. The sensor sits in one of the three panel antennas. The rev C board hangs under the panel's top cap, and its SMA (J1) comes straight up through the cap, so the whip stands on top of the panel like a real tower antenna.

## Parts (print orientation, no supports needed)

| File | Qty | Size (mm) | Notes |
|---|---|---|---|
| foot.stl | 1 | 280 × 280 × 38 | Print upright. Waffle cells underneath are for ballast. |
| lattice_section_1.stl | 1 | 161 × 161 × 98 | Red |
| lattice_section_2.stl | 1 | 145 × 145 × 98 | White |
| lattice_section_3.stl | 1 | 129 × 129 × 98 | Red |
| lattice_section_4.stl | 1 | 113 × 113 × 98 | White |
| lattice_section_5.stl | 1 | 97 × 97 × 98 | Red |
| head_base.stl | 1 | 84 × 84 × 276 | Mast, pipe sockets, RRU boxes |
| mount_pipe.stl | 3 | 272 × 9 × 9 | Print lying flat (octagonal, so no overhang) |
| top_frame.stl | 1 | 72 × 65 × 48 | Includes the lightning rod |
| panel_body_sensor.stl | 1 | 71 × 71 × 250 | Has the USB-C window, switch slot and StampS3 standoffs |
| panel_body_dummy.stl | 2 | 71 × 71 × 250 | |
| panel_cap_sensor.stl | 1 | 73 × 57 × 11 | Prints upside down. Has the M2 bosses and Ø7 SMA hole |
| panel_cap_blank.stl | 2 | 73 × 57 × 11 | Prints upside down |

Every part fits the H2S. The largest is the 280 mm foot. The tallest are the 276 mm head base and the 272 mm pipes, which print lying flat.

### Slicer settings (Bambu Studio / Orca)
- **Each STL is several overlapping closed shells.** Keep *Slicing mode = Regular* (the default), which merges them. If Bambu Studio offers to split an STL into parts, say no.
- General: PLA or PETG, 0.2 mm layers, 3 walls, 10–15 % gyroid.
- Lattice sections: use a 5 mm brim, because the footprint is only thin bars. The struts are 3–4 mm wide, so they print effectively solid.
- Panel bodies: everything below the electronics bay is a solid block, so low infill keeps it light.
- Mount pipes: use 4 walls or 100 % infill, because they carry the panels.

## Assembly
1. **Foot.** Fill the 64 underside cells with ballast. Steel washers, M10 nuts or sand mixed with a bit of epoxy all work (up to about 3 kg). Then glue felt or cork over the bottom. At 75 cm with a heavy head the tower does need it: use at least 1 kg.
2. **Lattice.** Sections 1 → 5, then the head base. Each leg has a Ø3.9 pin that goes into a Ø4.4 socket. A drop of CA glue on each pin makes the joints permanent; leave them dry if you want to be able to take the tower apart.
3. **Pipes.** Drop the 3 pipes into the bosses on the head base.
4. **Panels.** Slide each panel down over a pipe (two sleeves on the back) until it sits on the boss. The panels can rotate on their pipes, just like adjusting the azimuth on a real tower.
5. **Top frame.** It goes over the mast pin and the 3 pipe tops, and locks everything together.
6. **Cap.** Fix the cap with 2× M3 × 8 self-tapping screws, put in horizontally through the side walls into the cap's screw blocks. The dummy panels can use the same screws or just friction.

## Sensor panel layout
The layout reuses the mounting data from the rev C enclosure (2026-11-15).

- **Top cap = old lid.** The cap is 2.0 mm thick, and the rev C board (49.9 × 45) hangs on 4 bosses, 2.5 mm tall, with M2 screws and nuts. J1 comes up through the Ø7 hole with about 6.5 mm of thread above the cap.
- **Bay.** The bay inside is 66 × 50 × 58 mm, at the top of the 250 mm body. The locating lip runs along the long walls and clears the board edges by 0.6 mm.
- **StampS3 GroveBreakOut.**
  - It is 47.5 × 38 mm. The 47.5 side runs front-to-back.
  - It sits on 4 standoffs (Ø6 × 14.2, with Ø2.5 pilot holes for M3 self-tappers) on the 32 × 32 hole square, centred at x = −12 (the SMA side).
  - The 16340/16350 holder hangs under it, inside the standoff height.
- **Clearance.** There are about 28 mm below the rev C PCB for the J2 header and wires before you reach the top of the StampS3.
- **Openings.** There is a 14 × 9 USB-C window on the front face and a 16 × 7 switch slot on the back face, both at x = −12.

### Assumptions to check before printing the sensor body
These are the same open points as the enclosure doc, plus the new layout:
- **USB-C.** It is assumed to sit on a 38 mm edge of the breakout, centred, facing the front. The window centre is 19 mm above the bay floor (z = 211 mm from the body bottom).
- **Switches.** They are assumed to be on the opposite 38 mm edge. Their position along that edge is unknown, so the slot is generous.
- **J1 and the rev C holes.** These use the values from the rev B/C generator. The SMA is assumed to be 11 mm tall.

If any of these are wrong, edit the parameters at the top of `make_tower.py` (STAMP_C, USB_WIN, SWITCH_WIN, J1, REVC_HOLES …) and run `python3 make_tower.py`. You only need numpy. Then check `check_slices.py` and `zrender.py` for cross-sections and renders.

## Hardware
- 6× M3 × 8 self-tapping screws (2 per cap)
- 4× M2 × 8 + nuts (rev C)
- 4× M3 × 6 self-tapping screws (StampS3 breakout)
- Ballast and felt for the foot, and optional CA glue
