"""Custom Qlib DataHandlerLP for A-stock features sourced from akshare."""
from qlib.data.dataset.handler import DataHandlerLP
from qlib.data.dataset.loader import QlibDataLoader


class AkshareHandler(DataHandlerLP):
    """DataHandler with ~23 Alpha158-style features and multi-horizon labels.

    Features cover: prices, returns, moving averages, volatility, volume,
    price range, RSI, and turnover characteristics.

    Labels: 1-day, 5-day, and 21-day forward returns.
    """

    @staticmethod
    def get_feature_config():
        return (
            [
                "$close", "$open", "$high", "$low", "$volume", "$amount", "$vwap",
                "Ref($close, -1)/$close - 1",
                "Mean(Ref($close, -1)/$close - 1, 5)",
                "Std(Ref($close, -1)/$close - 1, 5)",
                "($close - Mean($close, 5)) / $close",
                "($close - Mean($close, 10)) / $close",
                "($close - Mean($close, 20)) / $close",
                "($close - Mean($close, 60)) / $close",
                "Std($close, 20) / Mean($close, 20)",
                "$volume / Mean($volume, 5)",
                "$volume / Mean($volume, 20)",
                "($high - $low) / $close",
                "($high - $low) / ($high + $low) * 2",
                "($close - $low) / ($high - $low + 1e-8)",
                "$amount / $volume / $close",
                "Max($close - Ref($close, -1), 0)",
                "Max(Ref($close, -1) - $close, 0)",
                "Mean(Max($close - Ref($close, -1), 0), 14) / "
                "(Mean(Max($close - Ref($close, -1), 0), 14) + "
                "Mean(Max(Ref($close, -1) - $close, 0), 14) + 1e-8)",
            ],
            [
                "FEAT_CLOSE", "FEAT_OPEN", "FEAT_HIGH", "FEAT_LOW",
                "FEAT_VOLUME", "FEAT_AMOUNT", "FEAT_VWAP",
                "FEAT_RET1", "FEAT_RET5_MA", "FEAT_RET5_STD",
                "FEAT_MA5", "FEAT_MA10", "FEAT_MA20", "FEAT_MA60",
                "FEAT_CV20", "FEAT_VOL_MA5", "FEAT_VOL_MA20",
                "FEAT_RANGE", "FEAT_RANGE_NORM", "FEAT_POSITION",
                "FEAT_AVG_PRICE", "FEAT_UP", "FEAT_DOWN", "FEAT_RSI",
            ],
        )

    @staticmethod
    def get_label_config():
        return (
            [
                "Ref($close, -1)/$close - 1",
                "Ref($close, -5)/$close - 1",
                "Ref($close, -21)/$close - 1",
            ],
            ["LABEL_R1", "LABEL_R5", "LABEL_R21"],
        )

    def __init__(
        self,
        instruments: str | list = "all",
        start_time: str | None = None,
        end_time: str | None = None,
        label: list | None = None,
        **kwargs,
    ):
        feature_config = self.get_feature_config()
        label_config = label or self.get_label_config()

        data_loader = {
            "class": "QlibDataLoader",
            "kwargs": {
                "config": {
                    "feature": feature_config,
                    "label": label_config,
                },
            },
        }

        self._learn_processors = kwargs.pop("learn_processors", [
            {"class": "DropnaLabel"},
            {"class": "CSZScoreNorm", "kwargs": {"fields_group": "label"}},
        ])
        self._infer_processors = kwargs.pop("infer_processors", [
            {"class": "Fillna", "kwargs": {"fields_group": "feature"}},
            {"class": "CSZScoreNorm", "kwargs": {"fields_group": "feature"}},
        ])

        super().__init__(
            instruments=instruments,
            start_time=start_time,
            end_time=end_time,
            data_loader=data_loader,
            learn_processors=self._learn_processors,
            infer_processors=self._infer_processors,
            **kwargs,
        )
