# DK uplink RF system (rev C board)

    board (USB)  ->  hub/rf_hub.py  ->  OSC port 9000  ->  Max            (max/rf_uplink_max_osc.maxpat)
                                    ->  OSC port 9001  ->  TouchDesigner  (OSC In CHOP, see touchdesigner/TD_OSC_setup.md)
                                    ->  your autoencoder (model_step in rf_hub.py)

## What to flash

| Board | Open this in the Arduino IDE |
|---|---|
| M5Stamp S3 on the filter board (the sender) | `rf_sender/rf_sender.ino` |
| Receivers, 48:CA:43:B7:E6:C0 and 48:CA:43:B7:CF:AC | `rf_receiver/rf_receiver.ino` (the same sketch on both) |

With the hub you only need ONE board on the computer: the sender itself or one receiver.
Each sketch folder holds one .ino and `rf_structs.h`; the Arduino IDE compiles every .ino in a folder together.

## Run it
1. `pip install pyserial numpy`
2. `python hub/rf_hub.py --list` shows the ports. Then `python hub/rf_hub.py --port /dev/cu.usbmodem...`
3. Open `max/rf_uplink_max_osc.maxpat` in Max, and add an OSC In CHOP on port 9001 in TouchDesigner.
4. Put your autoencoder in `model_step()` in `rf_hub.py`. Its anomaly score and latent values go to Max and TD as `/rf/ae/error` and `/rf/ae/latent`.
5. `--csv ambient.csv` records training data; `--replay ambient.csv --realtime` plays it back to Max and TD without the board.

Only one program can open the board's USB port: close the test page and the Serial Monitor while the hub runs.

## Other files
- `rf_test_live.html`: test page (Chrome/Edge) with all structs, the phone guess and a waterfall per band. It reads the board's port directly, so stop the hub while you use it.
- `_old/`: earlier versions, not needed.
