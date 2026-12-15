"""
PyTorch LSTM Model for Bus Arrival Time Prediction.

Architecture:
    - 2-layer LSTM (64 units each, dropout=0.2) for temporal feature extraction
    - Dense layers for regression output
    - Trained to predict minutes-to-next-stop from 10-step historical sequences
    - Features: latitude, longitude, speed, traffic_index, weather_condition, delay_minutes

Training pipeline:
    Preprocessed Data -> Build LSTM -> Train with Adam -> Evaluate -> Save Weights + Metrics
"""

import os
import copy
import numpy as np
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend for server environments
import matplotlib.pyplot as plt

import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader

from preprocess import preprocess_pipeline, FEATURES, SEQ_LENGTH
from torch_model import build_model, save_model


# ── Reproducibility ────────────────────────────────────────────────────────────
SEED = 42
np.random.seed(SEED)
torch.manual_seed(SEED)
torch.use_deterministic_algorithms(False)


# ── Hyperparameters ────────────────────────────────────────────────────────────
LSTM_UNITS_1 = 64          # First LSTM layer hidden units
LSTM_UNITS_2 = 64          # Second LSTM layer hidden units
DENSE_UNITS = 32           # Dense layer hidden units
DROPOUT_RATE = 0.2         # Dropout between LSTM layers
LEARNING_RATE = 0.001
BATCH_SIZE = 32
EPOCHS = 50                # With early stopping, actual epochs may be fewer
PATIENCE = 8               # Early stopping patience
LR_PATIENCE = 4            # Reduce LR when val loss stops improving
LR_FACTOR = 0.5


def make_loader(X: np.ndarray, y: np.ndarray, shuffle: bool) -> DataLoader:
    """Wrap numpy arrays in a DataLoader of float32 tensors."""
    dataset = TensorDataset(
        torch.from_numpy(X).float(),
        torch.from_numpy(y).float(),
    )
    return DataLoader(dataset, batch_size=BATCH_SIZE, shuffle=shuffle)


def evaluate_loss(model, loader, criterion) -> tuple:
    """Return (MSE loss, MAE) for a loader, in scaled units."""
    model.eval()
    total_loss = 0.0
    total_mae = 0.0
    total_items = 0

    with torch.no_grad():
        for X_batch, y_batch in loader:
            preds = model(X_batch)
            loss = criterion(preds, y_batch)
            batch_size = X_batch.size(0)

            total_loss += loss.item() * batch_size
            total_mae += torch.mean(torch.abs(preds - y_batch)).item() * batch_size
            total_items += batch_size

    return total_loss / total_items, total_mae / total_items


def predict_scaled(model, loader) -> np.ndarray:
    """Run inference over a loader and return scaled predictions."""
    model.eval()
    outputs = []
    with torch.no_grad():
        for X_batch, _ in loader:
            outputs.append(model(X_batch).numpy())
    return np.concatenate(outputs) if outputs else np.array([])


