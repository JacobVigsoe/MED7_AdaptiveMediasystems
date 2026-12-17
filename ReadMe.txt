# Echo Field – Adaptive Media Systems (MED7)

Code and patches for Echo Field, an interactive installation where an
autoencoder learns from LTE uplink activity picked up by an antenna and drives
sound (Max) and visuals (TouchDesigner).

Paper: "Making the Invisible Visible: Emergent Interactive Art System Affected
by a Machine Learning Algorithm Trained on LTE Data Signals."

## How it fits together

antenna → ESP32 → Python (autoencoder) → Max + TouchDesigner → feedback to the autoencoder

The ESP32 sends six RF features every 20 ms. The Python script feeds them to a
small autoencoder that learns live, and sends the three latent values to Max
and TouchDesigner over OSC. Max and TouchDesigner send back plasticity and
shock, which change how the model learns.

## Folders

- `LiveAutoencoder/` – the Python side: model, online training and serial hub.
  Has its own README. `LiveAutoencoder/test/` holds the recordings, scripts and
  results of the technical evaluation.
- `MAX/` – Max patches. The one used for the installation is
  `NewGranulatorP7Patch.maxpat`. `rf_uplink_max.maxpat` receives the RF data.
  Most other patches are earlier experiments.
- `TouchDesigner/` – the visuals project (`.toe`).
- `Granular_Samples/` – audio files the granulator patch loads.
- `Sensor/` – firmware and PCB files for the antenna. Not added yet.

## Max setup

The patches load `footWontWalk.wav`, `footWontWalkLight.wav` and
`menumusic.wav` by filename only. In Max, add the `Granular_Samples` folder
under Options > File Preferences, otherwise you get "can't find file" errors
when the patch opens.

## Notes

- The model is not pre-trained. It starts from random weights every time and
  learns the room live.
- Max and TouchDesigner run on the same machine as the Python script.
