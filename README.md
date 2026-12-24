# Lithium-Ion Battery Capacity Estimation: a Leakage-Aware Benchmark

Code for the paper *Leakage-Aware Benchmarking of Tree Ensembles and Recurrent Networks for Lithium-ion Battery
Capacity Estimation from Cycle-Level Summaries* (A. Garcia, G. A. Junior, J. Anthonio, Y. Yanfi).

The first version of this repository reported a single random 80/20 split. Nearby cycles of the same cell are almost
identical, so a random split mostly measures interpolation inside a cell. This version scores every model under three
protocols and adds the supporting analyses requested in peer review.

## Protocols

| ID | Protocol | What it tests |
|---|---|---|
| P1 | random 80/20 row split (seed 42, plus 10 seeds) | optimistic reference, as in v1 |
| P2 | leave-one-battery-out (LOBO), primary | an unseen cell |
| P3 | first 70% / last 30% of every cell | later cycles of a known cell |

Scalers are fitted on training rows only, rolling features look backwards inside each cell, and the derived SOH and
RUL columns are never used as inputs. Cells with fewer than 40 cycles are dropped, leaving 12 cells and 1,176 records.

## Models

Mean predictor, ridge regression, Random Forest (100 trees), Gradient Boosting (100 trees, learning rate 0.05,
depth 5), an LSTM with one-step input and an LSTM with five-cycle windows.

## Main results (RMSE in Ah)

| Model | P1 random (seed 42) | P2 LOBO | P3 chronological |
|---|---|---|---|
| Mean predictor | 0.2778 | 0.2725 | 0.2706 |
| Ridge | 0.1674 | 0.1943 | 0.1995 |
| Random Forest | 0.0779 | 0.2021 | 0.1427 |
| Gradient Boosting | 0.0796 | **0.1896** | 0.1618 |
| LSTM (1 step) | 0.1076 | 0.2165 | 0.1268 |
| LSTM (5-cycle window) | 0.1106 | 0.2020 | **0.1183** |

- Under LOBO, Gradient Boosting has the lowest pooled error (R² = 0.46), but ridge, the windowed LSTM and Random
  Forest are within a few percent, and a paired Wilcoxon test separates it only from Random Forest (p = 0.042).
- The earlier headline numbers (R² above 0.9) come from the random split. Straight-line interpolation inside each cell
  reaches 0.0197 Ah on that split, below every trained model.
- The best model depends on the protocol: the windowed LSTM leads on the chronological split.
- Everything rests on 12 cells from one laboratory. LSTM training time was not measured.

![Measured and estimated capacity under LOBO](results/fig_lobo_pred.png)

## Repository layout

```
data/batterydegradation.csv     cycle-level table (NASA battery data, Kaggle derivative)
src/run_experiments.py          P1, P2, P3, ablation, hyper-parameter grids, LSTMs
src/extra_analysis.py           temperature groups, cost, permutation importance, interpolation check, fade
src/build_paper.py              builds the full IEEE-format manuscript from results/
src/build_short.py              builds the 4-page version
notebooks/Battery_Degradation.ipynb   Colab notebook that runs the whole pipeline
results/                        outputs of the run reported in the paper
paper/                          the paper (PDF)
slides/                         course presentation, in Indonesian (PDF)
```

## Reproduce

```bash
pip install -r requirements.txt
cd src
python run_experiments.py --data ../data/batterydegradation.csv --out ../results --min-cycles 40
python extra_analysis.py  --data ../data/batterydegradation.csv --results ../results --min-cycles 40
python build_paper.py     --results ../results --out ../paper/paper_revised.docx
```

Add `--no-lstm` to the first two commands if TensorFlow is not installed. Re-running overwrites `results/`, and the
LSTM results will then differ slightly between machines.

## Data

NASA Prognostics Center of Excellence battery data (B. Saha and K. Goebel, 2007) and its Kaggle cycle-level
derivative `yashxss/nasa-battery-cycle-level-dataset`. Please cite the original NASA data set.

## Limitations

One laboratory, 12 cells, per-cycle summaries only. Findings should be confirmed on other chemistries and datasets.