def train_model():
    """Full training pipeline: preprocess -> build -> train -> evaluate -> save."""

    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(script_dir, '..', 'dataset', 'bus_data.csv')
    weights_dir = os.path.join(script_dir, 'weights')
    os.makedirs(weights_dir, exist_ok=True)

    # ── Step 1: Preprocess Data ────────────────────────────────────────────────
    print("=" * 60)
    print("STEP 1: DATA PREPROCESSING PIPELINE")
    print("=" * 60)
    X_train, X_test, y_train, y_test, scaler_X, scaler_y = preprocess_pipeline(
        csv_path, weights_dir
    )

    # ── Step 2: Build Model ────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("STEP 2: BUILDING PYTORCH LSTM MODEL")
    print("=" * 60)
    num_features = X_train.shape[2]
    model = build_model(num_features=num_features)

    print(f"\nModel: BusLSTMPredictor")
    print(f"Input shape: (batch, {X_train.shape[1]}, {num_features})")
    print(model)

    criterion = nn.MSELoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode='min', factor=LR_FACTOR, patience=LR_PATIENCE, min_lr=1e-6
    )

    train_loader = make_loader(X_train, y_train, shuffle=True)
    test_loader = make_loader(X_test, y_test, shuffle=False)
    # Evaluation loaders with fixed order, used for metrics after training
    train_eval_loader = make_loader(X_train, y_train, shuffle=False)

    # ── Step 3: Train ──────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("STEP 3: TRAINING")
    print("=" * 60)

    history = {'loss': [], 'val_loss': [], 'mae': [], 'val_mae': []}
    best_val_loss = float('inf')
    best_state = copy.deepcopy(model.state_dict())
    epochs_without_improvement = 0

    for epoch in range(EPOCHS):
        model.train()
        running_loss = 0.0
        running_mae = 0.0
        seen = 0

        for X_batch, y_batch in train_loader:
            optimizer.zero_grad()
            preds = model(X_batch)
            loss = criterion(preds, y_batch)
            loss.backward()
            optimizer.step()

            batch_size = X_batch.size(0)
            running_loss += loss.item() * batch_size
            running_mae += torch.mean(torch.abs(preds - y_batch)).item() * batch_size
            seen += batch_size

        train_loss = running_loss / seen
        train_mae = running_mae / seen
        val_loss, val_mae = evaluate_loss(model, test_loader, criterion)
        scheduler.step(val_loss)

        history['loss'].append(train_loss)
        history['mae'].append(train_mae)
        history['val_loss'].append(val_loss)
        history['val_mae'].append(val_mae)

        current_lr = optimizer.param_groups[0]['lr']
        print(
            f"Epoch {epoch + 1:3d}/{EPOCHS} | "
            f"loss {train_loss:.6f} | val_loss {val_loss:.6f} | "
            f"mae {train_mae:.6f} | val_mae {val_mae:.6f} | lr {current_lr:.1e}"
        )

        # Early stopping on validation loss
        if val_loss < best_val_loss - 1e-6:
            best_val_loss = val_loss
            best_state = copy.deepcopy(model.state_dict())
            epochs_without_improvement = 0
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= PATIENCE:
                print(f"Early stopping at epoch {epoch + 1}")
                break

    # Restore the weights from the epoch with the lowest validation loss
    model.load_state_dict(best_state)
    model.eval()

    # ── Step 4: Evaluate ───────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("STEP 4: MODEL EVALUATION")
    print("=" * 60)

    train_loss, train_mae = evaluate_loss(model, train_eval_loader, criterion)
    test_loss, test_mae = evaluate_loss(model, test_loader, criterion)

    print(f"\n--- Scaled Metrics ---")
    print(f"  Train  -> Loss (MSE): {train_loss:.6f}  |  MAE: {train_mae:.6f}")
    print(f"  Test   -> Loss (MSE): {test_loss:.6f}  |  MAE: {test_mae:.6f}")

    # ── Inverse-transform to original scale for human-readable metrics ─────────
    train_preds = predict_scaled(model, train_eval_loader)
    test_preds = predict_scaled(model, test_loader)

    train_preds_orig = scaler_y.inverse_transform(train_preds.reshape(-1, 1)).flatten()
    train_actuals_orig = scaler_y.inverse_transform(y_train.reshape(-1, 1)).flatten()
    test_preds_orig = scaler_y.inverse_transform(test_preds.reshape(-1, 1)).flatten()
    test_actuals_orig = scaler_y.inverse_transform(y_test.reshape(-1, 1)).flatten()

    train_mae_orig = np.mean(np.abs(train_preds_orig - train_actuals_orig))
    test_mae_orig = np.mean(np.abs(test_preds_orig - test_actuals_orig))
    test_rmse_orig = np.sqrt(np.mean((test_preds_orig - test_actuals_orig) ** 2))
    test_mse_orig = np.mean((test_preds_orig - test_actuals_orig) ** 2)

    # R² score (coefficient of determination)
    ss_res = np.sum((test_actuals_orig - test_preds_orig) ** 2)
    ss_tot = np.sum((test_actuals_orig - np.mean(test_actuals_orig)) ** 2)
    r2_score = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0

    print(f"\n--- Original Scale Metrics (minutes) ---")
    print(f"  Train  MAE:   {train_mae_orig:.2f} min")
    print(f"  Test   MAE:   {test_mae_orig:.2f} min")
    print(f"  Test   RMSE:  {test_rmse_orig:.2f} min")
    print(f"  Test   MSE:   {test_mse_orig:.2f}")
    print(f"  Test   R²:    {r2_score:.4f}")

    # ── Show sample predictions ────────────────────────────────────────────────
    print(f"\n--- Sample Predictions (first 10 test samples) ---")
    print(f"  {'Actual':>10s}  {'Predicted':>10s}  {'Error':>10s}")
    for i in range(min(10, len(test_actuals_orig))):
        actual = test_actuals_orig[i]
        pred = test_preds_orig[i]
        err = pred - actual
        print(f"  {actual:10.2f}  {pred:10.2f}  {err:+10.2f}")

    # ── Step 5: Save Artifacts ─────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("STEP 5: SAVING MODEL AND METRICS")
    print("=" * 60)

    model_path = os.path.join(weights_dir, 'bus_lstm_model.pt')
    save_model(model, model_path, extra={
        'features': FEATURES,
        'seq_length': SEQ_LENGTH,
        'framework': 'pytorch',
        'test_mae_minutes': float(test_mae_orig),
        'test_rmse_minutes': float(test_rmse_orig),
        'test_r2': float(r2_score),
    })
    print(f"  Model saved: {model_path}")

    # ── Loss Curves Plot ───────────────────────────────────────────────────────
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))

    # Plot 1: Loss curves
    axes[0].plot(history['loss'], label='Train Loss', linewidth=2)
    axes[0].plot(history['val_loss'], label='Validation Loss', linewidth=2)
    axes[0].set_xlabel('Epoch')
    axes[0].set_ylabel('Loss (MSE)')
    axes[0].set_title('Training & Validation Loss')
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    # Plot 2: MAE curves
    axes[1].plot(history['mae'], label='Train MAE', linewidth=2)
    axes[1].plot(history['val_mae'], label='Validation MAE', linewidth=2)
    axes[1].set_xlabel('Epoch')
    axes[1].set_ylabel('MAE')
    axes[1].set_title('Training & Validation MAE')
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)

    # Plot 3: Prediction vs Actual scatter
    axes[2].scatter(test_actuals_orig, test_preds_orig, alpha=0.4, s=15, edgecolors='none')
    min_val = min(test_actuals_orig.min(), test_preds_orig.min())
    max_val = max(test_actuals_orig.max(), test_preds_orig.max())
    axes[2].plot([min_val, max_val], [min_val, max_val], 'r--', linewidth=2, label='Perfect prediction')
    axes[2].set_xlabel('Actual (min)')
    axes[2].set_ylabel('Predicted (min)')
    axes[2].set_title(f'Predicted vs Actual (R2={r2_score:.4f})')
    axes[2].legend()
    axes[2].grid(True, alpha=0.3)

    plt.tight_layout()
    loss_graph_path = os.path.join(weights_dir, 'training_report.png')
    plt.savefig(loss_graph_path, dpi=150)
    plt.close()
    print(f"  Training report saved: {loss_graph_path}")

    # ── Summary ────────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("TRAINING COMPLETE")
    print("=" * 60)
    print(f"  Total epochs run: {len(history['loss'])}")
    print(f"  Best val_loss:    {best_val_loss:.6f}")
    print(f"  Test MAE:         {test_mae_orig:.2f} minutes")
    print(f"  Test RMSE:        {test_rmse_orig:.2f} minutes")
    print(f"  Test R²:          {r2_score:.4f}")
    print(f"\nArtifacts saved to: {weights_dir}/")

    return model


if __name__ == "__main__":
    train_model()
