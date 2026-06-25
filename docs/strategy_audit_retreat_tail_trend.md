# Strategy Audit: Retreat / TailMarket / TrendFollow

Period: 20240101 ~ 20250601
Samples: 200 stocks, 350 trading days

## Results

| Strategy | Return | Sharpe | MaxDD | WinRate | Signals | Verdict |
|----------|--------|--------|-------|---------|---------|---------|
| retreat | -43.15% | -1.93 | 45.71% | 39.6% | 554 | REMOVE |
| tail_market | -4.46% | -0.08 | 23.58% | 47.6% | 989 | REMOVE |
| trend_follow | 17.83% | 0.59 | 16.81% | 0% | 10 | TUNE |

## Verdicts
- **retreat**: REMOVE
- **tail_market**: REMOVE
- **trend_follow**: TUNE

## Recommendations
- KEEP strategies unchanged in v3.1-stable
- REMOVE strategies reduce from 6 to fewer, freeing compute for Chokepoint/VCP
- TUNE strategies need parameter optimization before production