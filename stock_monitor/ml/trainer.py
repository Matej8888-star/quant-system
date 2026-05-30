"""Walk-forward training loop with rolling time-series cross-validation."""
import pickle
from datetime import datetime
from pathlib import Path

import pandas as pd

from qlib.data.dataset.handler import DataHandlerLP

from stock_monitor.core.config import MODEL_DIR, init_qlib
from stock_monitor.ml.handler import AkshareHandler
from stock_monitor.ml.registry import MODEL_REGISTRY


def run_walkforward(
    model_name: str = "lgbm",
    label: list | None = None,
    train_period: int = 504,
    valid_period: int = 126,
    test_period: int = 63,
    roll_frequency: int = 63,
    start_date: str = "2020-01-01",
    end_date: str | None = None,
    top_k: int = 50,
):
    """Walk-forward training with rolling windows.

    Args:
        model_name: key in MODEL_REGISTRY ('lgbm' or 'ridge').
        label: label config, defaults to LABEL_R5 only.
        train_period: training window in trading days (~2 years).
        valid_period: validation window (~6 months).
        test_period: test window (~3 months).
        roll_frequency: how often to roll forward (~quarterly).
        start_date: overall start date.
        end_date: overall end date (defaults to today).
        top_k: number of top-predicted stocks to output per test date.

    Returns:
        dict with keys: predictions, models, metrics
    """
    init_qlib()
    from qlib.data import D

    if label is None:
        label = (
            ["Ref($close, -5)/$close - 1"],
            ["LABEL_R5"],
        )

    if end_date is None:
        end_date = datetime.now().strftime("%Y-%m-%d")

    model_cfg = MODEL_REGISTRY[model_name]
    calendar = list(D.calendar(start_time=start_date, end_time=end_date))

    all_predictions = []
    saved_models = []
    current = 0

    while current + train_period + valid_period + test_period <= len(calendar):
        train_start = calendar[current]
        train_end = calendar[current + train_period - 1]
        valid_start = calendar[current + train_period]
        valid_end = calendar[current + train_period + valid_period - 1]
        test_start = calendar[current + train_period + valid_period]
        test_end = calendar[current + train_period + valid_period + test_period - 1]

        print(f"\n--- Window: train [{train_start}, {train_end}] "
              f"valid [{valid_start}, {valid_end}] test [{test_start}, {test_end}] ---")

        handler = AkshareHandler(
            instruments="all",
            start_time=train_start,
            end_time=test_end,
            label=label,
        )

        segments = {
            "train": (train_start, train_end),
            "valid": (valid_start, valid_end),
            "test": (test_start, test_end),
        }

        from qlib.data.dataset import DatasetH
        dataset = DatasetH(handler, segments=segments)

        model = model_cfg["class"](**model_cfg["params"])
        model.fit(dataset)

        # Compute IC metrics for this window
        try:
            from stock_monitor.ml.evaluation import compute_ic
            test_labels = dataset.prepare("test", col_set="label", data_key=DataHandlerLP.DK_R)
            if test_labels is not None:
                ic_metrics = compute_ic(pred, test_labels)
            else:
                ic_metrics = {"ic": 0, "icir": 0, "rank_ic": 0}
        except Exception:
            ic_metrics = {"ic": 0, "icir": 0, "rank_ic": 0}

        try:
            pred = model.predict(dataset, segment="test")
        except Exception:
            pred = model.predict(dataset)

        if isinstance(pred, pd.Series):
            pred = pred.reset_index()
            pred.columns = ["datetime", "instrument", "score"]
        elif isinstance(pred, pd.DataFrame):
            if "score" not in pred.columns:
                pred["score"] = pred.iloc[:, -1]
        else:
            pred_np = pred
            pred = pd.DataFrame({"score": pred_np.ravel()})

        all_predictions.append(pred)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = MODEL_DIR / model_name / "walkforward" / timestamp
        save_path.mkdir(parents=True, exist_ok=True)
        with open(save_path / f"window_{len(saved_models)}.pkl", "wb") as f:
            pickle.dump(model, f)
        saved_models.append(str(save_path))

        current += roll_frequency

    print(f"\nCompleted {len(saved_models)} walk-forward windows.")

    return {
        "predictions": all_predictions,
        "models": saved_models,
        "metrics": {"windows": len(saved_models), "last_ic": ic_metrics},
    }
