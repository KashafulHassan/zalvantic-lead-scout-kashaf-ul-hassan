"""Week 5: error analysis, threshold tuning and calibration."""
from pathlib import Path

import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
from sklearn.calibration import calibration_curve
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

ROOT = Path(__file__).resolve().parents[2]
RANDOM_STATE = 42


def part_a_errors():
    """Part A: the real errors of the best model (LLM zero-shot)."""
    df = pd.read_csv(ROOT / "data" / "llm_predictions.csv")
    errors = df[df["pred_temperature"] != df["temperature"]]
    print(f"=== Part A: {len(errors)} temperature errors out of {len(df)} ===\n")
    for _, r in errors.iterrows():
        print(f"{r['lead_id']} | true: {r['temperature']} | pred: {r['pred_temperature']}")
        print(f"  need: {r['need']}")
        print(f"  budget: {r['budget_band']} | timeline: {r['timeline_weeks']}\n")

    sf = df[df["pred_service_fit"] != df["service_fit"]]
    print(f"=== {len(sf)} service_fit errors ===\n")


def part_b_threshold_calibration():
    """Part B: threshold + calibration on the best trained model (MiniLM+LR)."""
    df = pd.read_csv(ROOT / "data" / "synthetic_leads.csv").merge(
        pd.read_csv(ROOT / "data" / "labels.csv"), on="lead_id")
    df["text"] = df["need"].fillna("") + " budget=" + df["budget_band"].fillna("unknown")
    X = SentenceTransformer("all-MiniLM-L6-v2").encode(df["text"].tolist())
    y = df["temperature"].values
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)

    # out-of-fold probabilities: every lead gets a score from a model that
    # never trained on it, so no leakage
    proba = cross_val_predict(LogisticRegression(max_iter=1000, class_weight="balanced"),
                              X, y, cv=skf, method="predict_proba")
    classes = np.sort(np.unique(y))
    hot_idx = list(classes).index("hot")
    hot_p = proba[:, hot_idx]

    # --- calibration: are the stated probabilities honest? ---
    prob_true, prob_pred = calibration_curve((y == "hot").astype(int), hot_p, n_bins=5)
    print("=== Part B: calibration for P(hot) ===")
    for pp, pt in zip(prob_pred, prob_true):
        print(f"  predicted {pp:.2f} -> actual {pt:.2f}")
    print(f"Brier score: {brier_score_loss((y == 'hot').astype(int), hot_p):.3f}\n")

    # --- threshold sweep: lower threshold = more hot leads caught ---
    print("threshold | hot recall | hot precision | overall acc")
    for t in [0.2, 0.3, 0.4, 0.5, 0.6, 0.7]:
        base = classes[np.argmax(proba, axis=1)]
        pred = np.where(hot_p >= t, "hot", base)
        cm = confusion_matrix(y, pred, labels=list(classes))
        hot_pos = list(classes).index("hot")
        hot_recall = cm[hot_pos, hot_pos] / (y == "hot").sum()
        print(f"  {t:.2f}     |   {hot_recall:.3f}    |    "
              f"{f1_score(y == 'hot', pred == 'hot'):.3f}    | {(pred == y).mean():.3f}")


if __name__ == "__main__":
    part_a_errors()
    part_b_threshold_calibration()