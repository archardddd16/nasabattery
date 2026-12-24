#!/usr/bin/env python3
"""
Validation experiments for the Li-ion capacity-estimation paper.

Usage:
    python run_experiments.py --data path/to/nasa_battery_cycle_level.csv --out results

What it does (answers the reviewer's request for stronger validation):
  P1  random 80/20 split           (replicates the original paper; optimistic, kept for comparison)
  P2  leave-one-battery-out (LOBO) (headline protocol: generalisation to an unseen cell)
  P3  chronological split per cell (first 70% of cycles train, last 30% test)
  +   feature ablation, hyper-parameter sensitivity (GBR, RF), feature importance
  +   LSTM with real 5-cycle windows next to the original 1-step LSTM (needs TensorFlow)

Outputs in --out: results.json, preds_lobo.csv, fig_*.png
Every scaler is fitted on the training rows of the current split only.
"""
import argparse, json, os, sys, time, warnings
import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
SEED = 42
WINDOW = 5

ALIASES = {
    "id": ["id", "battery_id", "battery", "cell", "cell_id"],
    "cycle": ["cycle", "cycle_number", "cycle_index", "cycles"],
    "voltage": ["voltage", "discharge_voltage", "voltage_measured", "vol", "avg_voltage"],
    "temperature": ["temperature", "temp", "temperature_measured", "avg_temperature"],
    "capacity": ["capacity", "capacity_ah", "cap"],
}
FEATURE_SETS = {
    "raw": ["cycle", "voltage", "temperature"],
    "raw_no_cycle": ["voltage", "temperature"],
    "full": ["cycle", "voltage", "temperature", "vol_rolling_mean", "temp_rolling_mean"],
    "full_no_cycle": ["voltage", "temperature", "vol_rolling_mean", "temp_rolling_mean"],
}
MAIN_FEATURES = "full"


def load(path, overrides):
    df = pd.read_csv(path)
    lower = {c.lower().strip(): c for c in df.columns}
    mapping = {}
    for key, names in ALIASES.items():
        if key in overrides:
            mapping[key] = overrides[key]
            continue
        hit = next((lower[n] for n in names if n in lower), None)
        if hit is None:
            sys.exit(f"Cannot find a '{key}' column. Columns are {list(df.columns)}. "
                     f"Pass --map {key}=<column>.")
        mapping[key] = hit
    out = df[[mapping[k] for k in ALIASES]].copy()
    out.columns = list(ALIASES)
    out = out.dropna().sort_values(["id", "cycle"]).reset_index(drop=True)
    # backward-looking 3-cycle rolling means, per battery, no look-ahead
    g = out.groupby("id")
    out["vol_rolling_mean"] = g["voltage"].transform(lambda s: s.rolling(3, min_periods=1).mean())
    out["temp_rolling_mean"] = g["temperature"].transform(lambda s: s.rolling(3, min_periods=1).mean())
    return out


def metrics(y, p):
    return {"rmse": float(np.sqrt(mean_squared_error(y, p))),
            "mae": float(mean_absolute_error(y, p)),
            "r2": float(r2_score(y, p))}


def make_model(name, **kw):
    if name == "mean":
        return DummyRegressor()
    if name == "ridge":
        return Ridge(alpha=1.0)
    if name == "rf":
        return RandomForestRegressor(n_estimators=kw.get("n_estimators", 100),
                                     max_depth=kw.get("max_depth"), random_state=SEED, n_jobs=-1)
    if name == "gbr":
        return GradientBoostingRegressor(n_estimators=kw.get("n_estimators", 100),
                                         learning_rate=kw.get("learning_rate", 0.05),
                                         max_depth=kw.get("max_depth", 5), random_state=SEED)
    raise ValueError(name)


def build_seq(Xs, ids, w):
    """(N, w, F) windows built inside each battery; the first rows are left-padded with row 0."""
    n, f = Xs.shape
    out = np.zeros((n, w, f), dtype=np.float32)
    for b in np.unique(ids):
        pos = np.where(ids == b)[0]
        xb = Xs[pos]
        pad = np.vstack([np.repeat(xb[:1], w - 1, axis=0), xb]) if w > 1 else xb
        for k in range(len(pos)):
            out[pos[k]] = pad[k:k + w]
    return out


def lstm_fit_predict(Xtr, ytr, Xte, epochs=50, batch=16, seed=SEED):
    import tensorflow as tf
    tf.keras.utils.set_random_seed(seed)
    try:
        tf.config.experimental.enable_op_determinism()
    except Exception:
        pass
    m = tf.keras.Sequential([
        tf.keras.layers.Input(shape=Xtr.shape[1:]),
        tf.keras.layers.LSTM(64),
        tf.keras.layers.Dropout(0.2),
        tf.keras.layers.Dense(32, activation="relu"),
        tf.keras.layers.Dense(1)])
    m.compile(optimizer="adam", loss="mse")
    m.fit(Xtr, ytr, epochs=epochs, batch_size=batch, verbose=0)
    return m.predict(Xte, verbose=0).ravel()


