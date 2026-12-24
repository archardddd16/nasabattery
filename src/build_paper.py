#!/usr/bin/env python3
"""
Builds the revised IEEE two-column manuscript (.docx) from results/results.json.
Anything that depends on experiments you have not run yet is shown as a yellow [XX] placeholder.

Usage:  python build_paper.py --results results --out paper_revised.docx
"""
import argparse, json, os, re
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_TAB_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt

FONT = "Times New Roman"
LABEL = {"mean": "Mean predictor", "ridge": "Ridge regression", "rf": "Random Forest",
         "gbr": "Gradient Boosting", "lstm_t1": "LSTM (1 step)", "lstm_w5": "LSTM (5-cycle window)"}
FS_LABEL = {"raw": "Raw (cycle, V, T)", "raw_no_cycle": "Raw, no cycle index (V, T)",
            "full": "Raw + rolling means", "full_no_cycle": "V, T + rolling means (no cycle)"}
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


# ----------------------------------------------------------------------------- results helpers
class Res:
    def __init__(self, folder):
        p = os.path.join(folder, "results.json")
        self.d = json.load(open(p)) if os.path.exists(p) else None
        self.folder = folder

    def ok(self):
        return self.d is not None

    def g(self, *path):
        x = self.d
        for k in path:
            if x is None or k not in x:
                return None
            x = x[k]
        return x

    def models(self, proto="lobo"):
        return [m for m in self.d["meta"]["models"] if m in self.d.get(proto, {})] if self.ok() else []


PH = "[[XX]]"


def f4(x):
    return PH if x is None else f"{x:.4f}"


def f3(x):
    return PH if x is None else f"{x:.3f}"


# ----------------------------------------------------------------------------- docx helpers
def set_font(run, size=10, bold=None, italic=None, small_caps=None):
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    run.font.size = Pt(size)
    if bold is not None: run.bold = bold
    if italic is not None: run.italic = italic
    if small_caps: run.font.small_caps = True


def add_text(par, text, size=10, bold=None, italic=None):
    """Text with [[placeholder]] segments highlighted in yellow."""
    for seg in re.split(r"(\[\[.*?\]\]|_\{.*?\})", text):
        if not seg: continue
        if seg.startswith("_{"):
            r = par.add_run(seg[2:-1]); set_font(r, size, bold, italic); r.font.subscript = True
        elif seg.startswith("[["):
            r = par.add_run("[" + seg[2:-2] + "]")
            set_font(r, size, bold, italic)
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        else:
            r = par.add_run(seg)
            set_font(r, size, bold, italic)


def fmt(par, align=WD_ALIGN_PARAGRAPH.JUSTIFY, before=0, after=0, first=None, line=None, keep_next=False):
    pf = par.paragraph_format
    par.alignment = align
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    if first is not None: pf.first_line_indent = Inches(first)
    if line: pf.line_spacing = line
    pf.keep_with_next = keep_next
    return par


class Paper:
    def __init__(self):
        self.doc = Document()
        st = self.doc.styles["Normal"]
        st.font.name = FONT; st.font.size = Pt(10)
        st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        s = self.doc.sections[0]
        s.page_width, s.page_height = Inches(8.5), Inches(11)
        s.left_margin = s.right_margin = Inches(0.625)
        s.top_margin, s.bottom_margin = Inches(0.75), Inches(1.0)
        self.tab, self.fig, self.eq = 0, 0, 0
        self.sec = 0

    def para(self, text="", size=10, **kw):
        p = self.doc.add_paragraph()
        add_text(p, text, size, kw.pop("bold", None), kw.pop("italic", None))
        return fmt(p, **kw)

    def body(self, text):
        return self.para(text, first=0.17, after=0, line=1.0)

    def h1(self, text):
        self.sec += 1
        p = self.doc.add_paragraph()
        r = p.add_run(f"{roman(self.sec)}. {text.upper()}"); set_font(r, 10)
        self.sub = 0
        return fmt(p, WD_ALIGN_PARAGRAPH.CENTER, before=10, after=4, keep_next=True)

    def h2(self, text):
        self.sub += 1
        p = self.doc.add_paragraph()
        r = p.add_run(f"{chr(64 + self.sub)}. {text}"); set_font(r, 10, italic=True)
        return fmt(p, WD_ALIGN_PARAGRAPH.LEFT, before=6, after=2, keep_next=True)

    def bullet(self, label, text):
        p = self.doc.add_paragraph()
        add_text(p, label, 10, italic=True); add_text(p, " " + text, 10)
        fmt(p, first=0.17, after=0)
        p.paragraph_format.left_indent = Inches(0.0)
        return p

    # ---- equations (OMML) ------------------------------------------------------------------
    def equation(self, omml_inner):
        self.eq += 1
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.tab_stops.add_tab_stop(Inches(1.75), WD_TAB_ALIGNMENT.CENTER)
        pf.tab_stops.add_tab_stop(Inches(3.5), WD_TAB_ALIGNMENT.RIGHT)
        pf.space_before, pf.space_after = Pt(3), Pt(3)
        p.add_run("\t")
        p._p.append(parse_xml(f'<m:oMath xmlns:m="{M}">{omml_inner}</m:oMath>'))
        r = p.add_run(f"\t({self.eq})"); set_font(r, 10)

    # ---- tables / figures ------------------------------------------------------------------
    def table(self, title, header, rows, bold_cells=(), widths=None, size=8):
        self.tab += 1
        cap = self.doc.add_paragraph()
        r = cap.add_run(f"TABLE {roman(self.tab)}"); set_font(r, 8, small_caps=True)
        fmt(cap, WD_ALIGN_PARAGRAPH.CENTER, before=6, after=0, keep_next=True)
        cap2 = self.doc.add_paragraph()
        add_text(cap2, title.upper(), 8)
        fmt(cap2, WD_ALIGN_PARAGRAPH.CENTER, after=3, keep_next=True)
        t = self.doc.add_table(rows=1 + len(rows), cols=len(header))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        widths = widths or [3.45 / len(header)] * len(header)
        for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
            gc.set(qn("w:w"), str(int(w * 1440)))
        for ri, row in enumerate([header] + rows):
            for ci, val in enumerate(row):
                c = t.cell(ri, ci)
                c.width = Inches(widths[ci])
                p = c.paragraphs[0]
                add_text(p, str(val), size, bold=(ri == 0) or ((ri, ci) in bold_cells))
                fmt(p, WD_ALIGN_PARAGRAPH.LEFT if ci == 0 else WD_ALIGN_PARAGRAPH.CENTER, keep_next=(ri < len(rows)))
                tcPr = c._tc.get_or_add_tcPr()
                borders = []
                if ri == 0: borders += ['<w:top w:val="single" w:sz="8" w:color="000000"/>',
                                        '<w:bottom w:val="single" w:sz="4" w:color="000000"/>']
                if ri == len(rows): borders += ['<w:bottom w:val="single" w:sz="8" w:color="000000"/>']
                if borders:
                    tcPr.append(parse_xml(f'<w:tcBorders {nsdecls("w")}>{"".join(borders)}</w:tcBorders>'))
        sp = self.doc.add_paragraph(); fmt(sp, after=2)
        sp.paragraph_format.line_spacing = Pt(4)

    def figure(self, path, caption, width=3.4):
        self.fig += 1
        p = self.doc.add_paragraph()
        fmt(p, WD_ALIGN_PARAGRAPH.CENTER, before=4, after=0, keep_next=True)
        if path and os.path.exists(path):
            p.add_run().add_picture(path, width=Inches(width))
        else:
            add_text(p, "[[Figure will appear after run_experiments.py has been executed]]", 8)
        c = self.doc.add_paragraph()
        add_text(c, f"Fig. {self.fig}. {caption}", 8)
        fmt(c, WD_ALIGN_PARAGRAPH.JUSTIFY, after=6)

    def two_columns(self):
        s = self.doc.add_section(WD_SECTION.CONTINUOUS)
        cols = s._sectPr.xpath("./w:cols")
        el = cols[0] if cols else parse_xml(f'<w:cols {nsdecls("w")}/>')
        el.set(qn("w:num"), "2"); el.set(qn("w:space"), "360")
        if not cols: s._sectPr.append(el)


