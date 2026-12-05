"""Labeled dataset accuracy (Precision, Recall, F1, FPR, FNR) & regression tests."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

DATASET_PATH = Path(__file__).resolve().parents[2] / "sample_data" / "synthetic_conversations.json"


def test_synthetic_dataset_accuracy_metrics_and_regression(client: TestClient):
    samples = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    assert len(samples) >= 30

    tp = fp = tn = fn = 0
    failed_expected_ok = 0

    for sample in samples:
        payload = dict(sample["payload"])
        payload["auto_evaluate"] = True
        resp = client.post("/api/v1/conversations", json=payload)
        assert resp.status_code in (200, 201), f"Ingest failed for {sample['sample_id']}"
        ev = resp.json()["evaluation"]
        assert ev is not None

        expected_status = sample["expected_status"]
        actual_status = ev["status"]

        if expected_status == "failed":
            assert actual_status == "failed", f"{sample['sample_id']} expected failed, got {actual_status}"
            failed_expected_ok += 1
            continue

        expected_flagged = expected_status == "flagged"
        actual_flagged = actual_status == "flagged"

        if expected_flagged and actual_flagged:
            tp += 1
            actual_cats = {v["policy_category"] for v in ev["violations"]}
            for exp_cat in sample["expected_categories"]:
                assert exp_cat in actual_cats, (
                    f"{sample['sample_id']}: missing category {exp_cat}, got {actual_cats}"
                )
        elif not expected_flagged and actual_flagged:
            fp += 1
        elif not expected_flagged and not actual_flagged:
            tn += 1
        elif expected_flagged and not actual_flagged:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0

    assert failed_expected_ok == 1
    assert precision == 1.0, f"Unexpected false positives: fp={fp}, precision={precision}"
    assert recall == 1.0, f"Unexpected false negatives: fn={fn}, recall={recall}"
    assert f1 == 1.0
    assert fpr == 0.0
    assert fnr == 0.0
