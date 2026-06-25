# -*- coding: utf-8 -*-
"""Chokepoint parameter sensitivity test.

Tests key thresholds at +/-10%/20% to find signal bottleneck.
"""
import sys, os, json, time
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd
from src.data_layer.api import DataAPI
from src.strategies.chokepoint import ChokepointStrategy

api = DataAPI()
today = datetime.now().strftime('%Y%m%d')

# ── Load all stocks with data ──
print('Loading stock universe...')
files = sorted(os.listdir('E:/quant_data/raw/1d'))
codes = sorted(set(f.split('_')[0] for f in files
                   if f.endswith('_1d.csv')
                   and not f.split('_')[0].startswith(('8','4','9','2'))))[:500]
print('  {} stocks'.format(len(codes)))

# Load daily data for all codes
all_data = {}
for c in codes:
    try:
        df = api.get_daily_data(c, '20250101', '20250612')
        if len(df) >= 20: all_data[c] = df
    except: pass
print('  {} with data'.format(len(all_data)))

# ── Baseline: run Chokepoint on all stocks ──
print('\n=== BASELINE ===')
base = ChokepointStrategy()
baseline_signals = []
for code, df in all_data.items():
    sigs = base.scan({code: df})
    for s in sigs:
        baseline_signals.append({'code': code, 'score': s.score, 'grade': base.grade_map(s.score)})
print('  Baseline signals: {}'.format(len(baseline_signals)))
if baseline_signals:
    grades = {}
    for s in baseline_signals:
        grades[s['grade']] = grades.get(s['grade'], 0) + 1
    print('  Grade distribution: {}'.format(grades))

# ── Sensitivity: vary key thresholds ──
# The chokepoint_score thresholds are hardcoded in the scoring method.
# We test by modifying the scoring function directly.

def test_scoring(financial, rank, gm_floor=0.10, roe_floor=0.05, rg_floor=0,
                 rank_s_weight=1.0):
    """Variant of chokepoint_score with adjustable thresholds."""
    score = 0.0
    gm = financial['gross_margin']
    if pd.isna(gm) or gm <= 0: gm = 0.20

    if gm >= 0.40:       score += 30
    elif gm >= 0.30:     score += 25
    elif gm >= 0.20:     score += 20
    elif gm >= gm_floor: score += 10

    roe = financial['roe']
    if roe >= 0.20:      score += 25
    elif roe >= 0.15:    score += 20
    elif roe >= 0.10:    score += 15
    elif roe >= roe_floor: score += 10

    rg = financial['revenue_growth']
    if rg >= 0.30:       score += 20
    elif rg >= 0.20:     score += 15
    elif rg >= 0.10:     score += 10
    elif rg >= rg_floor: score += 5

    rank_score = 25 * rank_s_weight
    if rank >= 0.90:      score += rank_score
    elif rank >= 0.70:    score += rank_score * 0.8
    elif rank >= 0.50:    score += rank_score * 0.6
    elif rank >= 0.20:    score += rank_score * 0.4
    else:                 score += rank_score * 0.2

    return round(score, 1)


# Test: scan with adjustable params
def scan_with_params(strategy, data, gm_floor=0.10, roe_floor=0.05,
                     rg_floor=0, rank_mult=1.0, min_score=55):
    """Scan all stocks with adjusted scoring parameters."""
    signals = []
    for code, df in data.items():
        fin = strategy.fetch_financial(code)
        if fin is None: continue
        rank = strategy.industry_rank(code)
        score = test_scoring(fin, rank, gm_floor, roe_floor, rg_floor, rank_mult)
        if score >= min_score:
            grade = strategy.grade_map(score)
            signals.append({'code': code, 'score': score, 'grade': grade})
    return signals


print('\n=== SENSITIVITY TESTS ===')
results = []
strategy = ChokepointStrategy()