def roman(n):
    out = ""
    for v, s in [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]:
        while n >= v: out += s; n -= v
    return out


# ----------------------------------------------------------------------------- OMML snippets
def r(t, plain=False):
    p = '<m:rPr><m:sty m:val="p"/></m:rPr>' if plain else ""
    return f'<m:r>{p}<m:t xml:space="preserve">{t}</m:t></m:r>'
def sub(b, s): return f"<m:sSub><m:e>{b}</m:e><m:sub>{s}</m:sub></m:sSub>"
def sup(b, s): return f"<m:sSup><m:e>{b}</m:e><m:sup>{s}</m:sup></m:sSup>"
def frac(n, d): return f"<m:f><m:num>{n}</m:num><m:den>{d}</m:den></m:f>"
def hat(b): return f'<m:acc><m:accPr><m:chr m:val="&#770;"/></m:accPr><m:e>{b}</m:e></m:acc>'
def bar(b): return f'<m:bar><m:barPr><m:pos m:val="top"/></m:barPr><m:e>{b}</m:e></m:bar>'
def paren(b): return f"<m:d><m:e>{b}</m:e></m:d>"
def absv(b): return f'<m:d><m:dPr><m:begChr m:val="|"/><m:endChr m:val="|"/></m:dPr><m:e>{b}</m:e></m:d>'
def sqrt(b): return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{b}</m:e></m:rad>'
def nsum(lo, hi, body):
    return (f'<m:nary><m:naryPr><m:chr m:val="&#8721;"/><m:limLoc m:val="undOvr"/></m:naryPr>'
            f"<m:sub>{lo}</m:sub><m:sup>{hi}</m:sup><m:e>{body}</m:e></m:nary>")


