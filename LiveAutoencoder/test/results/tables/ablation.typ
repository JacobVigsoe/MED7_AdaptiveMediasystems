#figure(
  table(
    columns: 5,
    align: (left, right, right, right, right),
    table.header([*Model*], [*S1 new data*], [*S1 all heard*], [*S2 new data*], [*S2 all heard*]),
    [Autoencoder, full (ours)], [1.68 ± 0.37], [2.22 ± 0.48], [2.35 ± 0.47], [2.09 ± 0.71],
    [Frozen after 1 min], [31.68 ± 6.52], [40.83 ± 7.83], [28.29 ± 8.29], [31.88 ± 6.34],
    [Frozen after 2 min], [18.75 ± 5.60], [22.44 ± 7.09], [13.51 ± 3.76], [17.33 ± 5.37],
    [Frozen after 5 min], [3.19 ± 1.34], [3.82 ± 1.48], [3.95 ± 1.21], [3.92 ± 1.92],
    [No replay buffer], [7.76 ± 2.19], [12.40 ± 2.96], [5.23 ± 1.21], [9.33 ± 2.02],
    [VAE], [6.50 ± 1.74], [8.34 ± 2.01], [5.97 ± 0.73], [7.47 ± 1.09],
    [PCA, refitted every second], [1.11], [1.75], [1.98], [1.47],
    [PCA, fitted on first 2 min], [1.38], [1.96], [2.83], [2.53],
  ),
  caption: [Reconstruction error (MSE $times 10^(-3)$, lower is better), mean $plus.minus$ SD over 10 seeds. PCA is deterministic. _New data_: error on each incoming sample before the model learns from it. _All heard_: error on all samples received so far. Both from minute 5 to the end of the session.],
) <tab-ablation>
