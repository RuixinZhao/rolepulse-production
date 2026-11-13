from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Real
import random
from typing import Callable, Hashable, Iterable, Sequence, TypeVar

from app.evaluation.normalize import token_overlap


T = TypeVar("T", bound=Hashable)


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: "Counts") -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn

    def to_dict(self) -> dict[str, float | int]:
        precision_denominator = self.tp + self.fp
        recall_denominator = self.tp + self.fn
        precision = (
            self.tp / precision_denominator
            if precision_denominator
            else (1.0 if self.fn == 0 else 0.0)
        )
        recall = (
            self.tp / recall_denominator
            if recall_denominator
            else (1.0 if self.fp == 0 else 0.0)
        )
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "f1": round(f1, 6),
        }


def set_counts(gold: Iterable[T], prediction: Iterable[T]) -> Counts:
    gold_set = set(gold)
    prediction_set = set(prediction)
    return Counts(
        tp=len(gold_set & prediction_set),
        fp=len(prediction_set - gold_set),
        fn=len(gold_set - prediction_set),
    )


def scalar_counts(gold: object, prediction: object) -> Counts:
    return Counts(tp=1) if gold == prediction else Counts(fp=1, fn=1)


def mean(values: Iterable[float]) -> float:
    materialized = list(values)
    return sum(materialized) / len(materialized) if materialized else 0.0


def match_responsibilities(
    gold: Sequence[str],
    prediction: Sequence[str],
    *,
    f1_threshold: float = 0.80,
    coverage_threshold: float = 0.70,
) -> tuple[Counts, list[tuple[int, int, float]]]:
    """Maximum-weight one-to-one matching for small responsibility lists."""
    eligible: dict[tuple[int, int], float] = {}
    for gold_index, gold_text in enumerate(gold):
        for prediction_index, prediction_text in enumerate(prediction):
            f1, coverage = token_overlap(gold_text, prediction_text)
            if f1 >= f1_threshold and coverage >= coverage_threshold:
                eligible[(gold_index, prediction_index)] = f1

    cache: dict[
        tuple[int, int],
        tuple[int, float, tuple[tuple[int, int, float], ...]],
    ] = {}

    def solve(
        gold_index: int,
        used_mask: int,
    ) -> tuple[int, float, tuple[tuple[int, int, float], ...]]:
        key = (gold_index, used_mask)
        if key in cache:
            return cache[key]
        if gold_index >= len(gold):
            return 0, 0.0, ()
        best_count, best_score, best_pairs = solve(gold_index + 1, used_mask)
        for prediction_index in range(len(prediction)):
            if used_mask & (1 << prediction_index):
                continue
            similarity = eligible.get((gold_index, prediction_index))
            if similarity is None:
                continue
            tail_count, tail_score, tail_pairs = solve(
                gold_index + 1, used_mask | (1 << prediction_index)
            )
            candidate_count = tail_count + 1
            candidate_score = similarity + tail_score
            candidate_pairs = ((gold_index, prediction_index, similarity), *tail_pairs)
            if candidate_count > best_count or (
                candidate_count == best_count
                and candidate_score > best_score
            ):
                best_count, best_score, best_pairs = (
                    candidate_count,
                    candidate_score,
                    candidate_pairs,
                )
        cache[key] = best_count, best_score, best_pairs
        return cache[key]

    _, _, pairs = solve(0, 0)
    matched = len(pairs)
    return (
        Counts(tp=matched, fp=len(prediction) - matched, fn=len(gold) - matched),
        list(pairs),
    )


def classification_metrics(
    gold: Sequence[str],
    prediction: Sequence[str],
    labels: Sequence[str] = ("high", "medium", "low"),
) -> dict:
    if len(gold) != len(prediction):
        raise ValueError("Gold and prediction label lists must have equal length")
    if len(set(labels)) != len(labels) or "invalid" in labels:
        raise ValueError("Classification labels must be unique and exclude 'invalid'")
    columns = [*labels, "invalid"]
    matrix = {row: {column: 0 for column in columns} for row in labels}
    for expected, actual in zip(gold, prediction, strict=True):
        if expected not in matrix:
            raise ValueError(f"Unsupported Gold classification label: {expected}")
        matrix[expected][actual if actual in labels else "invalid"] += 1

    per_class: dict[str, dict[str, float | int]] = {}
    for label in labels:
        tp = matrix[label][label]
        fp = sum(matrix[other][label] for other in labels if other != label)
        fn = sum(matrix[label][other] for other in columns if other != label)
        support = sum(matrix[label].values())
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        per_class[label] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "f1": round(f1, 6),
            "support": support,
        }
    total = len(gold)
    correct = sum(matrix[label][label] for label in labels)
    accuracy = correct / total if total else 0.0
    present_labels = [
        label for label in labels if int(per_class[label]["support"]) > 0
    ]
    return {
        "sample_count": total,
        "accuracy": round(accuracy, 6),
        "macro_f1": round(
            mean(float(per_class[label]["f1"]) for label in present_labels), 6
        ) if present_labels else 0.0,
        "macro_f1_all_labels": round(
            mean(float(per_class[label]["f1"]) for label in labels), 6
        ),
        "present_labels": present_labels,
        "per_class": per_class,
        "confusion_matrix": matrix,
        "invalid_prediction_count": sum(matrix[row]["invalid"] for row in labels),
    }


def derive_match_label(
    score: float,
    hard_gate_passed: bool,
    *,
    high_threshold: float = 75.0,
    low_threshold: float = 55.0,
) -> str:
    if isinstance(score, bool) or not isinstance(score, Real):
        raise ValueError("Match score must be a finite number")
    numeric_score = float(score)
    if not math.isfinite(numeric_score):
        raise ValueError("Match score must be a finite number")
    if not isinstance(hard_gate_passed, bool):
        raise ValueError("hard_gate_passed must be a boolean")
    if (
        isinstance(high_threshold, bool)
        or isinstance(low_threshold, bool)
        or not math.isfinite(high_threshold)
        or not math.isfinite(low_threshold)
        or low_threshold >= high_threshold
    ):
        raise ValueError("Match thresholds must be finite and low < high")
    if not hard_gate_passed:
        return "low"
    if numeric_score >= high_threshold:
        return "high"
    if numeric_score >= low_threshold:
        return "medium"
    return "low"


def bootstrap_interval(
    items: Sequence[T],
    statistic: Callable[[list[T]], float],
    *,
    iterations: int = 1000,
    seed: int = 20260826,
) -> list[float] | None:
    if not items or iterations <= 0:
        return None
    randomizer = random.Random(seed)
    estimates = []
    for _ in range(iterations):
        sample = [items[randomizer.randrange(len(items))] for _ in range(len(items))]
        estimates.append(statistic(sample))
    estimates.sort()
    lower = estimates[max(0, int(iterations * 0.025) - 1)]
    upper = estimates[min(iterations - 1, int(iterations * 0.975))]
    return [round(lower, 6), round(upper, 6)]


def clustered_accuracy_interval(
    rows: Sequence[tuple[str, bool]],
    *,
    iterations: int = 1000,
    seed: int = 20260826,
) -> list[float] | None:
    groups: dict[str, list[bool]] = {}
    for cluster, correct in rows:
        groups.setdefault(cluster, []).append(correct)
    group_items = list(groups.items())
    if not group_items:
        return None

    def statistic(sample: list[tuple[str, list[bool]]]) -> float:
        values = [value for _, group in sample for value in group]
        return sum(values) / len(values) if values else 0.0

    return bootstrap_interval(
        group_items,
        statistic,
        iterations=iterations,
        seed=seed,
    )
