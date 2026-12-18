# Handoff: DK LTE uplink filter bank, rev C (with LNAs). Please review.

## What this is
This is a hobby RF project. An ESP32 (M5Stamp S3) logs how much mobile-phone **uplink** activity there is in Denmark. Wi-Fi and the cell towers' downlink are deliberately excluded. A custom 4-layer PCB sits between one wideband antenna (SMA) and the ESP32's ADC pins:

antenna → LC diplexer → lumped Wilkinson splitters → 6 SAW duplexers (one per Danish FDD band, used "in reverse") → **[new] BGA2817 LNA** → LMH2110 RMS power detector → 1 kΩ/10 nF RC → 1×8 header → ESP32 ADC

Each output is a DC voltage (+44 mV/dB) that tracks uplink power in one band. I'd like an independent check of rev C: the design logic, the part choices, the footprints and the numbers. If anything is wrong or risky, flag it before this gets ordered from JLCPCB/LCSC (boards from JLCPCB, parts from LCSC, shipped together). It will be hand-assembled with a soldering iron plus hot air for the SAW filters and the LMH2110.

## Bands (Danish FDD uplink)
| CH | Band | Uplink MHz | SAW filter (LCSC) | Split loss |
|---|---|---|---|---|
| 1 | B20 | 832–862 | SAYEY806MBA0F0A (C390118) | ≈4 dB (1 split) |
| 2 | B28 | 703–733 | SAYEY718MBC0F0A (not stocked, hand-fit later) | ≈7.5 dB |
| 3 | B8 | 880–915 | Murata SAYEY897MBG0F0A (C390116), replacing KH-SAWD8994A, which is now out of stock | ≈7.5 dB |
| 4 | B1 | 1920–1980 | TDK B39212B8651P810 (C598618), replacing Murata SAYEY1G95GA0F0A, which is now out of stock | ≈7.5 dB |
| 5 | B7 | 2500–2570 | SAYEY2G53BA0F0A (C390112) | ≈7.5 dB |
| 6 | B3 | 1710–1785 | B39182B1227P810 (C598617) | ≈4 dB (1 split) |

