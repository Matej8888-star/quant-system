"""CLI for data management, training, and backtesting."""
import argparse


def _get_kline(source: str, max_stocks: int | None = None):
    if source == "baostock":
        from quant.baostock_reader import fetch_all_kline
    else:
        from quant.data_reader import fetch_all_kline
    data = fetch_all_kline()
    if max_stocks and len(data) > max_stocks:
        keys = sorted(data.keys())[:max_stocks]
        data = {k: data[k] for k in keys}
    return data


def cmd_convert(args):
    from quant.qlib_converter import convert_all
    kline = _get_kline(args.source, args.max_stocks)
    convert_all(kline)


def cmd_update(args):
    from quant.qlib_converter import update
    update(days=args.days)


def cmd_train(args):
    from quant.models.trainer import run_walkforward

    label = None
    if args.label:
        label = (
            [f"Ref($close, -{args.horizon})/$close - 1"],
            [args.label],
        )

    result = run_walkforward(
        model_name=args.model,
        label=label,
        start_date=args.start,
        end_date=args.end,
        top_k=args.top_k,
    )
    print(f"Training complete. {len(result['predictions'])} windows.")


def cmd_backtest(args):
    from quant.backtest.runner import run_backtest
    import pickle

    pred_path = args.pred
    if pred_path:
        with open(pred_path, "rb") as f:
            pred_data = pickle.load(f)
        pred_dfs = pred_data if isinstance(pred_data, list) else [pred_data]
    else:
        print("No prediction file provided. Run 'train' first.")
        return

    run_backtest(
        pred_dfs=pred_dfs,
        top_k=args.top_k,
        benchmark_code=args.benchmark,
        cost=args.cost,
    )


def main():
    parser = argparse.ArgumentParser(description="Stock Monitor CLI")
    sub = parser.add_subparsers(dest="command")

    p_convert = sub.add_parser("convert", help="Full bulk conversion to Qlib format")
    p_convert.add_argument("--source", choices=["akshare", "baostock"], default="baostock")
    p_convert.add_argument("--max-stocks", type=int, default=None)

    p_update = sub.add_parser("update", help="Incremental update")
    p_update.add_argument("--days", type=int, default=5)

    p_train = sub.add_parser("train", help="Walk-forward training")
    p_train.add_argument("--model", choices=["lgbm", "ridge"], default="lgbm")
    p_train.add_argument("--label", default="LABEL_R5")
    p_train.add_argument("--horizon", type=int, default=5)
    p_train.add_argument("--start", default="2022-01-01")
    p_train.add_argument("--end", default=None)
    p_train.add_argument("--top_k", type=int, default=50)

    p_backtest = sub.add_parser("backtest", help="Run backtest")
    p_backtest.add_argument("--pred", default=None)
    p_backtest.add_argument("--top_k", type=int, default=30)
    p_backtest.add_argument("--benchmark", default="000300.SH")
    p_backtest.add_argument("--cost", type=float, default=0.0003)

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return

    {"convert": cmd_convert, "update": cmd_update,
     "train": cmd_train, "backtest": cmd_backtest}[args.command](args)


if __name__ == "__main__":
    main()
