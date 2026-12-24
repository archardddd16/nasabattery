#!/usr/bin/env python3
"""
Extra analyses that answer the reviewer's remaining points. Run AFTER run_experiments.py (same --min-cycles).

    python extra_analysis.py --data batterydegradation.csv --results results --min-cycles 40

Adds results/extra.json with
  1. conditions   : LOBO error per group of cells, grouped by mean measured battery temperature (terciles)
  2. cost         : training time and inference time of every model (one full fit; trees repeated 3x)
  3. permutation  : permutation importance of each feature on HELD-OUT cells (LOBO), RF and GBR
Takes a few minutes on a Colab CPU.
"""
import argparse, json, os, platform, time
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

import run_experiments as rx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--results", default="results")
    ap.add_argument("--min-cycles", type=int, default=0)
    ap.add_argument("--map", nargs="*", default=[])
    ap.add_argument("--no-lstm", action="store_true")
    a = ap.parse_args()
    df = rx.load(a.data, dict(m.split("=", 1) for m in a.map))
    if a.min_cycles > 0:
        cnt = df.groupby("id")["cycle"].transform("size")
        df = df[cnt >= a.min_cycles].reset_index(drop=True)
    F = rx.FEATURE_SETS[rx.MAIN_FEATURES]
    y = df["capacity"].values
    ids = df["id"].values
    X = df[F].values.astype(float)
    meta = json.load(open(os.path.join(a.results, "results.json")))["meta"]
    assert len(df) == meta["n_rows"], "Use the same --min-cycles as in run_experiments.py"
    lstm_ok = False
    if not a.no_lstm:
        try:
            import tensorflow  # noqa: F401
            lstm_ok = True
        except Exception:
            print("TensorFlow missing: LSTM timing skipped")
    out = {}

    # ---------------- 1. operating-condition groups (from existing LOBO predictions) ----------
    preds = pd.read_csv(os.path.join(a.results, "preds_lobo.csv"))
    preds["id"] = preds["id"].astype(str)
    cell_T = df.groupby("id")["temperature"].mean()
    cell_T.index = cell_T.index.astype(str)
    q = cell_T.quantile([1 / 3, 2 / 3]).values
    grp = pd.cut(cell_T, [-np.inf, q[0], q[1], np.inf], labels=["low", "mid", "high"])
    preds["group"] = preds["id"].map(grp)
    models = [c[5:] for c in preds.columns if c.startswith("pred_")]
    cond = {}
    for g in ["low", "mid", "high"]:
        sub = preds[preds["group"] == g]
        cells = sorted(sub["id"].unique())
        t = cell_T[cells]
        cond[g] = {"cells": cells, "n_rows": int(len(sub)),
                   "temp_min": float(t.min()), "temp_max": float(t.max()),
                   "metrics": {m: rx.metrics(sub["capacity"].values, sub[f"pred_{m}"].values) for m in models}}
    out["conditions"] = cond

    # ---------------- 2. computational cost ---------------------------------------------------
    sc = StandardScaler().fit(X)
    Xs = sc.transform(X)
    cost = {}
    for m in [x for x in ["ridge", "rf", "gbr"]]:
        fit_t, pred_t = [], []
        for _ in range(3):
            mdl = rx.make_model(m)
            t0 = time.perf_counter(); mdl.fit(Xs, y); fit_t.append(time.perf_counter() - t0)
            t0 = time.perf_counter(); mdl.predict(Xs); pred_t.append(time.perf_counter() - t0)
        cost[m] = {"fit_s": float(np.median(fit_t)), "predict_ms_per_1000": float(np.median(pred_t) / len(Xs) * 1e6)}
    if lstm_ok:
        import tensorflow as tf
        for m, w in [("lstm_t1", 1), ("lstm_w5", rx.WINDOW)]:
            seq = rx.build_seq(Xs, ids, w)
            tf.keras.utils.set_random_seed(rx.SEED)
            mdl = tf.keras.Sequential([tf.keras.layers.Input(shape=seq.shape[1:]), tf.keras.layers.LSTM(64),
                                       tf.keras.layers.Dropout(0.2), tf.keras.layers.Dense(32, activation="relu"),
                                       tf.keras.layers.Dense(1)])
            mdl.compile(optimizer="adam", loss="mse")
            t0 = time.perf_counter(); mdl.fit(seq, y, epochs=50, batch_size=16, verbose=0); ft = time.perf_counter() - t0
            mdl.predict(seq[:32], verbose=0)  # warm-up
            t0 = time.perf_counter(); mdl.predict(seq, verbose=0); pt = time.perf_counter() - t0
            cost[m] = {"fit_s": float(ft), "predict_ms_per_1000": float(pt / len(seq) * 1e6)}
    out["cost"] = {"models": cost, "n_rows": int(len(df)),
                   "platform": f"{platform.processor() or platform.machine()}, {os.cpu_count()} CPU threads"}

    # ---------------- 3. permutation importance on held-out cells ------------------------------
    rng = np.random.default_rng(rx.SEED)
    perm = {}
    for m in ["rf", "gbr"]:
        per_fold = {f: [] for f in F}
        for b in np.unique(ids):
            te = np.where(ids == b)[0]; tr = np.where(ids != b)[0]
            s = StandardScaler().fit(X[tr])
            mdl = rx.make_model(m).fit(s.transform(X[tr]), y[tr])
            Xte = s.transform(X[te])
            base = np.sqrt(np.mean((y[te] - mdl.predict(Xte)) ** 2))
            for j, f in enumerate(F):
                inc = []
                for _ in range(10):
                    Xp = Xte.copy(); Xp[:, j] = rng.permutation(Xp[:, j])
                    inc.append(np.sqrt(np.mean((y[te] - mdl.predict(Xp)) ** 2)) - base)
                per_fold[f].append(float(np.mean(inc)))
        perm[m] = {f: {"mean": float(np.mean(v)), "sd": float(np.std(v))} for f, v in per_fold.items()}
    out["permutation"] = perm

    # ---- interpolation baseline on the P1 split and capacity-fade summary ------------------
    from sklearn.model_selection import train_test_split
    cyc = df["cycle"].values.astype(float)
    idx_all = np.arange(len(df))
    ib = {}
    for seed in [rx.SEED] + list(range(10)):
        tr, te = train_test_split(idx_all, test_size=0.2, random_state=seed)
        pred = np.zeros(len(te))
        for k, i in enumerate(te):
            m_ = tr[ids[tr] == ids[i]]
            o = np.argsort(cyc[m_])
            pred[k] = np.interp(cyc[i], cyc[m_][o], y[m_][o])
        ib[seed] = float(np.sqrt(np.mean((y[te] - pred) ** 2)))
    d_all = []
    for b in np.unique(ids):
        j = np.where(ids == b)[0]; j = j[np.argsort(cyc[j])]
        d_all += list(np.abs(np.diff(y[j])))
    out["interp"] = {"seed42_rmse": ib[rx.SEED],
                     "mean_rmse": float(np.mean([v for k, v in ib.items() if k != rx.SEED])),
                     "median_step": float(np.median(d_all)), "mean_step": float(np.mean(d_all)),
                     "std_capacity": float(y.std())}
    fade = {}
    for b in np.unique(ids):
        j = np.where(ids == b)[0]; j = j[np.argsort(cyc[j])]
        k = max(1, int(round(0.1 * len(j))))
        c0, c1 = y[j][:k].mean(), y[j][-k:].mean()
        T = df["temperature"].values[j].mean()
        fade[str(b)] = {"n": int(len(j)), "T": float(T), "fade_pct": float(100 * (c0 - c1) / c0),
                        "fade_per_cycle": float(100 * (c0 - c1) / c0 / len(j))}
    out["fade"] = fade

    with open(os.path.join(a.results, "extra.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    print("saved", os.path.join(a.results, "extra.json"))


if __name__ == "__main__":
    main()
