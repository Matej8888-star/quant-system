"""VCP Recall v3 — test after deep parameter optimization.

Run: python tests/test_strategies/test_vcp_recall_v3.py
"""
import sys, os, json, random
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import pandas as pd
from datetime import datetime
from src.data_layer.api import DataAPI
from src.strategies.vcp import VCPStrategy

N_SAMPLE = 300

api = DataAPI()
strat = VCPStrategy()

# ── Load sample ──
files = sorted(os.listdir('E:/quant_data/raw/1d/'))
codes = sorted(set(f.split('_')[0] for f in files if f.endswith('_1d.csv')))
random.seed(42)
sample = random.sample(codes, min(N_SAMPLE, len(codes)))

results = []
stage_breakdown = {'prefilter': 0, 'no_cup': 0, 'no_handle': 0, 'scored': 0}
false_positives = []  # Stocks passing cup but might be false

for code in sample:
    try:
        df = api.get_daily_data(code, '20240101', '20260611')
        if df is None or len(df) < 20:
            continue

        pf = strat._prefilter(code, df)
        if not pf:
            stage_breakdown['prefilter'] += 1
            results.append({'code': code, 'stage': 'prefilter_fail', 'score': 0})
            continue

        cup = strat.find_cup(df)
        if cup is None:
            stage_breakdown['no_cup'] += 1
            results.append({'code': code, 'stage': 'no_cup', 'score': 0,
                           'close': float(df['close_price'].iloc[-1])})
            continue

        handle = strat.find_handle(df, cup)
        if handle is None:
            stage_breakdown['no_handle'] += 1
            results.append({'code': code, 'stage': 'no_handle', 'score': 0})
            continue

        score = strat.vcp_score(cup, handle, df.iloc[-1])
        stage_breakdown['scored'] += 1
        results.append({
            'code': code, 'stage': 'scored', 'score': score,
            'decline': round(cup['decline_pct'] * 100, 1),
            'contractions': len(handle['contractions']),
            'close': float(df['close_price'].iloc[-1]),
        })

        # Flag high-decline cups for manual review
        if abs(cup['decline_pct']) > 0.35:
            false_positives.append(code)

    except Exception as e:
        results.append({'code': code, 'stage': 'error', 'score': 0})

# ── Stats ──
total = len(results)
passed = stage_breakdown['scored']
recall = passed / total * 100 if total > 0 else 0
cup_rate = (passed + stage_breakdown['no_handle']) / total * 100 if total > 0 else 0

report = {
    'date': datetime.now().strftime('%Y%m%d'),
    'sample_size': total,
    'prefilter_pass': total - stage_breakdown['prefilter'],
    'cup_detected': passed + stage_breakdown['no_handle'],
    'full_pipeline': passed,
    'recall_pct': round(recall, 1),
    'cup_rate_pct': round(cup_rate, 1),
    'stage_breakdown': stage_breakdown,
    'false_positive_flags': len(false_positives),
    'parameter_changes': [
        'cup_window: 30→20 bars',
        'V-shape std: 0.05→0.10',
        'cup_volume: 0.5→0.6',
        'handle_volume: 0.75→0.85',
        'breakout_vol: 1.5/1.2/1.0→1.3/1.1/0.9',
        'decline_range: 18→10% min',
    ],
}

# ── Output ──
print(f"\n{'='*55}")
print(f"VCP Recall v3 Report")
print(f"{'='*55}")
print(f"Sample: {total}")
print(f"Prefilter pass: {total - stage_breakdown['prefilter']} ({(total-stage_breakdown['prefilter'])/total*100:.1f}%)")
print(f"Cup detected: {passed + stage_breakdown['no_handle']} ({cup_rate:.1f}%)")
print(f"Full pipeline: {passed} ({recall:.1f}%)")
print(f"Target 50%+: {'MET' if recall >= 50 else 'BELOW'} (actual {recall:.1f}%)")
print(f"False positive risk: {len(false_positives)} high-decline cups")
print(f"\nStage breakdown: {stage_breakdown}")
print(f"\nTop 10 by score:")
scored = sorted([r for r in results if r['stage'] == 'scored'], key=lambda x: -x['score'])[:10]
for r in scored:
    print(f"  {r['code']}: {r['score']:.1f} pts decline={r.get('decline',0)}% cnt={r.get('contractions',0)}")

# Save report
with open('reports/recall_report_20260612.json', 'w') as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

# Save failed stock details for manual review
failed = [r for r in results if r['stage'] in ('no_cup', 'no_handle')]
if failed:
    pd.DataFrame(failed).to_csv('reports/vcp_failed_stocks_v3.csv', index=False)
    print(f"\nFailed stocks saved: reports/vcp_failed_stocks_v3.csv ({len(failed)} stocks)")

print(f"\nSaved: reports/recall_report_20260612.json")
