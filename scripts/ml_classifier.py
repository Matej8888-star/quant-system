"""ML classifier: can post-breakout micro-features predict winners within filtered signals?"""
import pickle, time
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import accuracy_score, precision_score, recall_score
from sklearn.preprocessing import StandardScaler

t0 = time.time()
print("Loading...")
events = pd.read_pickle('quant/cache/signal_events.pkl')
events = events[(events['turnover'] > 0) & (events['atr_pct'] > 0)].copy()
with open('quant/cache/kline_all_bs.pkl', 'rb') as f:
    all_data = pickle.load(f)
with open('quant/cache/stock_meta.pkl', 'rb') as f:
    meta = pickle.load(f)

# ── Apply tech filter to get the 418 candidate pool ──
tech_ok = (
    (events['market_cap'] >= 30) & (events['market_cap'] < 300) &
    (events['box_amp'] >= 12) & (events['box_amp'] <= 35) &
    (events['vol_ratio'] >= 1.0) & (events['vol_ratio'] < 2.5) &
    (events['breakout_gain'] >= 3.0) & (events['breakout_gain'] < 8.0) &
    (events['turnover'] >= 1.0) & (events['turnover'] < 8.0) &
    (events['pb_quality'] == 'ideal') &
    (events['regime'].isin(['sideways', 'bear']))
)
pool = events[tech_ok].copy()
print(f"Filtered pool: {len(pool)} signals")

# ── Extract detailed post-breakout features from raw kline ──
print("Extracting day-by-day post-breakout features...")
features = []
labels = []

for _, ev in pool.iterrows():
    code = ev['code']; entry_date = str(ev['date']); entry_px = ev['entry_price']
    df = all_data.get(code)
    if df is None: continue
    df = df.copy(); df['date'] = df['date'].astype(str)
    matches = df[df['date'] == entry_date]
    if matches.empty: continue
    ei = matches.index[0]
    n = len(df)

    close = df['close'].values; high = df['high'].values
    low = df['low'].values; open_p = df['open'].values; volume = df['volume'].values

    def g(arr, offset):
        idx = ei + offset
        return arr[idx] if 0 <= idx < n else np.nan

    # Day-by-day returns
    r1 = (g(close,1)-entry_px)/entry_px*100
    r2 = (g(close,2)-entry_px)/entry_px*100
    r3 = (g(close,3)-entry_px)/entry_px*100
    r5 = (g(close,5)-entry_px)/entry_px*100

    # Volume ratios (day N / entry day)
    vol0 = g(volume,0)
    v1 = g(volume,1)/vol0 if vol0>0 else np.nan
    v2 = g(volume,2)/vol0 if vol0>0 else np.nan
    v3 = g(volume,3)/vol0 if vol0>0 else np.nan
    v123_avg = np.nanmean([v1,v2,v3])

    # Intraday ranges
    def intraday(offset):
        h = g(high,offset); l = g(low,offset); c = g(close,offset)
        return (h-l)/c*100 if not np.isnan(h) and c>0 else np.nan

    ir0 = intraday(0); ir1 = intraday(1); ir2 = intraday(2)

    # Close positions (close-low)/(high-low)
    def close_pos(offset):
        h=g(high,offset); l=g(low,offset); c=g(close,offset)
        return (c-l)/(h-l) if h>l else 0.5

    cp0=close_pos(0); cp1=close_pos(1); cp2=close_pos(2)

    # Gap: day N open vs day N-1 close
    gap1 = (g(open_p,1)-g(close,0))/g(close,0)*100 if g(close,0)>0 else 0
    gap2 = (g(open_p,2)-g(close,1))/g(close,1)*100 if g(close,1)>0 else 0

    # Max adverse in first 3 days
    lows_3d = [g(low,j) for j in range(1,4)]
    lows_3d = [l for l in lows_3d if not np.isnan(l)]
    max_adv3 = (min(lows_3d)-entry_px)/entry_px*100 if lows_3d else -10

    # Max favorable in first 3 days
    highs_3d = [g(high,j) for j in range(1,4)]
    highs_3d = [h for h in highs_3d if not np.isnan(h)]
    max_fav3 = (max(highs_3d)-entry_px)/entry_px*100 if highs_3d else 10

    # Prev day features
    prev_ret_5d = (g(close,-1)-g(close,-6))/g(close,-6)*100 if not np.isnan(g(close,-1)) and not np.isnan(g(close,-6)) and g(close,-6)>0 else 0

    feat = [
        ev['market_cap'], ev['box_amp'], ev['vol_ratio'], ev['breakout_gain'],
        ev['turnover'], ev['atr_pct'],
        r1, r2, r3, r5,
        v1, v2, v3, v123_avg,
        ir0, ir1, ir2, cp0, cp1, cp2,
        gap1, gap2, max_adv3, max_fav3, prev_ret_5d
    ]

    if any(np.isnan(f) for f in feat):
        continue

    features.append(feat)
    labels.append(1 if ev['fwd_10d'] > 0 else 0)