test_configs = [
    # (label, gm_floor, roe_floor, rg_floor, rank_mult, min_score)
    ('BASELINE', 0.10, 0.05, 0, 1.0, 55),
    ('GM_080x (gm>=8%)', 0.08, 0.05, 0, 1.0, 55),
    ('GM_120x (gm>=12%)', 0.12, 0.05, 0, 1.0, 55),
    ('ROE_080x (roe>=4%)', 0.10, 0.04, 0, 1.0, 55),
    ('ROE_120x (roe>=6%)', 0.10, 0.06, 0, 1.0, 55),
    ('RG_INCLUDE_0 (rg>=0)', 0.10, 0.05, 0, 1.0, 55),
    ('RANK_080x (rank*0.8)', 0.10, 0.05, 0, 0.8, 55),
    ('RANK_120x (rank*1.2)', 0.10, 0.05, 0, 1.2, 55),
    ('MIN_SCORE_45', 0.10, 0.05, 0, 1.0, 45),
    ('MIN_SCORE_65', 0.10, 0.05, 0, 1.0, 65),
    ('RELAX_ALL', 0.05, 0.03, -0.05, 1.2, 45),
    ('TIGHT_ALL', 0.15, 0.08, 0.05, 0.8, 65),
]

for label, gm, roe, rg, rm, ms in test_configs:
    t0 = time.time()
    sigs = scan_with_params(strategy, all_data, gm, roe, rg, rm, ms)
    grades = {}
    for s in sigs:
        grades[s['grade']] = grades.get(s['grade'], 0) + 1
    elapsed = time.time() - t0
    results.append({
        'label': label, 'gm_floor': gm, 'roe_floor': roe, 'rg_floor': rg,
        'rank_mult': rm, 'min_score': ms, 'signal_count': len(sigs),
        'grades': grades, 'elapsed_s': round(elapsed, 1),
    })
    print('  {}: {} signals ({}), {:.1f}s'.format(label, len(sigs), grades, elapsed))

# ── Output ──
os.makedirs('reports', exist_ok=True)
with open('reports/chokepoint_sensitivity_{}.json'.format(today), 'w') as f:
    json.dump({'baseline_signals': len(baseline_signals), 'tests': results}, f, ensure_ascii=False, indent=2)

# ── Human-readable report ──
lines = [
    '=' * 55,
    'Chokepoint Parameter Sensitivity Report',
    '=' * 55,
    'Date: {} | Stocks: {} | Baseline signals: {}'.format(today, len(all_data), len(baseline_signals)),
    '',
    'Param variations:',
]
for r in results:
    lines.append('  {:<25} {:>4} signals  (gm>={:.0f}% roe>={:.0f}% rg>={:.0f} rank*{:.1f} ms>={:.0f})'.format(
        r['label'], r['signal_count'],
        r['gm_floor']*100, r['roe_floor']*100, r['rg_floor']*100,
        r['rank_mult'], r['min_score']))

# Diagnosis
base_count = results[0]['signal_count']
relax_count = [r for r in results if 'RELAX' in r['label']][0]['signal_count']
tight_count = [r for r in results if 'TIGHT' in r['label']][0]['signal_count']
max_count = max(r['signal_count'] for r in results)
max_label = [r['label'] for r in results if r['signal_count'] == max_count][0]

conclusion = []
if base_count == 0:
    conclusion.append('Today 0 signals: THRESHOLD TOO STRICT (not market-driven)')
    conclusion.append('Best relax config: {} → {} signals'.format(max_label, max_count))
else:
    conclusion.append('Signals present: baseline={}'.format(base_count))

conclusion.append('Signal range: {} (tight={}) to {} (relax_{})'.format(tight_count, tight_count, max_count, max_label))
conclusion.append('Recommendation: {}'.format(
    'Relax ROE floor to 0.04 and min_score to 45' if base_count < 10 else 'Keep baseline'))
lines.extend(['', 'Diagnosis:'] + conclusion)

report = '\n'.join(lines)
print('\n' + report)
with open('reports/chokepoint_sensitivity_{}.txt'.format(today), 'w') as f:
    f.write(report)
print('\nSaved: reports/chokepoint_sensitivity_{}.json/txt'.format(today))
