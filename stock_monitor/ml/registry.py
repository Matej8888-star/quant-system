"""Model registry: available models and their default hyperparameters."""
from qlib.contrib.model.gbdt import LGBModel
from qlib.contrib.model.linear import Ridge

MODEL_REGISTRY = {
    "ridge": {
        "class": Ridge,
        "params": {"alpha": 1.0},
        "description": "Ridge regression baseline",
    },
    "lgbm": {
        "class": LGBModel,
        "params": {
            "num_leaves": 64,
            "learning_rate": 0.05,
            "n_estimators": 500,
            "early_stopping_rounds": 50,
            "n_jobs": 1,
        },
        "description": "LightGBM gradient boosting",
    },
}