X = np.array(features)
y = np.array(labels)
print(f"Valid samples: {len(X)}, winners: {y.sum()} ({y.mean()*100:.1f}%)")

feature_names = ['mcap','box_amp','vol_ratio','break_gain','turnover','atr_pct',
    'ret_d1','ret_d2','ret_d3','ret_d5',
    'vol_d1','vol_d2','vol_d3','vol_avg123',
    'intra_d0','intra_d1','intra_d2',
    'close_pos0','close_pos1','close_pos2',
    'gap_d1','gap_d2','max_adv3','max_fav3','prev_ret5d']

# ── Time-series cross-validation ──
print("\n" + "="*80)
print("TIME-SERIES CROSS-VALIDATION (preserving temporal order)")
print("="*80)

tscv = TimeSeriesSplit(n_splits=5)
models = {
    'LogisticRegression': LogisticRegression(max_iter=1000, C=0.1),
    'RandomForest': RandomForestClassifier(n_estimators=100, max_depth=5, min_samples_leaf=10, random_state=42),
    'GradientBoosting': GradientBoostingClassifier(n_estimators=100, max_depth=3, learning_rate=0.05, random_state=42),
}

for name, model in models.items():
    scores = []
    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        X_train, X_test = X[train_idx], X[test_idx]
        y_train, y_test = y[train_idx], y[test_idx]

        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)

        model.fit(X_train_s, y_train)
        y_pred = model.predict(X_test_s)
        acc = accuracy_score(y_test, y_pred)
        prec = precision_score(y_test, y_pred, zero_division=0)
        rec = recall_score(y_test, y_pred, zero_division=0)
        scores.append({'fold': fold, 'acc': acc, 'prec': prec, 'rec': rec, 'n_test': len(y_test), 'wr_pred': y_pred.mean()})

    print(f"\n{name}:")
    for s in scores:
        print(f"  Fold {s['fold']}: acc={s['acc']:.3f} prec={s['prec']:.3f} rec={s['rec']:.3f} pred_wr={s['wr_pred']*100:.0f}% (n={s['n_test']})")
    print(f"  Avg: acc={np.mean([s['acc'] for s in scores]):.3f} prec={np.mean([s['prec'] for s in scores]):.3f} rec={np.mean([s['rec'] for s in scores]):.3f}")

# ── Feature importance ──
print("\n" + "="*80)
print("FEATURE IMPORTANCE (RandomForest)")
print("="*80)
rf = RandomForestClassifier(n_estimators=200, max_depth=5, min_samples_leaf=10, random_state=42)
rf.fit(X, y)
importances = sorted(zip(feature_names, rf.feature_importances_), key=lambda x: x[1], reverse=True)
for name, imp in importances[:15]:
    bar = '#' * int(imp * 200)
    print(f"  {name:<20s} {imp:.4f} {bar}")

# ── Test: if we filter by top features, what's the outcome? ──
print("\n" + "="*80)
print("TOP FEATURE FILTERING (threshold sweep)")
print("="*80)

# Use the strongest predictive features for filtering
X_df = pd.DataFrame(X, columns=feature_names)
X_df['is_winner'] = y

# Test single best features as filters
for feat, direction in [('ret_d1', '>'), ('max_adv3', '>'), ('vol_avg123', '>'), ('ret_d2', '>')]:
    print(f"\n  Feature: {feat} {direction} threshold:")
    for thresh in np.percentile(X_df[feat], [30, 40, 50, 60, 70, 80]):
        if direction == '>':
            sub = X_df[X_df[feat] > thresh]
        else:
            sub = X_df[X_df[feat] < thresh]
        if len(sub) >= 20:
            wr = sub['is_winner'].mean()*100
            avg_ret = pool.iloc[sub.index]['fwd_10d'].mean() if len(sub) > 0 else 0
            print(f"    thresh={thresh:+.2f} n={len(sub):>4d} WR={wr:>5.1f}% avg_10d_ret={avg_ret:>+6.2f}%")

print(f"\nTotal time: {time.time()-t0:.0f}s")