def fit_predict(df, tr, te, name, feats, **kw):
    """tr/te are integer positions into df. Scaler is fitted on the training rows only."""
    X = df[feats].values.astype(float)
    y = df["capacity"].values
    sc = StandardScaler().fit(X[tr])
    Xs = sc.transform(X)
    if name.startswith("lstm"):
        w = 1 if name == "lstm_t1" else WINDOW
        seq = build_seq(Xs, df["id"].values, w)
        return lstm_fit_predict(seq[tr], y[tr], seq[te], seed=kw.get("seed", SEED))
    mdl = make_model(name, **kw)
    mdl.fit(Xs[tr], y[tr])
    return mdl.predict(Xs[te])


def lobo(df, name, feats, collect=False, **kw):
    ids = df["id"].values
    y = df["capacity"].values
    pred = np.zeros(len(df))
    per = {}
    for b in np.unique(ids):
        te = np.where(ids == b)[0]
        tr = np.where(ids != b)[0]
        pred[te] = fit_predict(df, tr, te, name, feats, **kw)
        per[str(b)] = metrics(y[te], pred[te])
    res = {"pooled": metrics(y, pred), "per_battery": per}
    return (res, pred) if collect else res


def chrono_idx(df, frac=0.7):
    tr, te = [], []
    for b in df["id"].unique():
        pos = np.where(df["id"].values == b)[0]
        k = int(round(len(pos) * frac))
        tr += list(pos[:k]); te += list(pos[k:])
    return np.array(tr), np.array(te)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--map", nargs="*", default=[], help="column overrides, e.g. id=battery_id")
    ap.add_argument("--no-lstm", action="store_true")
    ap.add_argument("--min-cycles", type=int, default=0,
                    help="keep only cells with at least this many cycles (recommended: 40)")
    ap.add_argument("--quick", action="store_true", help="smaller grids (for smoke tests)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    overrides = dict(m.split("=", 1) for m in a.map)
    df = load(a.data, overrides)
    n_all, rows_all = int(df["id"].nunique()), int(len(df))
    excluded = []
    if a.min_cycles > 0:
        cnt = df.groupby("id")["cycle"].transform("size")
        excluded = sorted(df.loc[cnt < a.min_cycles, "id"].astype(str).unique())
        df = df[cnt >= a.min_cycles].reset_index(drop=True)
        print(f"Keeping {df['id'].nunique()} of {n_all} cells with >= {a.min_cycles} cycles "
              f"({len(df)} of {rows_all} rows)")
    y = df["capacity"].values
    ids = df["id"].values
    batteries = [str(b) for b in pd.unique(ids)]

    lstm_ok = False
    if not a.no_lstm:
        try:
            import tensorflow  # noqa: F401
            lstm_ok = True
        except Exception:
            print("TensorFlow not found: LSTM rows will be skipped (pip install tensorflow).")
    models = ["mean", "ridge", "rf", "gbr"] + (["lstm_t1", "lstm_w5"] if lstm_ok else [])
    F = FEATURE_SETS[MAIN_FEATURES]

    R = {"meta": {"n_rows": int(len(df)), "n_rows_all": rows_all, "n_batteries_all": n_all,
                  "min_cycles": int(a.min_cycles), "excluded": excluded, "n_batteries": len(batteries), "batteries": batteries,
                  "rows_per_battery": {str(b): int((ids == b).sum()) for b in batteries},
                  "capacity_min": float(y.min()), "capacity_max": float(y.max()),
                  "capacity_mean": float(y.mean()), "lstm_available": lstm_ok,
                  "window": WINDOW, "features": F, "models": models}}
    t0 = time.time()

    # ---- P1: random 80/20 split ------------------------------------------------------------
    print("P1 random split"); R["random"] = {}
    idx = np.arange(len(df))
    for m in models:
        seeds = [SEED, 0, 1] if m.startswith("lstm") else [SEED] + list(range(10))
        rows = {}
        for s in seeds:
            tr, te = train_test_split(idx, test_size=0.2, random_state=s)
            rows[s] = metrics(y[te], fit_predict(df, tr, te, m, F, seed=s))
        entry = {"seed42": rows[SEED]}
        rep = [rows[s] for s in seeds if s != SEED]
        if rep:
            for k in ("rmse", "mae", "r2"):
                v = [r[k] for r in rep]
                entry.setdefault("mean", {})[k] = float(np.mean(v))
                entry.setdefault("std", {})[k] = float(np.std(v))
        R["random"][m] = entry

    # ---- P2: leave-one-battery-out ---------------------------------------------------------
    print("P2 LOBO"); R["lobo"] = {}; preds = {}
    for m in models:
        R["lobo"][m], preds[m] = lobo(df, m, F, collect=True)
    pd.DataFrame({"id": ids, "cycle": df["cycle"], "capacity": y,
                  **{f"pred_{m}": preds[m] for m in models}}).to_csv(
        os.path.join(a.out, "preds_lobo.csv"), index=False)

    # ---- P3: chronological split inside every cell -----------------------------------------
    print("P3 chronological"); R["chrono"] = {}
    tr, te = chrono_idx(df)
    for m in models:
        R["chrono"][m] = metrics(y[te], fit_predict(df, tr, te, m, F))

    # ---- feature ablation (LOBO) -----------------------------------------------------------
    print("Ablation"); R["ablation"] = {}
    for fs, feats in FEATURE_SETS.items():
        R["ablation"][fs] = {m: lobo(df, m, feats)["pooled"] for m in ("rf", "gbr")}

    # ---- hyper-parameter sensitivity (LOBO, pooled RMSE) -----------------------------------
    print("Sensitivity")
    lrs = [0.05, 0.1] if a.quick else [0.01, 0.05, 0.1, 0.2]
    depths = [3, 5] if a.quick else [2, 3, 5, 7]
    nests = [50, 100] if a.quick else [50, 100, 200, 400]
    R["sens_gbr"] = {"learning_rate": lrs, "max_depth": depths, "n_estimators": 100, "rmse": [
        [lobo(df, "gbr", F, learning_rate=lr, max_depth=d)["pooled"]["rmse"] for d in depths] for lr in lrs]}
    R["sens_gbr_n"] = {"n_estimators": nests, "rmse": [
        lobo(df, "gbr", F, n_estimators=n)["pooled"]["rmse"] for n in nests]}
    rf_depths = [3, 5, 10, None]
    R["sens_rf"] = {"max_depth": [str(d) for d in rf_depths], "n_estimators": nests, "rmse": [
        [lobo(df, "rf", F, max_depth=d, n_estimators=n)["pooled"]["rmse"] for n in nests] for d in rf_depths]}

    # ---- feature importance (GBR on all data, scaled) --------------------------------------
    allidx = np.arange(len(df))
    sc = StandardScaler().fit(df[F].values)
    g = make_model("gbr").fit(sc.transform(df[F].values), y)
    R["importance"] = {f: float(v) for f, v in zip(F, g.feature_importances_)}

    with open(os.path.join(a.out, "results.json"), "w") as fh:
        json.dump(R, fh, indent=2)

    make_figures(df, R, preds, a.out)
    print(f"Done in {time.time() - t0:.0f}s -> {a.out}/results.json")


def make_figures(df, R, preds, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.linewidth": 0.6})
    ids = df["id"].values
    bats = list(pd.unique(ids))

    # capacity trajectories
    fig, ax = plt.subplots(figsize=(3.4, 2.2))
    for b in bats:
        d = df[df["id"] == b]
        ax.plot(d["cycle"], d["capacity"], lw=1, label=str(b))
    ax.set_xlabel("Cycle"); ax.set_ylabel("Capacity (Ah)")
    ax.legend(fontsize=5, ncol=3 if len(bats) > 8 else 2, frameon=False, loc="upper right")
    ax.grid(alpha=0.3, lw=0.4)
    fig.tight_layout(); fig.savefig(os.path.join(out, "fig_trajectories.png"), dpi=300); plt.close(fig)

    # best model predictions per held-out battery
    lob = R["lobo"]
    best = min((m for m in lob if m != "mean"), key=lambda m: lob[m]["pooled"]["rmse"])
    show = bats[:4]
    fig, axs = plt.subplots(2, 2, figsize=(3.4, 2.8), sharex=False, sharey=True)
    for ax, b in zip(axs.ravel(), show):
        d = df[df["id"] == b]; p = preds[best][df["id"].values == b]
        ax.plot(d["cycle"], d["capacity"], lw=1, color="k", label="Measured")
        ax.plot(d["cycle"], p, lw=1, color="C3", label="Estimated")
        ax.set_title(f"held-out {b}", fontsize=7); ax.grid(alpha=0.3, lw=0.4)
    for ax in axs[:, 0]: ax.set_ylabel("Capacity (Ah)")
    for ax in axs[-1, :]: ax.set_xlabel("Cycle")
    axs[0, 0].legend(fontsize=6, frameon=False)
    fig.tight_layout(); fig.savefig(os.path.join(out, "fig_lobo_pred.png"), dpi=300); plt.close(fig)
    with open(os.path.join(out, "best_model.txt"), "w") as fh:
        fh.write(best)

    # sensitivity heat-map
    s = R["sens_gbr"]
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    im = ax.imshow(np.array(s["rmse"]), cmap="viridis_r", aspect="auto")
    ax.set_xticks(range(len(s["max_depth"]))); ax.set_xticklabels(s["max_depth"])
    ax.set_yticks(range(len(s["learning_rate"]))); ax.set_yticklabels(s["learning_rate"])
    ax.set_xlabel("max_depth"); ax.set_ylabel("learning_rate")
    for i, row in enumerate(s["rmse"]):
        for j, v in enumerate(row):
            ax.text(j, i, f"{v:.3f}", ha="center", va="center", fontsize=6, color="w")
    fig.colorbar(im, ax=ax, label="LOBO RMSE (Ah)")
    fig.tight_layout(); fig.savefig(os.path.join(out, "fig_sensitivity.png"), dpi=300); plt.close(fig)


if __name__ == "__main__":
    main()
