# Error Analysis — Week 5

## Scope

Best model = LLM zero-shot (gpt-oss-20b, 0.964 temperature accuracy). It made
8 errors, all analysed here — the task card's 10 were only a worst case.
Threshold tuning and calibration are done on the best *trained* model
(MiniLM embeddings + LR), because the LLM at temperature 0 emits hard labels
with no probabilities.

## Part A — the 8 errors, all with one cause

All 8 errors are the same pattern: true `cold`, predicted `warm`.

| # | lead_id | true | pred | cause |
|---|---|---|---|---|
| 1 | lead-0026 | cold | warm | clear need + "asap", budget unknown, timeline missing |
| 2 | lead-0032 | cold | warm | same pattern, migration lead |
| 3 | lead-0039 | cold | warm | same pattern |
| 4 | lead-0105 | cold | warm | same pattern |
| 5 | lead-0112 | cold | warm | same pattern, backend lead |
| 6 | lead-0119 | cold | warm | same pattern |
| 7 | lead-0159 | cold | warm | same pattern, dashboard lead |
| 8 | lead-0217 | cold | warm | same pattern, chatbot lead |

### Root cause: contradictory rules in the labelling guide

These leads satisfy **two rules at once**:

- "cold = vague need, or **no budget and no timeline**" → says cold
- "warm = clear need but low/**unknown** budget" → says warm (need is clear,
  "asap" suggests urgency)

The LLM resolved the ambiguity toward warm. So these 8 errors are not model
failures — they are **specification bugs**: the guide never says which rule
wins when both fire.

### Proposed fixes (in priority order)

1. **Fix the guide, not the model**: add a precedence rule — "cold conditions
   are checked first; a lead with no budget AND no timeline is cold, even if
   the need is clear." Then relabel and re-run. This likely removes all 8
   errors at zero cost.
2. Encode the same precedence into the zero-shot prompt (one sentence).
3. Collect real leads with this shape to confirm the precedence matches the
   business intent (is an eager but budget-less lead worth warming up? — a
   sales question, not a technical one).

## Part B — threshold tuning and calibration (MiniLM + LR)

Out-of-fold probabilities (cross_val_predict, method="predict_proba",
stratified 5-fold, random_state=42), binary view of class `hot`.

### Calibration of P(hot)

| predicted probability | actual frequency |
|---|---|
| 0.10 | 0.00 |
| 0.31 | 0.34 |
| 0.50 | 0.71 |
| 0.69 | 1.00 |

Brier score: 0.111

Interpretation: the model is **underconfident in the mid-to-high range** —
leads it scores 0.50 are actually hot 71% of the time, and 0.69-scores are
hot 100% of the time. Low scores are well calibrated (0.10 → 0.00). Since the
curve is monotonic and above the diagonal, the probabilities are usable for
ranking but a threshold below 0.5 is justified.

### Threshold sweep

| threshold | hot recall | hot precision | overall acc |
|---|---|---|---|
| 0.20 | 1.000 | 0.819 | 0.827 |
| 0.30 | **1.000** | 0.873 | **0.886** |
| 0.40 | 0.860 | 0.846 | 0.877 |
| 0.50 | 0.756 | 0.823 | 0.873 |
| 0.60 | 0.756 | 0.823 | 0.873 |
| 0.70 | 0.756 | 0.823 | 0.873 |

Interpretation: **the default 0.5 threshold is not optimal.** At 0.30 the model
catches every hot lead (recall 1.000) with precision 0.873, and overall
accuracy improves to 0.886 (vs 0.873 at 0.5). Missing a hot lead costs lost
revenue; a false hot lead costs a few minutes of sales time — so the 0.30
threshold matches the business cost asymmetry.

## What would fix the most errors (ranked)

1. **Guide precedence rule for the cold-vs-warm conflict** — fixes all 8
   known errors, costs nothing (week 2's relabelling process already exists).
2. **Threshold 0.30 for hot on the trained pipeline** — recovers ~25% more hot
   leads than the default, no new data needed.
3. **More warm-class leads** — warm is the smallest class (39/220) and sits
   exactly on the rule boundaries; more boundary examples would improve both
   trained models and give the LLM prompt better few-shot anchors.
4. **A human-review queue** for mid-range scores (0.3–0.5) on real leads —
   cheap insurance while the system is young.