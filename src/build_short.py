#!/usr/bin/env python3
"""Compact (target 4 pages) version of the manuscript. Reuses helpers from build_paper.py.
Usage: python build_short.py --results final --out paper_short.docx"""
import argparse, ast, json, os
from build_paper import *  # Paper, add_text, fmt, set_font, helpers

def load_refs():
    tree = ast.parse(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_paper.py")).read())
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "refs":
            return ast.literal_eval(n.value)

def build_short(rf, out):
    R = json.load(open(os.path.join(rf, "results.json"))); E = json.load(open(os.path.join(rf, "extra.json")))
    pipe = os.path.join(rf, "fig_pipeline.png"); pipeline_figure(pipe)
    L, Rn, Ch, Ab = R["lobo"], R["random"], R["chrono"], R["ablation"]
    cost = E["cost"]["models"]; fade = E["fade"]; I = E["interp"]; PM = E["permutation"]["gbr"]
    gb = L["gbr"]["pooled"]; per = L["gbr"]["per_battery"]
    P = Paper(); d = P.doc

    # ---- title block
    p = d.add_paragraph()
    add_text(p, "Leakage-Aware Benchmarking of Tree Ensembles and Recurrent Networks for Lithium-ion Battery "
                "Capacity Estimation from Cycle-Level Summaries", 24)
    fmt(p, WD_ALIGN_PARAGRAPH.CENTER, after=6, line=0.95)
    authors = [("Archard Garcia", "archard.garcia@binus.ac.id"), ("Gavin Amos Junior", "gavin.junior@binus.ac.id"),
               ("Jason Anthonio", "jason.anthonio@binus.ac.id"), ("Yanfi Yanfi", "eufrasia.yan.fi@binus.ac.id")]
    t = d.add_table(rows=1, cols=4); t.autofit = False
    for i, (n, e) in enumerate(authors):
        c = t.cell(0, i); c.width = Inches(1.8); pp = c.paragraphs[0]
        add_text(pp, n, 11); pp.add_run().add_break()
        add_text(pp, "Bina Nusantara University", 9, italic=True); pp.add_run().add_break()
        add_text(pp, "Tangerang, Indonesia", 9, italic=True); pp.add_run().add_break()
        add_text(pp, e, 8); fmt(pp, WD_ALIGN_PARAGRAPH.CENTER)
    P.para("", after=2); P.two_columns()

    ab = ("Estimating cell capacity from per-cycle summaries is a core step in tracking battery state of health. "
          "Many studies on the NASA cell data shuffle rows before splitting, so near-identical neighbouring cycles of "
          "one cell land in both training and test sets, and many feed their LSTMs sequences of length one. Here we "
          "re-test classical and recurrent regressors under two realistic splits, a cell never seen before and later "
          "cycles of a known cell, with backward-looking rolling features and scalers fitted on training rows only. "
          f"Using 1,176 records from 12 cells, Gradient Boosting gives the lowest pooled leave-one-battery-out RMSE "
          f"({f4(gb['rmse'])} Ah), although several models fall within a few percent of it. Its error is "
          f"{gb['rmse']/Rn['gbr']['seed42']['rmse']:.1f} times larger than under a random split, and a plain "
          "same-cell interpolation beats every trained model on that random split. Code is public.")
    pa = d.add_paragraph(); add_text(pa, "Abstract—", 9, bold=True, italic=True); add_text(pa, ab, 9, bold=True); fmt(pa, after=3)
    pk = d.add_paragraph(); add_text(pk, "Index Terms—", 9, bold=True, italic=True)
    add_text(pk, "lithium-ion battery, capacity estimation, state of health, gradient boosting, LSTM, "
                 "leave-one-battery-out validation", 9, bold=True); fmt(pk, after=3)

    # ---- I. Introduction
    P.h1("Introduction")
    P.body("Lithium-ion cells power vehicles, electronics and grid storage, and their capacity falls with use because of "
           "interphase growth, loss of active material and lithium plating [1]. A battery management system needs the "
           "present capacity, or the state of health (SOH) computed from it, to limit charging and to decide when a "
           "cell should be replaced. Data-driven estimators avoid building an electrochemical model, and recent "
           "surveys cover them in detail [2], [3].")
    P.body("We study capacity estimation: from the cycle index and voltage and temperature summaries of one cycle, "
           "predict that cycle's measured capacity. Forecasting later capacity is a separate problem we leave aside. "
           "Two common practices on the public NASA data make published scores hard to read. First, rows from the "
           "same cell are shuffled across the split. Since adjacent cycles barely differ, the score mostly measures "
           "interpolation within a cell, not transfer to a new one, and grouped validation is the standard remedy for "
           "dependent data [4]. Second, LSTMs are compared with tree ensembles after receiving one-step sequences, "
           "which removes the temporal context they are built for.")
    P.body("Our contributions are: (i) every model is scored under random, leave-one-battery-out (LOBO) and "
           "chronological splits, with leakage-free scaling and rolling features, and the effect of the protocol is "
           "measured; (ii) a one-step LSTM is compared with an LSTM using real five-cycle windows; (iii) ablation, "
           "hyper-parameter sensitivity, temperature groups, run time and permutation importance on held-out cells "
           "are reported; and (iv) the code is released. No new algorithm is proposed. The contribution is a careful "
           "assessment of standard methods on a small benchmark, including what it cannot show.")

    # ---- II. Related work
    P.h1("Related Work")
    P.body("The NASA cells [5] became a standard benchmark after the Bayesian health-monitoring study of Saha et al. [6]; "
           "Roman et al. built a machine-learning pipeline for SOH estimation [7]. Tree ensembles appear in the online "
           "XGBoost estimator of Jafari et al. [8] and in the explainable, Bayesian-tuned XGBoost model of Xiao et al. [9]. "
           "Recurrent models include an LSTM on charging-process indicators [10] and a sliding-window network on "
           "randomised-usage data [11]. On features and validation, Greenbank and Howey automate feature selection "
           "for capacity fade [12], Geslin et al. warn that cycling-condition features can inflate accuracy [13], and "
           "Huotari et al. check their best SOH predictor with walk-forward validation [14]. For tabular data in "
           "general, tree models stay strong [15] and XGBoost is competitive with deep models [16], but a small, "
           "autocorrelated battery table may behave differently, which is why we focus on how the data are split.")

    # ---- III. Data and method
    P.h1("Data and Method")
    P.h2("Data and task")
    P.body("The data are a Kaggle cycle-level table derived from the NASA battery aging set [5]. It holds 1,415 records "
           "from 34 cells, but 22 cells have under 40 cycles and cannot serve as meaningful held-out units. We keep "
           "the 12 cells with at least 40 cycles (1,176 records, capacity 0.75 to 2.06 Ah, mean 1.47 Ah); Table I "
           "lists them. The derived SOH and RUL columns are computed from the target cell's own capacity curve and "
           "are excluded to prevent leakage. Cells start at different capacities, so a model that has never seen a "
           "cell cannot know its offset, and this is what makes LOBO hard.")
    order = sorted(fade, key=lambda b: fade[b]["T"])
    P.table("Cells used, observed fade and Gradient Boosting LOBO RMSE",
            ["Cell", "Cycles", "Mean T (°C)", "Fade (%)", "GBR RMSE (Ah)"],
            [[b, str(fade[b]["n"]), f"{fade[b]['T']:.1f}", f"{fade[b]['fade_pct']:.1f}", f"{per[b]['rmse']:.4f}"] for b in order],
            widths=[0.6, 0.55, 0.8, 0.65, 0.85], size=7)
    P.body("Fade is the drop from the mean of a cell's first 10% of cycles to that of its last 10%. Most cells lose "
           "16 to 36%. The four cells near 8 to 9 °C lose 0.24 to 0.36% per cycle and the four near 31 to 33 °C lose "
           "0.14 to 0.23%. This is only an observation, since test conditions differ between groups, and B0053 is short.")
    P.h2("Features and models")
    P.body("Voltage and temperature are smoothed inside each cell with a backward rolling mean of M = 3 cycles,")
    P.equation(sub(bar(r("x")), r("k")) + r("=") + frac(r("1"), r("M")) + nsum(r("i=0"), r("M-1"), sub(r("x"), r("k-i"))))
    P.body("taken over the available values at the start of a cell. The window ends at cycle k, so nothing from the "
           "future enters. Inputs are the cycle index, voltage, temperature and the two rolling means.")
    P.body("We use data-driven models because the chemistry and load profile are not described well enough for a physics "
           "model, and tree ensembles train in seconds on a table this small. The references are a mean predictor and "
           "ridge regression (α = 1). Random Forest [17] uses 100 trees; Gradient Boosting [18] uses 100 trees, "
           "learning rate 0.05 and depth 5. The LSTM [19] has one 64-unit layer, 20% dropout and a 32-unit ReLU layer, "
           "trained with Adam on MSE for 50 epochs (batch 16), once on one-step input and once on five-cycle windows "
           "built inside each cell. Ridge and the trees come from scikit-learn [20]; seeds are fixed at 42.")
    P.figure(pipe, "Experimental pipeline. Scaling is fitted on the training rows of each split only.")
    P.h2("Protocols and metrics")
    P.body("P1 is an 80/20 random row split (seed 42, plus ten further seeds). P2, the primary protocol, holds out one "
           "cell at a time and trains on the other eleven. P3 trains on the first 70% of each cell's cycles and tests "
           "on the last 30%. A StandardScaler is fitted on training rows only. We report RMSE, MAE and R² on pooled "
           "predictions, with")
    P.equation(r("RMSE") + r("=") + sqrt(frac(r("1"), r("N")) + nsum(r("i=1"), r("N"), sup(paren(sub(r("y"), r("i")) + r("−") + sub(hat(r("y")), r("i"))), r("2")))))
    P.body("where y_{i} is the measured and ŷ_{i} the estimated capacity of test cycle i.")

    # ---- IV. Results
    P.h1("Results")
    P.h2("Protocol comparison")
    names = ["mean", "ridge", "rf", "gbr", "lstm_t1", "lstm_w5"]
    short = {"mean": "Mean", "ridge": "Ridge", "rf": "Random Forest", "gbr": "Gradient Boosting",
             "lstm_t1": "LSTM (1 step)", "lstm_w5": "LSTM (window 5)"}
    rows = []
    for m in names:
        c = cost.get(m)
        rows.append([short[m], f4(Rn[m]["seed42"]["rmse"]), f4(L[m]["pooled"]["rmse"]), f4(L[m]["pooled"]["mae"]),
                     f"{L[m]['pooled']['r2']:.3f}", f4(Ch[m]["rmse"]), f"{c['fit_s']:.2f}" if c else "n/m"])
    P.table("RMSE (Ah) by protocol, LOBO MAE and R², and training time",
            ["Model", "P1 RMSE", "LOBO RMSE", "LOBO MAE", "LOBO R²", "P3 RMSE", "Train (s)"],
            rows, bold_cells={(4, 2)}, widths=[1.0, 0.45, 0.5, 0.45, 0.45, 0.45, 0.4], size=7)
    P.body(f"Table II gives the main numbers. Under LOBO, Gradient Boosting is lowest ({f4(gb['rmse'])} Ah, "
           f"R² = {gb['r2']:.2f}), followed by ridge ({f4(L['ridge']['pooled']['rmse'])}), the windowed LSTM "
           f"({f4(L['lstm_w5']['pooled']['rmse'])}) and Random Forest ({f4(L['rf']['pooled']['rmse'])}). Every model "
           f"beats the mean predictor ({f4(L['mean']['pooled']['rmse'])} Ah), but the top four are close. A paired "
           "Wilcoxon test over the 12 per-cell RMSEs finds Gradient Boosting better than Random Forest only "
           "(p = 0.042; ridge 0.380, windowed LSTM 0.301, one-step LSTM 0.470), so the ranking is weak evidence. "
           f"Error also depends on the cell: for Gradient Boosting it runs from {min(v['rmse'] for v in per.values()):.4f} Ah "
           f"(B0048) to {max(v['rmse'] for v in per.values()):.4f} Ah (B0045), and the cold B0045 and B0046 are hardest (Table I).")
    P.body(f"The protocol matters more than the model. Gradient Boosting scores {f4(Rn['gbr']['seed42']['rmse'])} Ah on the "
           f"random split, {gb['rmse']/Rn['gbr']['seed42']['rmse']:.1f} times lower than under LOBO. Over ten seeds "
           f"Random Forest averages {f4(Rn['rf']['mean']['rmse'])}±{f4(Rn['rf']['std']['rmse'])} Ah and Gradient Boosting "
           f"{f4(Rn['gbr']['mean']['rmse'])}±{f4(Rn['gbr']['std']['rmse'])} Ah, a gap smaller than the spread. "
           f"Drawing a straight line between the two nearest training cycles of the same cell gives {f4(I['seed42_rmse'])} Ah "
           f"({f4(I['mean_rmse'])} Ah over ten seeds), below every trained model, because the median change between "
           f"consecutive cycles is only {f4(I['median_step'])} Ah against a spread of {f4(I['std_capacity'])} Ah overall. "
           "A random split therefore rewards recalling neighbouring cycles, not learning degradation. On the "
           "chronological split the windowed LSTM is best (0.1183 Ah) and Gradient Boosting is not, so the ordering "
           "also depends on whether the test cell is new or only later in life.")
    P.h2("Ablation, sensitivity and recurrent input")
    ab_rows = [[FS_LABEL[k], f4(Ab[k]["rf"]["rmse"]), f4(Ab[k]["gbr"]["rmse"])] for k in ("raw", "raw_no_cycle", "full", "full_no_cycle")]
    P.table("LOBO RMSE (Ah) for feature subsets", ["Feature set", "Random Forest", "Gradient Boosting"], ab_rows,
            widths=[1.9, 0.75, 0.8], size=7)
    P.body(f"Adding the rolling means lowers the Gradient Boosting error from {f4(Ab['raw']['gbr']['rmse'])} to "
           f"{f4(Ab['full']['gbr']['rmse'])} Ah (13.5%), while removing the cycle index barely changes it "
           f"({f4(Ab['full_no_cycle']['gbr']['rmse'])} Ah; Table III). Across a 16-point grid of learning rate and depth "
           "the error spans 0.1740 to 0.2178 Ah, and across 50 to 400 trees 0.1843 to 0.1925 Ah, so tuning matters; we "
           "kept the defaults instead of picking the best grid cell on the test cells. The one-step LSTM reaches "
           f"{f4(L['lstm_t1']['pooled']['rmse'])} Ah under LOBO and the windowed one {f4(L['lstm_w5']['pooled']['rmse'])} Ah; "
           "a one-step LSTM has nothing to recur over, so it says little about recurrent models in general.")
    P.h2("Temperature groups and importance")
    C = E["conditions"]
    def g(k, m): return f4(C[k]["metrics"][m]["rmse"])
    P.table("Pooled LOBO RMSE (Ah) by temperature group", ["Group (cells)", "Ridge", "RF", "GBR", "LSTM-w5"],
            [["Low, 8.0–9.4 °C (4)"] + [g("low", m) for m in ("ridge", "rf", "gbr", "lstm_w5")],
             ["Mid, 12.4–22.7 °C (4)"] + [g("mid", m) for m in ("ridge", "rf", "gbr", "lstm_w5")],
             ["High, 30.9–32.7 °C (4)"] + [g("high", m) for m in ("ridge", "rf", "gbr", "lstm_w5")]],
            widths=[1.35, 0.5, 0.5, 0.5, 0.6], size=7)
    feats = sorted(PM, key=lambda f: -PM[f]["mean"])
    P.table("Permutation importance of Gradient Boosting on held-out cells (RMSE increase, Ah)",
            ["Feature", "Mean", "SD across folds"], [[f, f"{PM[f]['mean']:.4f}", f"{PM[f]['sd']:.4f}"] for f in feats],
            widths=[1.5, 0.8, 1.0], size=7)
    P.body("No model wins in every group (Table IV): ridge is best in the cold group, Gradient Boosting in the mid group "
           "and the one-step LSTM in the warm group (0.0853 Ah, not tabulated). All models are worst on the cold cells. "
           "In Table V, shuffling the rolling voltage mean raises the held-out error most, followed by cycle and "
           "voltage, while both temperature inputs are close to zero. That does not show temperature is harmless: it is "
           "almost constant within a cell, only twelve cells exist, and the inputs overlap. Training takes about "
           f"{cost['gbr']['fit_s']:.2f} s for both tree models, and prediction on 1,000 rows takes about "
           f"{cost['rf']['predict_ms_per_1000']:.0f} ms for Random Forest and {cost['gbr']['predict_ms_per_1000']:.1f} ms for "
           "Gradient Boosting; LSTM times were not measured.")

    # ---- V. Discussion
    P.h1("Discussion and Limitations")
    P.body("The main lesson concerns evaluation. Gradient Boosting is lowest on unseen cells, yet the margin is small, it "
           "varies by cell, and it reverses on the chronological split, so no model can be called best without naming "
           "the deployment case. For a battery management system the error to plan around is the unseen-cell one.")
    P.body("Limitations: all data come from one laboratory and only 12 cells remain, so LOBO has few folds and nothing "
           "here applies to other chemistries or load profiles; inputs are per-cycle summaries; the task is estimation, "
           "not forecasting; no prediction intervals are given; the cycle index is an input; apart from the "
           "interpolation check, no per-cell curve-fit or physics baseline was run, and cells under 40 cycles were "
           "dropped, not used for training; and hyper-parameters were not tuned per fold. Future work should add "
           "other chemistries and temperatures, forecasting horizons, uncertainty estimates and physics-informed features.")

    P.h1("Conclusion")
    P.body(f"Under leave-one-battery-out validation Gradient Boosting gave the lowest pooled RMSE ({f4(gb['rmse'])} Ah), "
           "but the close competition, the cell-to-cell spread and the reversal under the chronological split call for "
           "caution. Random validation made every model look far better than it would on a new cell, so we recommend "
           "grouped validation for these data. Code: github.com/archardddd16/nasabattery. Data: NASA set [5] and its "
           "Kaggle cycle-level derivative.")
    P.para("Author Contributions: A.G. ideation, preprocessing, experiments, writing; G.A.J. and J.A. writing; "
           "Y.Y. review and supervision.", size=8, after=2, before=3)

    hp = d.add_paragraph(); r_ = hp.add_run("REFERENCES"); set_font(r_, 10)
    fmt(hp, WD_ALIGN_PARAGRAPH.CENTER, before=6, after=3, keep_next=True)
    for i, tx in enumerate(load_refs(), 1):
        p = d.add_paragraph(); add_text(p, f"[{i}]\t{tx}", 7.5)
        fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, after=0)
        p.paragraph_format.left_indent = Inches(0.3); p.paragraph_format.first_line_indent = Inches(-0.3)
        p.paragraph_format.tab_stops.add_tab_stop(Inches(0.3))
    d.save(out); print("saved", out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--results", default="final"); ap.add_argument("--out", default="paper_short.docx")
    a = ap.parse_args(); build_short(a.results, a.out)