Not covered (they can't be separated by frequency): TDD n78/B38/B40 and downlink-only SDL bands.

## Front end (unchanged since rev B)
- **Diplexer:** LPF <960 MHz is L1 10 nH, C1 3.6 pF shunt, L2 7.5 nH. HPF >1710 MHz is C2 1.5 pF, L3 3.9 nH shunt, C3 1.8 pF.
- **Lumped 2-way Wilkinsons** (series L in each arm, C shunt at input and outputs, R across the outputs):
  - W1L (700–915): L4/L5 12 nH, C4 4.7 pF, C5/C6 1.8 pF, R1 100 Ω
  - W2L: L6/L7 12 nH, C7 4.7 pF, C8/C9 1.8 pF, R2 100 Ω
  - W1H (1710–2570): L8/L9 4.3 nH, C10 1.5 pF, C11/C12 0.8 pF, R3 100 Ω
  - W2H (1920–2570): L10/L11 4.3 nH, C13 1.5 pF, C14/C15 0.7 pF, R4 100 Ω
  - These values come from a quick circuit sim with 0402 parasitics: 3.3–3.6 dB per split, RL >12 dB, isolation >11 dB. **They are not EM-simulated.**
- **Topology:** B20 and B3 sit after one split. B28/B8 hang off W2L, and B1/B7 off W2H.
- **SAW duplexers in reverse:** the ANT port faces the antenna, the TX port carries the phone uplink and is used as the output, and the RX port is terminated in 49.9 Ω so the tower downlink is absorbed.
- **Per-channel matching, from datasheets:**
  - ANT shunt L2k: B20 9.1 nH, B28/B8 8.2 nH, B1/B7 3.0 nH, B3 3.3 nH
  - TX shunt L3k: B20 27 nH, B28 12 nH, B8 39 nH, others not fitted. L34 is now DNP: the TDK B1 part's TX test termination is plain 50 Ω, and its ANT termination is 50 Ω ∥ 3.1 nH, which the 3.0 nH L24 covers.
  - Series Z_ser: 0 Ω, except B3 which uses 1.0 nH
  - B8 now follows the SAYEY897MBG0F0A datasheet: the ANT shunt is 7.2 nH ideal / 8.1 nH real (we use 8.2 nH), and the TX shunt is 45 nH ideal (we use 39 nH, because the LQG15HS reads high at 900 MHz). B28 matching comes from Murata's measurement circuit.
- **PCB:** JLC04161H-7628 stackup. L1 RF + parts + GND pour, L2 solid GND, L3 GND + 3V3 bus, L4 GND + output lanes.
  - 50 Ω grounded coplanar: 0.38 mm track, 0.2 mm gap on L1 over the L2 ground.
  - Vias are 0.3 mm drill / 0.6 mm pad, tented, with dense GND stitching.

## What changed in rev C
1. **One LNA per channel:** NXP **BGA2817,115** (LCSC C2654187, SOT-363). It goes **after** the SAW filter and before the detector, so each LNA only sees its own uplink band and never the strong downlink, Wi-Fi or the ESP-NOW traffic.
   - Datasheet figures: VCC 3.0–3.6 V (abs max 5 V), 20 mA, gain ≈24.2–24.4 dB at 250/950/2150 MHz, NF ≈3.9 dB, P1dB ≈+5–6 dBm (output), 3 dB BW ≈3.5 GHz, internally matched to 50 Ω.
   - Pinout: 1 VCC, 2/4/5 GND, 3 RF_OUT, 6 RF_IN.
   - Per channel: C7k 100 pF input DC block → U1k (U11…U16) → existing C2k 100 pF DC block → LMH2110 RFIN (50 Ω internal). Decoupling at pin 1: C8k 470 pF + C9k 100 nF.
2. **3.3 V regulator:** **ME6211C33M5G-N** (U20, LCSC C82942, SOT-23-5).
   - Pinout: 1 VIN, 2 GND, 3 CE (tied to VIN), 4 NC, 5 VOUT. C100 and C101 are 1 µF.
   - Header pin 1 (3.3–5 V) now feeds only the LDO. The LDO output feeds the In2 bus, which powers the six LMH2110 (VDD + EN dividers) and the six BGA2817.
   - The EN dividers stay at 10k/10k, so EN ≈1.65 V.
3. **Board size** grew from 46 × 45 mm to **49.9 × 45 mm**. It is intended to stay ≤50 × 50 mm for JLC's cheap 4-layer pricing.
4. **Out-of-stock swaps at LCSC:**
   - 100 nF C1525 → C60474 (Yageo CC0402KRX7R7BB104)
   - 3.6 pF C85882 → C161320 (Murata GJM1555C1H3R6BB01D)
   - B1 SAW: Murata SAYEY1G95GA0F0A (C390108) → TDK B39212B8651P810 (C598618). This is a Band I duplexer: TX 1920–1980, RX 2110–2170, TX loss 1.9 dB typ. Pins: 1 RX, 3 TX, 6 ANT, GND on the rest, the same as the footprint and the B3 TDK part.
   - 2026-10-26, B8 SAW: KH-SAWD8994A (C7542073) → Murata SAYEY897MBG0F0A (C390116). Same 1814 package and pinout (6 ANT, 3 TX, 1 RX). L33 is now fitted with 39 nH (LQG15HS39NJ02D, C86063).
   - 2026-10-26, 10 kΩ: C25744 → C60490 (Yageo RC0402FR-0710KL).
   - 2026-10-26, 1.8 pF: C76902 → C76903 (Murata GJM1555C1H1R8WB01D, ±0.05 pF).
   - Connectors added to the BOM: J1 Kinghelm KH-SMA-KE-Z (C504007; datasheet holes are Ø1.4 on a 5.08 mm square, the board has 1.5 mm legs and a 1.35 mm centre), and J2 is cut from a 1×40 header (C2337).
   - Caveat on the B1 part: its datasheet lists pins 1–9, with 7/8/9 as GND, while LCSC calls the package "SMD-8P". Please check whether pin 9 is an extra ground pad that this 8-pad 1814 footprint is missing.

### Detector (LMH2110TMX/NOPB, C129356, DSBGA-6 at 0.4 mm pitch)
- Range ≈−40…+5 dBm at its input, slope +44 mV/dB, internal 50 Ω input.
- Output goes through a 1 kΩ + 10 nF RC to the ADC.
- Hand assembly with hot air (flux only; the balls are pre-attached). Pads are 0.23 mm round NSMD with 0.30 mm mask openings.

## My level budget (please check)
- Net gain from antenna to detector = −split loss − ≈2 dB SAW loss + 24 dB LNA.
  - B20/B3: +18 dB. Other bands: +14.5 dB. B7 maybe +14 dB, assuming ≈23.5 dB gain at 2.5 GHz.
- Antenna-referred range: **≈−58…−13 dBm** (B20/B3) and **≈−54.5…−9.5 dBm** (others). Rev B without the LNA was about −34…+11 and −30.5…+14.5.
- I treat the LNA output compression (~+5 dBm) as the top limit, which is also the top of the detector range. My claim is that the LNA can't overdrive the LMH2110.
- **Noise:** the detector is wideband, so it integrates the LNA output noise over ~3.5 GHz: −174 + 4 + 24 + 95.4 ≈ −51 dBm. That is ~11 dB below the −40 dBm floor, so the zero reading rises by ~0.3 dB.
- **Supply:** 6 × 20 mA + 6 × ~5 mA ≈ 150 mA.
  - ME6211 dropout ≈0.12 V at 100 mA, ≈0.26 V at 200 mA. With 3.3 V in, I expect ≈3.1 V out.
  - With 5 V in, the LDO dissipates ≈0.26 W in SOT-23-5.

## Layout of the new stage
Coordinates in mm, origin bottom-left. Channel rows Y = 38.0/31.8/25.6/19.4/13.2/7.0 for B20/B28/B8/B1/B7/B3. RF line at Y+0.65.
- I didn't regenerate the rev B board from scratch. I parsed the verified rev B Gerbers, cut them at x = 28.1 and moved everything to the right of the cut 3.9 mm further right. Then I inserted the new parts into the gap.
- **Per channel:**
  - Z_ser right pad at (27.76, Y+0.65) → C7k at (29.11, Y+0.65), horizontal.
  - BGA2817 body centre at (31.04, Y−0.30), rows horizontal: pins 6/5/4 on the top row at y = Y+0.65, pins 1/2/3 on the bottom row at y = Y−1.25, column x = 30.39/31.04/31.69. CPL rotation 90, assuming the KiCad SOT-363 0° convention.
  - Pads 0.40 × 0.65 mm, 0.65 mm pitch, row centres ±0.95 mm.
  - Output: pin 3 → right to x = 32.49 → up into the C2k left pad.
  - GND: pins 4 and 5 are tied, with a via at (31.37, Y+1.70). Pin 2 has its own via at (31.04, Y−2.25).
  - C8k sits at (29.15, Y−1.25) and C9k at (29.15, Y−2.30). Their GND pads are on the left.
  - VCC via at (29.66, Y−3.25) connects through In2 to the existing LMH2110 VIN stub at y = Y−1.40.
- **LDO:** U20 at (44.2, 37.0).
  - The VIN bar runs at y = 34.7 to header pin 1 at (47.4, 31.39).
  - The VOUT via at (41.9, 39.25) connects through In2 to the bus at x = 40.9.
  - I removed the old In2 link from the bus to header pin 1.
- **Checks I ran (my own raster scripts, not a real DRC/ERC):**
  - Rebuilt the 4-layer connectivity: all rev B nets are preserved except the 6 intended RF breaks and the VIN → VIN/3V3 split. No nets merged, and every new net is distinct.
  - No new clearance violations below 0.15 mm.
  - I added pour-sliver keepouts between the C7k pads and next to the LDO.
  - 36 GND stitching vias were removed where they clashed with new parts or silk text.

## Specific things I'd like a second opinion on
1. Is a BGA2817 directly after a SAW filter stable? The SAW is reactive out of band. Is there any oscillation risk with 6 LNAs at ~24 dB gain on one board, spaced 6.2 mm apart?
2. Is the LMH2110 EN threshold OK at 1.65 V? What is the LMH2110's absolute max RF input, and could the BGA2817's saturated output exceed it?
3. Is ≈5 mA per LMH2110 a reasonable supply-current assumption?
4. Are the SOT-363 and SOT-23-5 land patterns and pin orientations right? SOT-23-5 pads are 0.6 × 1.1 mm with rows ±1.15 mm.
5. Is a 470 pF + 100 nF decoupling pair enough? Should there be a series inductor or ferrite on each LNA VCC to keep the channels isolated through the shared bus?
6. Does the ~3.5 GHz wideband LNA noise into the wideband detector matter more than I calculated?
7. Is ≤50 × 50 mm still the price break at JLC for 4-layer boards? Do any LCSC stock or price issues remain?
8. Are the TDK B39212B8651P810 (B1) and the Murata SAYEY897MBG0F0A (B8, with 8.2 nH ANT / 39 nH TX shunt) drop-ins for the Murata B1 duplexer on this footprint (pad positions, pin 9)?
9. Would a pad attenuator or lower gain make more sense? A phone at full power within ~1 m will now saturate the channel.

## Cost (LCSC prices, stock re-checked on 2026-10-26)
- About $16.40 in parts per board, including the connectors. The LNA + LDO add ≈$5.20 of that; the BGA2817 is $0.84 each at 10+.
- A 2-board parts order with LCSC minimums is ≈$57.40.
- All parts were in stock on 2026-10-26 except B28. Stock is low on the 7.5 nH coil (C162546: 20 left, 12 needed) and the LMH2110 (338 left).
- PCB and stencil cost are unchanged from rev B. The whole board is about $19 including the PCB.

## Files to attach
- dk_uplink_bank_lna-schematic.pdf (sheet 3 covers the LNA, LDO and level budget)
- dk_uplink_bank_lna-gerbers.zip
- dk_uplink_bank_lna-BOM.csv
- dk_uplink_bank_lna-CPL.csv
- dk_uplink_bank_lna-LCSC-order-2boards.csv / LCSC-upload.csv
- dk_uplink_bank_lna-preview.png
