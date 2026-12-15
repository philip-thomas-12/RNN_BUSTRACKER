"""
PyTorch LSTM model definition for bus arrival time prediction.

Shared by the training script and the runtime prediction service, so the
saved state_dict always matches the architecture that loads it.

Architecture:
    Input (batch, seq_length=10, features=6)
    -> LSTM(64, batch_first=True)
    -> Dropout(0.2)
    -> LSTM(64, batch_first=True)
    -> Dropout(0.2)
    -> Linear(64 -> 32) + ReLU
    -> Linear(32 -> 1)      # regression: minutes to next stop
"""

import torch
import torch.nn as nn


class BusLSTMPredictor(nn.Module):
    """2-layer LSTM regressor for minutes-to-next-stop prediction."""

    def __init__(
        self,
        num_features: int = 6,
        hidden_1: int = 64,
        hidden_2: int = 64,
        dense_units: int = 32,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.num_features = num_features
        self.hidden_1 = hidden_1
        self.hidden_2 = hidden_2
        self.dense_units = dense_units
        self.dropout_p = dropout

        self.lstm_1 = nn.LSTM(
            input_size=num_features,
            hidden_size=hidden_1,
            batch_first=True,
        )
        self.drop_1 = nn.Dropout(dropout)
        self.lstm_2 = nn.LSTM(
            input_size=hidden_1,
            hidden_size=hidden_2,
            batch_first=True,
        )
        self.drop_2 = nn.Dropout(dropout)
        self.dense_1 = nn.Linear(hidden_2, dense_units)
        self.relu = nn.ReLU()
        self.output = nn.Linear(dense_units, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (batch, seq_length, num_features)
        out, _ = self.lstm_1(x)
        out = self.drop_1(out)

        out, _ = self.lstm_2(out)
        out = self.drop_2(out)

        # Last time step holds the summary of the sequence
        last = out[:, -1, :]

        out = self.relu(self.dense_1(last))
        return self.output(out).squeeze(-1)  # (batch,)

    def config(self) -> dict:
        """Return the constructor arguments, so a save file is self-describing."""
        return {
            'num_features': self.num_features,
            'hidden_1': self.hidden_1,
            'hidden_2': self.hidden_2,
            'dense_units': self.dense_units,
            'dropout': self.dropout_p,
        }


def build_model(num_features: int = 6) -> BusLSTMPredictor:
    """Create a model with the project defaults."""
    return BusLSTMPredictor(num_features=num_features)


def save_model(model: BusLSTMPredictor, path: str, extra: dict = None):
    """Save weights plus the config needed to rebuild the model."""
    payload = {
        'state_dict': model.state_dict(),
        'config': model.config(),
    }
    if extra:
        payload.update(extra)
    torch.save(payload, path)


def load_model(path: str, map_location: str = 'cpu') -> BusLSTMPredictor:
    """Rebuild the model from a file written by save_model()."""
    payload = torch.load(path, map_location=map_location, weights_only=False)
    model = BusLSTMPredictor(**payload['config'])
    model.load_state_dict(payload['state_dict'])
    model.eval()
    return model