# ----------------------------------------------------------------------------- pipeline figure
def pipeline_figure(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    plt.rcParams.update({"font.family": "serif", "font.size": 7})
    fig, ax = plt.subplots(figsize=(3.4, 3.5)); ax.axis("off"); ax.set_xlim(0, 10); ax.set_ylim(-1.2, 12)
    def box(x, y, w, h, t, fc="white"):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.05", fc=fc, ec="k", lw=0.7))
        ax.text(x + w / 2, y + h / 2, t, ha="center", va="center")
    def arrow(x1, y1, x2, y2):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", lw=0.7))
    box(1, 10.3, 8, 1.3, "NASA cycle-level records\n(cycle, V, T, capacity; per cell)")
    box(1, 8.2, 8, 1.3, "Per-cell 3-cycle backward rolling means\n(vol_rolling_mean, temp_rolling_mean)")
    box(1, 6.1, 8, 1.3, "Validation split (P1 random, P2 LOBO, P3 chrono.)")
    box(1, 4.0, 8, 1.3, "StandardScaler fitted on training rows only")
    box(0.2, 1.4, 2.8, 1.6, "Ridge /\nRandom Forest", "white")
    box(3.6, 1.4, 2.8, 1.6, "Gradient\nBoosting", "white")
    box(7.0, 1.4, 2.8, 1.6, "LSTM\n(1-step, 5-win.)", "white")
    box(1, -0.5, 8, 1.1, "RMSE / MAE / R$^2$ on held-out data", "white")
    for y in (10.3, 8.2, 6.1): arrow(5, y, 5, y - 0.75)
    for x in (1.6, 5.0, 8.4): arrow(5, 4.0, x, 3.05)
    for x in (1.6, 5.0, 8.4): arrow(x, 1.4, 5, 0.65)
    fig.tight_layout(); fig.savefig(path, dpi=300); plt.close(fig)



def bw_figures(res_folder):
    """Regenerate the data figures in plain black and white from results.json / preds_lobo.csv."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np, pandas as pd
    plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.linewidth": 0.6})
    pr = pd.read_csv(os.path.join(res_folder, "preds_lobo.csv")); pr["id"] = pr["id"].astype(str)
    bats = list(pd.unique(pr["id"]))
    styles = ["-", "--", ":", "-."]
    marks = ["o", "s", "^", "v", "D", "x", "+", "*", "<", ">", "p", "h"]
    fig, ax = plt.subplots(figsize=(3.4, 2.2))
    for i, b in enumerate(bats):
        d = pr[pr["id"] == b]
        ax.plot(d["cycle"], d["capacity"], color="k", lw=0.7, ls=styles[i % 4], marker=marks[i % len(marks)],
                ms=2, markevery=max(1, len(d) // 6), label=b)
    ax.set_xlabel("Cycle"); ax.set_ylabel("Capacity (Ah)")
    ax.legend(fontsize=5, ncol=3 if len(bats) > 8 else 2, frameon=False, loc="upper right")
    fig.tight_layout(); fig.savefig(os.path.join(res_folder, "fig_trajectories.png"), dpi=300); plt.close(fig)
    bp = os.path.join(res_folder, "best_model.txt")
    best = open(bp).read().strip() if os.path.exists(bp) else "gbr"
    col = "pred_" + best if "pred_" + best in pr.columns else "pred_gbr"
    fig, axs = plt.subplots(2, 2, figsize=(3.4, 2.8), sharey=True)
    for ax, b in zip(axs.ravel(), bats[:4]):
        d = pr[pr["id"] == b]
        ax.plot(d["cycle"], d["capacity"], color="k", lw=1, label="Measured")
        ax.plot(d["cycle"], d[col], color="k", lw=1, ls="--", label="Estimated")
        ax.set_title(f"held-out {b}", fontsize=7)
    for ax in axs[:, 0]: ax.set_ylabel("Capacity (Ah)")
    for ax in axs[-1, :]: ax.set_xlabel("Cycle")
    axs[0, 0].legend(fontsize=6, frameon=False)
    fig.tight_layout(); fig.savefig(os.path.join(res_folder, "fig_lobo_pred.png"), dpi=300); plt.close(fig)
    R = json.load(open(os.path.join(res_folder, "results.json")))
    sd = R["sens_gbr"]; M = np.array(sd["rmse"])
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    im = ax.imshow(M, cmap="gray_r", aspect="auto", vmin=M.min(), vmax=M.max() + 0.35 * (M.max() - M.min()))
    ax.set_xticks(range(len(sd["max_depth"]))); ax.set_xticklabels(sd["max_depth"])
    ax.set_yticks(range(len(sd["learning_rate"]))); ax.set_yticklabels(sd["learning_rate"])
    ax.set_xlabel("max_depth"); ax.set_ylabel("learning_rate")
    thr = M.min() + 0.5 * (M.max() - M.min())
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            ax.text(j, i, f"{M[i, j]:.3f}", ha="center", va="center", fontsize=6, color="w" if M[i, j] > thr + 0.15 * (M.max() - M.min()) else "k")
    fig.colorbar(im, ax=ax, label="LOBO RMSE (Ah)")
    fig.tight_layout(); fig.savefig(os.path.join(res_folder, "fig_sensitivity.png"), dpi=300); plt.close(fig)

# ----------------------------------------------------------------------------- narrative from results
def rank_text(R):
    L = R.d["lobo"]
    order = sorted(R.models("lobo"), key=lambda m: L[m]["pooled"]["rmse"])
    return order


def near_tie(R, tol=0.05):
    L = R.d["lobo"]
    order = [m for m in sorted(R.models("lobo"), key=lambda m: L[m]["pooled"]["rmse"]) if m != "mean"]
    top = L[order[0]]["pooled"]["rmse"]
    return [m for m in order if L[m]["pooled"]["rmse"] <= top * (1 + tol)]


def pct(a, b):  # how much lower a is than b, in percent
    return (b - a) / b * 100


def build(res_folder, out):
    R = Res(res_folder)
    os.makedirs(res_folder, exist_ok=True)
    pipe = os.path.join(res_folder, "fig_pipeline.png"); pipeline_figure(pipe)
    try:
        bw_figures(res_folder)
    except Exception as e:
        print("bw figures skipped:", e)
    P = Paper(); d = P.doc
    xp = os.path.join(res_folder, "extra.json")
    E = json.load(open(xp)) if os.path.exists(xp) else None
    ok = R.ok()
    nB = R.g("meta", "n_batteries") if ok else None
    nR = R.g("meta", "n_rows") if ok else None
    lstm = ok and R.g("meta", "lstm_available")
    order = rank_text(R) if ok else []
    L = R.d["lobo"] if ok else {}
    best = next((m for m in order if m != "mean"), None) if ok else None
    gb, rf = (L.get("gbr", {}).get("pooled"), L.get("rf", {}).get("pooled")) if ok else (None, None)

    # ============================================================ title block (single column)
    p = d.add_paragraph()
    add_text(p, "Leakage-Aware Benchmarking of Tree Ensembles and Recurrent Networks for "
                "Lithium-ion Battery Capacity Estimation from Cycle-Level Summaries", 24)
    fmt(p, WD_ALIGN_PARAGRAPH.CENTER, after=8, line=0.95)
    authors = [("Archard Garcia", "archard.garcia@binus.ac.id"),
               ("Gavin Amos Junior", "gavin.junior@binus.ac.id"),
               ("Jason Anthonio", "jason.anthonio@binus.ac.id"),
               ("Yanfi Yanfi", "eufrasia.yan.fi@binus.ac.id")]
    t = d.add_table(rows=1, cols=4); t.autofit = False
    for i, (n, e) in enumerate(authors):
        c = t.cell(0, i); c.width = Inches(1.8)
        pp = c.paragraphs[0]
        add_text(pp, n, 11); pp.add_run().add_break()
        add_text(pp, "Bina Nusantara University", 9, italic=True); pp.add_run().add_break()
        add_text(pp, "Tangerang, Indonesia", 9, italic=True); pp.add_run().add_break()
        add_text(pp, e, 8)
        fmt(pp, WD_ALIGN_PARAGRAPH.CENTER)
    P.para("", after=4)
    P.two_columns()

    # ============================================================ abstract
    if ok:
        ab_res = (f"On {nR} cycle records from {nB} cells, we compare a mean predictor, ridge regression, "
                  f"Random Forest, Gradient Boosting and LSTM networks under three protocols: a random 80/20 split, "
                  f"leave-one-battery-out (LOBO) validation, and a chronological within-cell split. Under LOBO, "
                  f"{LABEL[best]} achieved the lowest pooled RMSE ({f4(L[best]['pooled']['rmse'])} Ah, "
                  f"R² = {f4(L[best]['pooled']['r2'])})"
                  + ("; the leading models are within 5% of each other. " if len(near_tie(R)) > 1 else ". "))
        g_rand = R.g("random", "gbr", "seed42", "rmse")
        if gb and g_rand:
            ratio = gb["rmse"] / g_rand
            ab_res += (f"Gradient Boosting's LOBO RMSE is {ratio:.1f} times its random-split RMSE, "
                       f"showing how strongly the evaluation protocol shapes reported accuracy. ")
    else:
        ab_res = ("[[Results sentence: run run_experiments.py, then rebuild. It reports the best model under "
                  "leave-one-battery-out validation and the gap to the random-split protocol.]] ")
    abstract = ("Capacity estimation from cycle-level summaries is a basic building block of state-of-health tracking in "
                "battery management systems. Most published comparisons on the NASA cycle data shuffle rows before "
                "splitting them, which puts neighbouring cycles of one cell on both sides of the split, and they often "
                "give LSTM models sequences of length one. We re-evaluate classical and recurrent regressors with "
                "splits that mimic real use, namely an unseen cell and later cycles of a known cell, using "
                "backward-looking rolling features and scalers fitted on training data only. " + ab_res +
                "Feature ablation, hyper-parameter sensitivity, temperature groups, run time and permutation "
                "importance are reported as well, and the code is public.")
    pa = P.doc.add_paragraph()
    add_text(pa, "Abstract—", 9, bold=True, italic=True); add_text(pa, abstract, 9, bold=True)
    fmt(pa, after=4)
    pk = P.doc.add_paragraph()
    add_text(pk, "Index Terms—", 9, bold=True, italic=True)
    add_text(pk, "lithium-ion battery, capacity estimation, state of health, gradient boosting, LSTM, "
                 "leave-one-battery-out validation", 9, bold=True)
    fmt(pk, after=4)

    # ============================================================ I. Introduction
    P.h1("Introduction")
    P.body("Lithium-ion cells are used in electric vehicles, consumer electronics and grid storage. With cycling, "
           "growth of the solid-electrolyte interphase, loss of active material and lithium plating gradually reduce "
           "capacity [1]. A battery management system (BMS) relies on the current capacity, or on the state of "
           "health (SOH) derived from it, to set charging limits and to schedule replacement. Data-driven estimators "
           "need no electrochemical model, which is why they have attracted so much work; [2] and [3] survey it.")
    P.body("This paper looks at capacity estimation: given the cycle index, a discharge-voltage summary and a "
           "temperature summary for one cycle, predict the measured capacity of that cycle. Forecasting future "
           "capacity is a different task and is not attempted here. Two habits in the literature on the public NASA "
           "cell data make reported scores hard to interpret. Rows of the same cell are usually shuffled into "
           "training and test sets, and because neighbouring cycles are almost identical, the score mostly reflects "
           "interpolation inside a cell rather than transfer to a new one; the need for grouped validation with "
           "dependent data is well known [4]. In addition, LSTMs are often compared with tree ensembles after being "
           "fed sequences of length one, which removes the temporal structure they are meant to exploit.")
    P.body("Existing comparisons typically report accuracy for a single random split, give the recurrent baseline "
           "no real temporal context, and say little about cost or about which inputs a model depends on when it "
           "meets a new cell. We therefore look at four things that matter in deployment: accuracy under splits "
           "that match use, generalisation to unseen cells and across temperature groups, measured training and "
           "inference time, and permutation importance on held-out cells.")
    P.body("The contributions are as follows.")
    P.bullet("Evaluation protocol.", "Every model is scored under random, leave-one-battery-out and chronological "
             "splits, with scalers and rolling features built so that nothing from the test data reaches training. "
             "The change in error caused by the protocol is quantified.")
    P.bullet("Recurrent baseline.", "The one-step LSTM of earlier work is compared with an LSTM that sees real "
             "five-cycle windows, so the effect of the architecture can be separated from the effect of degenerate input.")
    P.bullet("Supporting analyses.", "These cover ablation of the rolling features and the cycle index, "
             "hyper-parameter sensitivity of Gradient Boosting and Random Forest, errors by temperature group, "
             "training and inference time, and permutation importance on held-out cells.")
    P.bullet("Reproducibility.", "Code, seeds and the script that generates the tables are public.")
    P.body("No new learning algorithm is proposed. The value of the work lies in a careful, reproducible assessment "
           "of established methods on a small benchmark, and in being clear about what such a benchmark can and "
           "cannot show.")

    # ============================================================ II. Related work
    P.h1("Related Work")
    P.body("The NASA Prognostics Center of Excellence cells [5] have served as a common benchmark since the Bayesian "
           "health-monitoring work of Saha et al. [6]. Roman et al. describe a machine-learning pipeline for "
           "state-of-health estimation [7]. On the tree-ensemble side, Jafari et al. use extreme gradient boosting "
           "for online estimation [8], and Xiao et al. pair XGBoost with Bayesian hyper-parameter optimisation and "
           "TreeSHAP explanations [9]. For recurrent models, Liu et al. estimate state of health from "
           "charging-process indicators with an LSTM [10], and Uddin et al. apply a sliding-window LSTM to NASA "
           "randomised-usage data [11].")
    P.body("Feature construction and validation have also been studied. Greenbank and Howey automate feature "
           "extraction and selection for capacity-fade models [12], while Geslin et al. caution that features "
           "encoding cycling conditions can inflate accuracy when the goal is to detect cell-to-cell variability [13]. "
           "Huotari et al. compare seven methods for SOH time-series prediction and check the best one with "
           "walk-forward validation [14].")
    P.body("Outside batteries, Grinsztajn et al. found tree-based models still strong on medium-sized tabular "
           "data [15], and Shwartz-Ziv and Armon reported XGBoost to be competitive with recent deep tabular "
           "models [16]. This motivates the comparison here without settling it, because a cycle-level battery table "
           "is small and strongly autocorrelated, and the winner may depend on how the data are split. For that "
           "reason this paper concentrates on the validation protocol instead of on a new model.")

    P.h1("Dataset and Problem Formulation")
    P.h2("Data")
    cells = (f"{nB} cells ({', '.join(R.g('meta', 'batteries'))})" if ok else "[[N]] cells ([[IDs]])")
    rows = f"{nR:,}" if ok else "[[N]]"
    mc = R.g("meta", "min_cycles") if ok else None
    if ok and mc:
        nall, rall = R.g("meta", "n_batteries_all"), R.g("meta", "n_rows_all")
        P.body(f"The distributed table holds {rall:,} records from {nall} cells, but many of those cells have only a handful "
               f"of cycles (the smallest has a single record) and cannot be held out in any useful way. Only the "
               f"{nB} cells with at least {mc} cycles ({nR:,} records) are kept. Capacity levels differ a lot from "
               f"one cell to the next, and a model that has never seen a cell cannot know its offset, which is the "
               f"main difficulty of the leave-one-battery-out protocol described below.")
    P.body(f"The data are a cycle-level table derived from the NASA battery aging data [5] and shared on Kaggle. "
           f"After filtering it has {rows} discharge-cycle records from {cells}. A record gives the cell identifier, "
           f"the cycle index, a voltage and a temperature summary, the measured capacity in Ah, and, where present, "
           f"the derived columns SOH and RUL (Table I). Both derived columns come from the capacity trajectory of the "
           f"same cell, so they are left out of the inputs; keeping them would leak the target.")
    if ok:
        P.body(f"Measured capacity ranges from {R.g('meta','capacity_min'):.2f} to {R.g('meta','capacity_max'):.2f} Ah "
               f"(mean {R.g('meta','capacity_mean'):.2f} Ah). Fig. 1 shows the capacity trajectory of every cell.")
    else:
        P.body("Measured capacity ranges from [[min]] to [[max]] Ah. Fig. 1 shows the capacity trajectory of every cell.")
    P.figure(os.path.join(res_folder, "fig_trajectories.png"), "Capacity of each cell versus cycle index.")
    P.table("Layout of the cycle-level table (first rows)",
            ["ID", "cycle", "V", "T (°C)", "cap. (Ah)", "SOH"],
            [["b0005", "1", "3.53", "32.54", "1.86", "1.00"], ["b0005", "2", "3.54", "32.64", "1.85", "0.99"],
             ["b0005", "3", "3.55", "32.52", "1.84", "0.98"]],
            widths=[0.65, 0.5, 0.5, 0.6, 0.65, 0.5])
    P.h2("Formulation")
    P.body("Write u_{k} = (k, V_{k}, T_{k}) for the summary of cycle k of a cell and C_{k} for its measured capacity. The aim "
           "is a function f with f(u_{k}, history of u) close to C_{k}. Earlier cycles of the same cell enter only "
           "through the rolling features; later cycles, and any capacity value from the test cell, are never used.")

    # ============================================================ IV. Methodology
    P.h1("Methodology")
    P.figure(pipe, "Experimental pipeline. Scaling is fitted on the training rows of each split only.")
    P.h2("Health indicators")
    P.body("Voltage and temperature are smoothed within each cell by a backward-looking rolling mean over a window of "
           "M = 3 cycles:")
    P.equation(sub(r("x̄"), r("k")) .replace("<m:r><m:t xml:space=\"preserve\">x̄</m:t></m:r>", bar(r("x"))) +
               r("=") + frac(r("1"), r("M")) + nsum(r("i=0"), r("M-1"), sub(r("x"), r("k-i"))))
    P.body("where x is voltage or temperature. In the first cycles of a cell fewer than M values exist, and the mean is "
           "taken over those available. Because the window stops at cycle k, no future information leaks in. The "
           "input vector is therefore the cycle index, voltage, temperature, vol_rolling_mean and temp_rolling_mean.")
    P.h2("Models")
    P.body("Data-driven models are used because the cell chemistry and load profiles are not specified well enough for a physics-based model, and the tabular summaries are small enough for tree ensembles, which usually perform well on such data, to be trained in seconds. The recurrent network tests whether sequence context adds anything. A mean predictor and ridge regression (α = 1) serve as references. Random Forest [17] has 100 trees. Gradient "
           "Boosting [18] has 100 trees, a learning rate of 0.05 and depth 5, and minimises squared error. The LSTM [19] "
           "has one layer of 64 units, 20% dropout, a 32-unit ReLU layer and a linear output, and is trained with Adam on "
           "MSE for 50 epochs with batch size 16. It is trained twice, once on sequences of length one as in earlier "
           "work and once on five-cycle windows built inside each cell, with the first cycles padded by the first "
           "record. Ridge and the tree models come from scikit-learn [20]. Model seeds are fixed at 42, and the "
           "random-split experiment also varies the split seed.")
    P.h2("Validation protocols")
    P.bullet("P1 (random).", "An 80/20 random row split, as in the earlier version of this work. We report seed 42 "
             "and the mean and standard deviation over ten further seeds.")
    P.bullet("P2 (leave-one-battery-out).", "Each cell is held out in turn and the others form the training set. "
             "This measures generalisation to an unseen cell and is the primary protocol.")
    P.bullet("P3 (chronological).", "Within each cell the first 70% of cycles are used for training and the last 30% "
             "for testing, which measures extrapolation to later ageing stages of known cells.")
    P.body("In every split a StandardScaler is fitted on the training rows only and then applied to the test rows.")
    P.h2("Metrics")
    P.body("With y_{i} the measured and ŷ_{i} the estimated capacity of N test cycles, and ȳ the mean measured capacity,")
    P.equation(r("RMSE") + r("=") + sqrt(frac(r("1"), r("N")) + nsum(r("i=1"), r("N"), sup(paren(sub(r("y"), r("i")) + r("−") + sub(hat(r("y")), r("i"))), r("2")))))
    P.equation(r("MAE") + r("=") + frac(r("1"), r("N")) + nsum(r("i=1"), r("N"), absv(sub(r("y"), r("i")) + r("−") + sub(hat(r("y")), r("i")))))
    P.equation(sup(r("R"), r("2")) + r("=") + r("1") + r("−") +
               frac(nsum(r("i=1"), r("N"), sup(paren(sub(r("y"), r("i")) + r("−") + sub(hat(r("y")), r("i"))), r("2"))),
                    nsum(r("i=1"), r("N"), sup(paren(sub(r("y"), r("i")) + r("−") + bar(r("y"))), r("2")))))
    P.body("Under LOBO and P3 the held-out predictions of all cells are pooled before the metrics are computed; per-cell values are reported too.")

    # ============================================================ V. Results
    P.h1("Results")
    P.h2("Overall comparison")
    if ok:
        names = [LABEL[m] for m in order]
        txt = (f"Table II reports pooled LOBO results over the {nB} held-out cells. {LABEL[best]} obtained the lowest "
               f"RMSE ({f4(L[best]['pooled']['rmse'])} Ah). The ranking by RMSE is " +
               "; ".join(f"{LABEL[m]} ({f4(L[m]['pooled']['rmse'])})" for m in order) + ". ")
        if gb and rf:
            q = pct(gb["rmse"], rf["rmse"])
            txt += (f"Gradient Boosting's RMSE is {abs(q):.1f}% {'lower' if q > 0 else 'higher'} than that of Random Forest. ")
        nt = near_tie(R)
        if len(nt) > 1:
            txt += (f"{', '.join(LABEL[m] for m in nt)} are within 5% of one another, so with this number of cells "
                    f"the differences among them should not be read as a ranking. ")
        mean_r2 = L["mean"]["pooled"]["r2"]
        txt += (f"All models are compared with a mean predictor (RMSE {f4(L['mean']['pooled']['rmse'])} Ah, "
                f"R² {f4(mean_r2)}) that ignores the inputs.")
        try:
            from scipy.stats import wilcoxon
            cells_ = R.g("meta", "batteries"); pv = []
            for m in order:
                if m in (best, "mean"): continue
                pv.append((m, wilcoxon([L[best]["per_battery"][c]["rmse"] for c in cells_],
                                       [L[m]["per_battery"][c]["rmse"] for c in cells_]).pvalue))
            if pv:
                sig = [LABEL[m] for m, p in pv if p < 0.05]
                txt += (f" Paired Wilcoxon signed-rank tests on the per-cell RMSE (n = {nB}) compare {LABEL[best]} with "
                        f"each other model: " + "; ".join(f"{LABEL[m]} p = {p:.3f}" for m, p in pv) + ". "
                        + (f"Only {', '.join(sig)} differ at the 0.05 level, and no correction for multiple comparisons "
                           f"is applied." if sig else "None of these differences is significant at the 0.05 level."))
        except Exception:
            pass
        P.body(txt)
        rowsT = [[LABEL[m], f4(L[m]["pooled"]["rmse"]), f4(L[m]["pooled"]["mae"]), f4(L[m]["pooled"]["r2"])] for m in order]
        P.table("Pooled leave-one-battery-out performance", ["Model", "RMSE (Ah)", "MAE (Ah)", "R²"], rowsT,
                bold_cells={(1, 1), (1, 2), (1, 3)} if True else set(), widths=[1.45, 0.7, 0.7, 0.6])
    else:
        P.body("[[Results narrative and Table II appear after run_experiments.py is executed.]]")
        P.table("Pooled leave-one-battery-out performance", ["Model", "RMSE (Ah)", "MAE (Ah)", "R²"],
                [["[[XX]]"] * 4], widths=[1.45, 0.7, 0.7, 0.6])
    P.h2("Cell-to-cell variability")
    if ok:
        per = L["gbr"]["per_battery"] if "gbr" in L else L[best]["per_battery"]
        lo = min(per, key=lambda b: per[b]["rmse"]); hi = max(per, key=lambda b: per[b]["rmse"])
        P.body(f"Table III gives the RMSE of each cell. For {LABEL['gbr'] if 'gbr' in L else LABEL[best]} it ranges from "
               f"{f4(per[lo]['rmse'])} Ah (cell {lo}) to {f4(per[hi]['rmse'])} Ah (cell {hi}), so a single pooled "
               f"number hides large differences between cells.")
        cols = [m for m in ("ridge", "rf", "gbr", "lstm_w5") if m in L]
        P.table("Per-cell RMSE (Ah) under LOBO", ["Cell"] + [LABEL[m].replace(" (5-cycle window)", " (win.)") for m in cols],
                [[b] + [f4(L[m]["per_battery"][b]["rmse"]) for m in cols]
                 for b in sorted(R.g("meta", "batteries"), key=lambda c: -R.g("meta", "rows_per_battery")[c])[:14]],
                widths=[0.6] + [2.85 / len(cols)] * len(cols), size=7)
    else:
        P.body("[[Per-cell RMSE narrative and Table III appear after the experiments are run.]]")
        P.table("Per-cell RMSE (Ah) under LOBO", ["Cell", "Ridge", "RF", "GBR"], [["[[XX]]"] * 4], widths=[0.6, 0.95, 0.95, 0.95])
    P.figure(os.path.join(res_folder, "fig_lobo_pred.png"),
             "Measured and estimated capacity for held-out cells under LOBO (best model by pooled RMSE).")
    P.h2("Effect of the validation protocol")
    if ok:
        mods = [m for m in ("rf", "gbr", "lstm_w5") if m in L]
        rows_p = []
        for m in mods:
            r1 = R.g("random", m); mean = r1.get("mean") if r1 else None
            rows_p.append([LABEL[m], f4(r1["seed42"]["rmse"]),
                           f"{mean['rmse']:.4f}±{r1['std']['rmse']:.4f}" if mean else "n/a",
                           f4(L[m]["pooled"]["rmse"]), f4(R.g("chrono", m, "rmse"))])
        P.table("RMSE (Ah) by validation protocol", ["Model", "P1 s42", "P1 mean±sd", "P2 LOBO", "P3 chrono."],
                rows_p, widths=[1.05, 0.55, 0.9, 0.55, 0.55], size=7)
        rfm, gbm = R.g("random", "rf", "mean"), R.g("random", "gbr", "mean")
        if rfm and gbm:
            rs, gs = R.g("random", "rf", "std", "rmse"), R.g("random", "gbr", "std", "rmse")
            rf42, gb42 = R.g("random", "rf", "seed42", "rmse"), R.g("random", "gbr", "seed42", "rmse")
            txt = (f"Across ten random splits the mean RMSE is {f4(rfm['rmse'])}±{f4(rs)} Ah for Random Forest and "
                   f"{f4(gbm['rmse'])}±{f4(gs)} Ah for Gradient Boosting. ")
            if (gbm["rmse"] < rfm["rmse"]) != (gb42 < rf42):
                txt += "The ordering of the two models at seed 42 does not hold on average. "
            if abs(gbm["rmse"] - rfm["rmse"]) < max(rs, gs):
                txt += ("The difference between the two is smaller than the split-to-split spread, so under a random "
                        "split they cannot be separated.")
            else:
                txt += (f"{'Gradient Boosting' if gbm['rmse'] < rfm['rmse'] else 'Random Forest'} is ahead on average, "
                        f"by more than the split-to-split spread.")
            if "lstm_w5" in R.d["random"] and "mean" in R.d["random"]["lstm_w5"]:
                txt += " For the LSTM the mean and standard deviation cover only two further seeds (0 and 1)."
            P.body(txt)
        if gb:
            r42 = R.g("random", "gbr", "seed42", "rmse"); ratio = gb["rmse"] / r42
            if ratio > 1.15:
                P.body(f"Table IV shows that the random split is optimistic: the LOBO RMSE of Gradient Boosting "
                       f"({f4(gb['rmse'])} Ah) is {ratio:.1f} times its random-split RMSE ({f4(r42)} Ah). A "
                       f"random split lets a model interpolate between neighbouring cycles of the same cell, so "
                       f"it overstates the accuracy that can be expected on a new cell.")
            else:
                P.body(f"Table IV shows that for Gradient Boosting the LOBO RMSE ({f4(gb['rmse'])} Ah) is close to the "
                       f"random-split RMSE ({f4(r42)} Ah) in this data set, so the protocol had a small effect here.")
        if E and "interp" in E:
            I = E["interp"]
            P.body(f"A simple check shows how much of the random-split result is interpolation. For each test row, a straight line "
                   f"between the two nearest training cycles of the same cell gives an RMSE of {f4(I['seed42_rmse'])} Ah at seed 42 "
                   f"({f4(I['mean_rmse'])} Ah averaged over ten seeds), lower than every trained model in Table IV. The median "
                   f"change in capacity between consecutive cycles is only {f4(I['median_step'])} Ah, against a standard deviation of "
                   f"{f4(I['std_capacity'])} Ah for the whole data set. Under P1 a model is therefore rewarded for remembering "
                   f"neighbouring cycles of a cell, not for learning degradation.")
    else:
        P.body("[[Protocol-effect narrative and Table IV appear after the experiments are run.]]")
        P.table("RMSE (Ah) by validation protocol", ["Model", "P1 s42", "P1 mean±sd", "P2 LOBO", "P3 chrono."],
                [["[[XX]]"] * 5], widths=[1.05, 0.55, 0.9, 0.55, 0.55], size=7)
    if ok:
        ch = R.d["chrono"]
        chb = min((m for m in ch if m != "mean"), key=lambda m: ch[m]["rmse"])
        if chb == best:
            P.body(f"Under the chronological split (P3) the same model leads: {LABEL[chb]} with RMSE {f4(ch[chb]['rmse'])} Ah.")
        else:
            P.body(f"Under the chronological split (P3) the lowest RMSE is obtained by {LABEL[chb]} ({f4(ch[chb]['rmse'])} Ah) "
                   f"rather than {LABEL[best]} ({f4(ch[best]['rmse'])} Ah). The ordering of models therefore depends on the "
                   f"protocol: P2 tests an unseen cell, whereas P3 tests later cycles of cells seen in training.")
    P.h2("Ablation of features")
    if ok:
        A = R.d["ablation"]
        P.table("LOBO RMSE (Ah) for feature subsets", ["Feature set", "RF", "GBR"],
                [[FS_LABEL[k], f4(A[k]["rf"]["rmse"]), f4(A[k]["gbr"]["rmse"])] for k in A], widths=[2.0, 0.7, 0.7])
        full, raw = A["full"]["gbr"]["rmse"], A["raw"]["gbr"]["rmse"]
        q = pct(full, raw)
        nc = A["full_no_cycle"]["gbr"]["rmse"]
        P.body(f"Adding the rolling means changes the Gradient Boosting LOBO RMSE from {f4(raw)} to {f4(full)} Ah "
               f"({abs(q):.1f}% {'lower' if q > 0 else 'higher'}). Removing the cycle index gives {f4(nc)} Ah "
               f"(Table V), which indicates how much of the accuracy depends on the cycle counter rather than "
               f"on the measured signals. Impurity importances of a model fitted on all cells are "
               + ", ".join(f"{k} {v:.2f}" for k, v in sorted(R.d['importance'].items(), key=lambda kv: -kv[1])) + ".")
    else:
        P.body("[[Ablation narrative and Table V appear after the experiments are run.]]")
        P.table("LOBO RMSE (Ah) for feature subsets", ["Feature set", "RF", "GBR"], [["[[XX]]"] * 3], widths=[2.0, 0.7, 0.7])
    P.h2("Hyper-parameter sensitivity")
    if ok:
        s = R.d["sens_gbr"]; flat = [v for row in s["rmse"] for v in row]
        P.body(f"Fig. 4 shows the Gradient Boosting LOBO RMSE over {len(flat)} learning-rate and depth combinations "
               f"(100 trees). The RMSE ranges from {f4(min(flat))} to {f4(max(flat))} Ah. Varying the number of trees "
               f"over {s_list(R.d['sens_gbr_n']['n_estimators'])} gives {f4(min(R.d['sens_gbr_n']['rmse']))} to "
               f"{f4(max(R.d['sens_gbr_n']['rmse']))} Ah. The default configuration of Section IV is therefore "
               f"{'inside' if min(flat) <= gb['rmse'] <= max(flat) else 'outside'} the range explored. "
               + (f"The spread between the best and worst setting is {(max(flat) / min(flat) - 1) * 100:.0f}%, so tuning "
                  f"matters; we kept the default setting rather than selecting the best grid cell on the test cells, "
                  f"which would give an optimistic estimate."
                  if max(flat) / min(flat) > 1.2 else
                  "The small spread indicates that the result does not depend strongly on tuning."))
    else:
        P.body("[[Sensitivity narrative appears after the experiments are run.]]")
    P.figure(os.path.join(res_folder, "fig_sensitivity.png"), "Gradient Boosting LOBO RMSE versus learning rate and depth.")
    P.h2("Recurrent models")
    if ok and lstm:
        t1, w5 = L["lstm_t1"]["pooled"]["rmse"], L["lstm_w5"]["pooled"]["rmse"]
        P.body(f"With one-step sequences the LSTM has a LOBO RMSE of {f4(t1)} Ah; with five-cycle windows it is "
               f"{f4(w5)} Ah. Under the chronological split the corresponding values are "
               f"{f4(R.d['chrono']['lstm_t1']['rmse'])} and {f4(R.d['chrono']['lstm_w5']['rmse'])} Ah. Gradient Boosting "
               f"reaches {f4(gb['rmse'])} Ah under LOBO. A one-step LSTM has no recurrence to "
               f"exploit and acts as a small feed-forward network, so its result should not be read as evidence "
               f"about recurrent models in general.")
    elif ok:
        P.body("The LSTM runs were skipped because TensorFlow was not available when the experiments were executed. "
               "[[Re-run run_experiments.py with TensorFlow installed to fill this subsection.]]")
    else:
        P.body("[[LSTM comparison appears after the experiments are run with TensorFlow.]]")

    P.h2("Operating-condition groups")
    if E:
        C = E["conditions"]
        cols_c = [m for m in ("ridge", "rf", "gbr", "lstm_w5") if m in C["low"]["metrics"]]
        P.table("Pooled LOBO RMSE (Ah) by temperature group",
                ["Group (mean temp., cells)"] + [LABEL[m].replace(" (5-cycle window)", " (win.)").replace("Ridge regression", "Ridge") for m in cols_c],
                [[f"{g} ({C[g]['temp_min']:.1f}–{C[g]['temp_max']:.1f} °C, {len(C[g]['cells'])})"] +
                 [f4(C[g]["metrics"][m]["rmse"]) for m in cols_c] for g in ("low", "mid", "high")],
                widths=[1.2] + [2.25 / len(cols_c)] * len(cols_c), size=7)
        win = {g: min((m for m in C[g]["metrics"] if m != "mean"), key=lambda m: C[g]["metrics"][m]["rmse"]) for g in C}
        gbr_r = [C[g]["metrics"]["gbr"]["rmse"] for g in C] if "gbr" in C["low"]["metrics"] else None
        P.body("To check robustness across operating conditions, the cells were split into three groups by their mean "
               "measured battery temperature (Table VI). The lowest-error model is "
               + ", ".join(f"{LABEL[win[g]]} in the {g}-temperature group" for g in ("low", "mid", "high")) + ". "
               + ("The same model leads in every group. " if len(set(win.values())) == 1 else "No single model leads in every group. ")
               + (f"The Gradient Boosting RMSE varies between {f4(min(gbr_r))} and {f4(max(gbr_r))} Ah across groups. " if gbr_r else "")
               + "Temperature here is the measured battery temperature, not a controlled ambient setting, and each "
                 "group holds few cells, so this is an indication of robustness rather than a full study of operating conditions.")
    else:
        P.body("[[Temperature-group analysis: run extra_analysis.py, then rebuild.]]")
        P.table("Pooled LOBO RMSE (Ah) by temperature group", ["Group", "Ridge", "RF", "GBR"], [["[[XX]]"] * 4],
                widths=[1.2, 0.75, 0.75, 0.75], size=7)
    if E and "fade" in E:
        Fd = E["fade"]
        order = sorted(Fd, key=lambda b: Fd[b]["T"])
        P.table("Observed capacity fade per cell", ["Cell", "Cycles", "Mean T (°C)", "Fade (%)", "Fade (% / cycle)"],
                [[b, str(Fd[b]["n"]), f"{Fd[b]['T']:.1f}", f"{Fd[b]['fade_pct']:.1f}", f"{Fd[b]['fade_per_cycle']:.2f}"] for b in order],
                widths=[0.6, 0.55, 0.75, 0.6, 0.9], size=7)
        cold = [Fd[b]["fade_per_cycle"] for b in order if Fd[b]["T"] < 10]
        hot = [Fd[b]["fade_per_cycle"] for b in order if Fd[b]["T"] > 30]
        P.body(f"Table VII gives the fade, the drop from the mean of the first 10% of a cell's cycles to the mean of the last 10%. Most cells lose "
               f"16 to 36% of capacity over the recorded cycles. The four cells near 8 to 9 °C lose {min(cold):.2f} to {max(cold):.2f}% per "
               f"cycle and the four near 31 to 33 °C lose {min(hot):.2f} to {max(hot):.2f}% per cycle. This is an observation, "
               f"not a causal estimate: temperature, discharge profile and cut-off voltage differ between groups, and B0053 has "
               f"only 45 cycles and a small recorded fade.")
    P.h2("Computational cost")
    if E:
        K = E["cost"]["models"]
        order_k = [m for m in ("ridge", "rf", "gbr", "lstm_t1", "lstm_w5") if m in K]
        P.table("Training and inference cost", ["Model", "Training (s)", "Inference (ms / 1000 rows)"],
                [[LABEL[m], f"{K[m]['fit_s']:.2f}", f"{K[m]['predict_ms_per_1000']:.2f}"] for m in order_k],
                widths=[1.5, 0.9, 1.05])
        t = (f"Table VIII lists the time to train each model once on all {E['cost']['n_rows']:,} records and the time to "
             f"predict, measured on {E['cost']['platform']} without a GPU. Gradient Boosting trains in "
             f"{K['gbr']['fit_s']:.2f} s and Random Forest in {K['rf']['fit_s']:.2f} s. ")
        if "lstm_w5" in K:
            t += (f"The 5-cycle LSTM needs {K['lstm_w5']['fit_s']:.1f} s, about {K['lstm_w5']['fit_s'] / max(K['gbr']['fit_s'], 1e-9):.0f} "
                  f"times the Gradient Boosting training time. ")
        else:
            t += "LSTM training times were not measured in this run. "
        t += "Timings depend on hardware and implementation and are given as orders of magnitude."
        P.body(t)
    else:
        P.body("[[Computational-cost analysis: run extra_analysis.py, then rebuild.]]")
        P.table("Training and inference cost", ["Model", "Training (s)", "Inference (ms / 1000 rows)"], [["[[XX]]"] * 3],
                widths=[1.5, 0.9, 1.05])
    P.h2("Interpretability")
    if E:
        PM = E["permutation"]
        feats = sorted(PM["gbr"], key=lambda f: -PM["gbr"][f]["mean"])
        P.table("Permutation importance on held-out cells (RMSE increase, Ah)", ["Feature", "Gradient Boosting", "Random Forest"],
                [[f, f"{PM['gbr'][f]['mean']:.4f}±{PM['gbr'][f]['sd']:.4f}", f"{PM['rf'][f]['mean']:.4f}±{PM['rf'][f]['sd']:.4f}"] for f in feats],
                widths=[1.4, 1.05, 1.0])
        P.body(f"Table IX reports how much the RMSE on a held-out cell increases when one input is shuffled, averaged over the "
               f"leave-one-battery-out folds (mean ± standard deviation across folds). For Gradient Boosting the largest "
               f"increase comes from {feats[0]} ({PM['gbr'][feats[0]]['mean']:.4f} Ah) followed by {feats[1]} "
               f"({PM['gbr'][feats[1]]['mean']:.4f} Ah). Values near zero or negative mean that the model does not rely on "
               f"that input for unseen cells. This differs in places from the impurity importances reported with the ablation, which "
               f"come from a fit on all cells. The near-zero importance of the temperature inputs should not be read as "
               f"temperature having no effect on ageing: temperature is almost constant within a cell, only a dozen cells are "
               f"available, and the voltage and cycle inputs carry overlapping information.")
    else:
        P.body("[[Permutation importance: run extra_analysis.py, then rebuild.]]")
        P.table("Permutation importance on held-out cells (RMSE increase, Ah)", ["Feature", "Gradient Boosting", "Random Forest"],
                [["[[XX]]"] * 3], widths=[1.4, 1.05, 1.0])

    # ============================================================ VI. Discussion
    P.h1("Discussion and Limitations")
    if ok:
        P.body(f"The main finding concerns method rather than models. {LABEL[best]} had the lowest pooled LOBO error of the "
               f"models tested, but the error depends heavily on which cell is held out, so the ranking should be "
               f"re-checked on other cells before it is generalised."
               + (" The ranking also changes between the unseen-cell and the later-cycle protocols (Section V-C), "
                  "so no single model can be called best without stating the deployment scenario."
                  if min((m for m in R.d['chrono'] if m != 'mean'), key=lambda m: R.d['chrono'][m]['rmse']) != best else ""))
    else:
        P.body("[[Main findings paragraph appears after the experiments are run.]]")
    P.body("Implications. A capacity estimate of this kind can feed SOH tracking and, with a degradation model on top, "
           "remaining-useful-life prediction. The error to plan around, though, is the one measured on unseen cells, "
           "not the one from a random split.")
    P.body("Limitations. First, all data come from one laboratory, and after filtering only " + (str(nB) if ok else "[[N]]") +
           " cells remain, so LOBO has few folds and nothing here supports claims about other chemistries, operating "
           "conditions or load profiles. Second, the inputs are per-cycle summaries; high-rate sensor streams may suit "
           "recurrent or convolutional models better. Third, the task is estimation of the current capacity, not "
           "forecasting. Fourth, no prediction intervals are given. Fifth, the cycle index is an input, and the ablation "
           "shows how much the models lean on it. Sixth, apart from the interpolation check in Section V-C, no per-cell curve-fitting or physics-based baseline was run, and cells with fewer than 40 cycles were excluded rather than used for training. Finally, hyper-parameters were not tuned per fold.")
    P.body("Future work should add datasets with other chemistries and temperatures, forecasting horizons, "
           "uncertainty estimates and physics-informed features.")

    # ============================================================ VII. Conclusion
    P.h1("Conclusion")
    if ok:
        P.body(f"This paper compared classical and recurrent regressors for Li-ion capacity estimation from cycle-level "
               f"summaries under random, leave-one-battery-out and chronological validation. {LABEL[best]} reached the "
               f"lowest pooled LOBO RMSE, {f4(L[best]['pooled']['rmse'])} Ah. The validation protocol changed the reported "
               f"accuracy noticeably, which argues for grouped validation in future work on these data. Code and scripts "
               f"are public.")
    else:
        P.body("[[Conclusion appears after the experiments are run.]]")

    P.para("Data and Code Availability", size=10, italic=True, before=6, after=2, align=WD_ALIGN_PARAGRAPH.LEFT)
    P.para("Code: https://github.com/archardddd16/nasabattery. Data: NASA battery data set [5] and its Kaggle "
           "cycle-level derivative (kaggle.com/datasets/yashxss/nasa-battery-cycle-level-dataset).", size=9, after=2)
    P.para("Author Contributions", size=10, italic=True, before=4, after=2, align=WD_ALIGN_PARAGRAPH.LEFT)
    P.para("A.G.: ideation, data preprocessing, modelling and experiments, writing. G.A.J. and J.A.: writing. "
           "Y.Y.: review and supervision.", size=9, after=4)

    # ============================================================ references
    P.h1("References") if False else None
    hp = d.add_paragraph(); r_ = hp.add_run("REFERENCES"); set_font(r_, 10)
    fmt(hp, WD_ALIGN_PARAGRAPH.CENTER, before=8, after=4, keep_next=True)
    refs = [
        'Y. Che, X. Hu, X. Lin, J. Guo, and R. Teodorescu, "Health prognostics for lithium-ion batteries: Mechanisms, methods, and prospects," Energy Environ. Sci., vol. 16, pp. 338–371, 2023, doi: 10.1039/D2EE03019E.',
        'K. Luo, X. Chen, H. Zheng, and Z. Shi, "A review of deep learning approach to predicting the state of health and state of charge of lithium-ion batteries," J. Energy Chem., vol. 74, pp. 159–173, 2022, doi: 10.1016/j.jechem.2022.06.049.',
        'A. Abualsaud and A. Massoud, "State-of-health and state-of-charge estimation in electric vehicles batteries: A survey on machine learning approaches," IEEE Access, vol. 12, 2024, doi: 10.1109/ACCESS.2024.3486989.',
        'D. R. Roberts et al., "Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure," Ecography, vol. 40, no. 8, pp. 913–929, 2017.',
        'B. Saha and K. Goebel, "Battery data set," NASA Ames Prognostics Data Repository, NASA Ames Research Center, Moffett Field, CA, USA, 2007. [Online]. Available: https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/',
        'B. Saha, K. Goebel, S. Poll, and J. Christophersen, "Prognostics methods for battery health monitoring using a Bayesian framework," IEEE Trans. Instrum. Meas., vol. 58, no. 2, pp. 291–296, Feb. 2009.',
        'D. Roman, S. Saxena, V. Robu, D. Flynn, and M. Pecht, "Machine learning pipeline for battery state-of-health estimation," Nat. Mach. Intell., vol. 3, pp. 447–456, 2021.',
        'Z. Jafari, Z. Shahbazi, Y. C. Byun, and S. J. Lee, "Lithium-ion battery estimation in online framework using extreme gradient boosting machine learning approach," Mathematics, vol. 10, no. 6, Art. no. 888, 2022, doi: 10.3390/math10060888.',
        'Z. Xiao, B. Jiang, J. Zhu, X. Wei, and H. Dai, "State of health estimation for lithium-ion batteries using an explainable XGBoost model with parameter optimization," Batteries, vol. 10, no. 11, Art. no. 394, 2024, doi: 10.3390/batteries10110394.',
        'K. Liu, L. Kang, and D. Xie, "Online state of health estimation of lithium-ion batteries based on charging process and long short-term memory recurrent neural network," Batteries, vol. 9, no. 2, Art. no. 94, 2023, doi: 10.3390/batteries9020094.',
        'K. Uddin, J. Schofield, and W. D. Widanage, "State of health estimation of lithium-ion batteries in vehicle-to-grid applications using recurrent neural networks for learning the impact of degradation stress factors," arXiv:2205.07561, 2022.',
        'S. Greenbank and D. Howey, "Automated feature extraction and selection for data-driven models of rapid battery capacity fade and end of life," arXiv:2101.04440, 2021.',
        'A. Geslin et al., "Selecting the appropriate features in battery lifetime predictions," Joule, vol. 7, no. 9, pp. 1956–1965, 2023, doi: 10.1016/j.joule.2023.07.021.',
        'M. Huotari, S. Arora, A. Malhi, and K. Främling, "Comparing seven methods for state-of-health time series prediction for the lithium-ion battery packs of forklifts," Appl. Soft Comput., Art. no. 107670, 2021, doi: 10.1016/j.asoc.2021.107670.',
        'L. Grinsztajn, E. Oyallon, and G. Varoquaux, "Why do tree-based models still outperform deep learning on tabular data?" arXiv:2207.08815, 2022.',
        'R. Shwartz-Ziv and A. Armon, "Tabular data: Deep learning is not all you need," Inf. Fusion, vol. 81, pp. 84–90, 2022.',
        'L. Breiman, "Random forests," Mach. Learn., vol. 45, no. 1, pp. 5–32, 2001.',
        'J. H. Friedman, "Greedy function approximation: A gradient boosting machine," Ann. Statist., vol. 29, no. 5, pp. 1189–1232, 2001.',
        'S. Hochreiter and J. Schmidhuber, "Long short-term memory," Neural Comput., vol. 9, no. 8, pp. 1735–1780, 1997.',
        'F. Pedregosa et al., "Scikit-learn: Machine learning in Python," J. Mach. Learn. Res., vol. 12, pp. 2825–2830, 2011.',
    ]
    for i, t in enumerate(refs, 1):
        p = d.add_paragraph()
        add_text(p, f"[{i}]\t{t}", 8)
        fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, after=1)
        p.paragraph_format.left_indent = Inches(0.3)
        p.paragraph_format.first_line_indent = Inches(-0.3)
        p.paragraph_format.tab_stops.add_tab_stop(Inches(0.3))
    d.save(out)
    print("saved", out)


def s_list(v):
    return ", ".join(str(x) for x in v)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--out", default="paper_revised.docx")
    a = ap.parse_args()
    build(a.results, a.out)
