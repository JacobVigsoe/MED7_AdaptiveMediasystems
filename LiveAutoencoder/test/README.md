# Ablation, baselines and Shock test

Offline tests of the live autoencoder, on two 10-minute RF sessions recorded 17 December 2026.
The "full model" is the actual `LiveLearner` from `../online.py`; nothing in the main project is modified by these scripts.

## Where things are

| | |
|---|---|
| `results/figures/fig1_adaptation` | loss and x, y, z over 10 minutes, from the live recording |
| `results/figures/fig2_ablation` | full model vs. frozen, no replay buffer, VAE, PCA |
| `results/figures/fig3_shock_plasticity` | recovery from the same Shock at Plasticity 0, 0.5 and 1 |
| `results/figures/fig4_closed_loop` | the live session with Max and TouchDesigner |
| `results/tables/ablation.md` / `.csv` / `.typ` | main results table (the `.typ` can be pasted into Typst) |
| `results/tables/shock_plasticity.md` / `.csv` | numbers behind fig. 3 |
| `results/raw/` | per-seed output of the runs |
| `data/` | the four recordings |

Figures are saved as both `.png` and `.svg`.

## The data

| File | What it is |
|---|---|
| `session1_rf_only_50hz.csv` | session 1, all packets at 50 Hz (from the test page). Used for the ablation |
| `session1_rf_only_live.csv` | session 1 as logged live by `rf_hub.py` (~24 rows/s), Max/TD input off |
| `session2_max_td_50hz.csv` | session 2, all packets at 50 Hz. Used to replicate the ablation |
| `session2_max_td_live.csv` | session 2 as logged live by `rf_hub.py` (~21 rows/s), with Plasticity from Max and Shocks |

## Method

- Every model gets the same rows in the same order, scaled with the ranges in `../features.py`.
- Neural models: 10 random seeds, Adam at the learning rate of Plasticity 0.5, batch size 64, one step per row.
- **Frozen after N min**: the *same run* as the full model, with the weights locked at minute N.
- **No replay buffer**: same model and same number of steps, but each batch is the newest 64 rows (1.28 s).
- **VAE**: same layer sizes and training, KL weight 0.001, evaluated at the latent mean. Not hyperparameter-tuned.
- **PCA**: 3 components, either refitted every second on the same buffer or fitted once on the first 2 minutes.
- **New data**: MSE on each row *before* the model learns from it (test-then-train), averaged from minute 5 to the end.
- **All heard**: MSE on all rows received so far, measured at each full minute from minute 5 and averaged.
- **Shock test**: the full model at minute 5 gets the same Shock (strength 0.6), then continues on the same data with Plasticity locked at 0, 0.5 or 1. Error is measured on data from before the Shock.

## Running it again

From this folder:

```
pip install -r requirements.txt
python run_tests.py        # skips seeds that already have a file in results/raw/
python make_figures.py
```

Delete `results/raw/` to recompute everything from scratch (about 30 minutes on two cores).

## Limitations worth stating in the paper

- Two sessions of 10 minutes, one location, one day, uncontrolled phone activity.
- PCA reconstructs as well as or better than the autoencoder on new data. These results do not support a claim that the AE is the most accurate compressor for these six features.
- PCA fitted on the first 2 minutes already does well, which suggests the signal did not change drastically within a session. Part of the gap to the frozen AEs is therefore the AE still converging from its random start, and should not be attributed only to changes in the environment.
- The VAE was not tuned.
- The live runs processed ~21-24 rows/s on the Windows PC used, not 50. The ablation uses the full 50 Hz data.
