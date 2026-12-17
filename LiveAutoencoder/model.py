"""
model.py - the autoencoder network, plus saving and loading.

Shape:  6 values -> 16 -> 3 (x, y, z) -> 16 -> 6 values
  - The ENCODER squeezes the 6 numbers down to 3: the position in the latent space (x, y, z).
  - The DECODER tries to rebuild the 6 numbers from only those 3.
  - Learning makes the rebuild as close as possible to the real input. To manage that with only 3
    numbers, the model has to find the main patterns in the room.
"""

import torch
from torch import nn

from features import ML_FIELDS, SCALES

N_FEATURES = len(ML_FIELDS)   # 6
HIDDEN = 16                   # neurons in each hidden layer
LATENT_DIM = 3                # x, y, z


class Autoencoder(nn.Module):
    def __init__(self, n_features=N_FEATURES, latent_dim=LATENT_DIM, hidden=HIDDEN):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(n_features, hidden),
            nn.LeakyReLU(),            # lets the network bend straight lines into curves
            nn.Linear(hidden, latent_dim),
            nn.Tanh(),                 # squashes x, y, z into -1 .. 1
        )
        self.decoder = nn.Sequential(
            nn.Linear(latent_dim, hidden),
            nn.LeakyReLU(),
            nn.Linear(hidden, n_features),
        )

    def forward(self, x):
        """Returns (rebuilt input, latent position)."""
        z = self.encoder(x)
        return self.decoder(z), z


def describe():
    """What a saved model must match to be loaded again."""
    return {
        "feature_names": ML_FIELDS,
        "scales": {k: list(v) for k, v in SCALES.items()},
        "latent_dim": LATENT_DIM,
        "hidden": HIDDEN,
    }


def save(model, path, extra=None):
    """Save the weights together with a description of how the model was set up."""
    torch.save({"state_dict": model.state_dict(), "model": describe(), "extra": extra or {}}, path)


def load(path):
    """
    Load a saved model. Refuses (ValueError) if it was made for other features, scaling or size,
    because its x, y, z would then mean something else.
    """
    data = torch.load(path, map_location="cpu", weights_only=True)
    saved, now = data.get("model", {}), describe()
    for key in now:
        if saved.get(key) != now[key]:
            raise ValueError(f"{path} does not match this model: '{key}' is {saved.get(key)!r}, expected {now[key]!r}")
    model = Autoencoder()
    model.load_state_dict(data["state_dict"])
    return model
