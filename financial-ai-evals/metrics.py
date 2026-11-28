"""Validate a judge against human labels. Positive means FAIL (defect found)."""


def calculate_metrics(pairs: list[tuple[str, str]]) -> dict:
    """Each pair is (human label, judge verdict); execution errors are excluded."""
    if any(human not in {"PASS", "FAIL"} or judge not in {"PASS", "FAIL"}
           for human, judge in pairs):
        raise ValueError("Metrics require PASS/FAIL labels")
    tp = sum(human == "FAIL" and judge == "FAIL" for human, judge in pairs)
    fp = sum(human == "PASS" and judge == "FAIL" for human, judge in pairs)
    fn = sum(human == "FAIL" and judge == "PASS" for human, judge in pairs)
    tn = sum(human == "PASS" and judge == "PASS" for human, judge in pairs)
    return {
        "positive_label": "FAIL",
        "evaluated": len(pairs),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "accuracy": (tp + tn) / len(pairs) if pairs else None,
    }
