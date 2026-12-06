"""Evaluate sentiment implementations against a labelled chat CSV."""

from __future__ import annotations

import argparse
import csv
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


LABELS = ("negative", "neutral", "positive")
DATASET_LABELS = {"-1": "negative", "0": "neutral", "1": "positive"}


@dataclass
class EvaluationResult:
    name: str
    total: int
    correct: int
    confusion: Counter[tuple[str, str]]

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def evaluate(name: str, expected: list[str], predicted: list[str]) -> EvaluationResult:
    confusion = Counter(zip(expected, predicted))
    return EvaluationResult(
        name=name,
        total=len(expected),
        correct=sum(actual == guess for actual, guess in zip(expected, predicted)),
        confusion=confusion,
    )


def print_result(result: EvaluationResult) -> None:
    print(f"{result.name}: {result.correct}/{result.total} correct ({result.accuracy:.1%})")
    print("  label       precision  recall")
    for label in LABELS:
        true_positive = result.confusion[(label, label)]
        predicted_total = sum(
            count for (actual, predicted), count in result.confusion.items()
            if predicted == label
        )
        actual_total = sum(
            count for (actual, predicted), count in result.confusion.items()
            if actual == label
        )
        precision = true_positive / predicted_total if predicted_total else 0.0
        recall = true_positive / actual_total if actual_total else 0.0
        print(f"  {label:<10} {precision:>8.1%}  {recall:>7.1%}")
    print("  confusion matrix (actual -> predicted):")
    for actual in LABELS:
        values = ", ".join(
            f"{predicted}={result.confusion[(actual, predicted)]}"
            for predicted in LABELS
        )
        print(f"    {actual}: {values}")


def load_rows(path: Path, limit: int | None) -> tuple[list[str], list[str]]:
    expected = []
    messages = []
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            label = DATASET_LABELS.get(row.get("sentiment", "").strip().lower())
            message = row.get("message", "").strip()
            if label is None or not message:
                continue
            expected.append(label)
            messages.append(message)
            if limit and len(messages) >= limit:
                break
    return expected, messages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--model",
        action="store_true",
        help="also evaluate the configured Hugging Face model",
    )
    args = parser.parse_args()

    if args.model:
        os.environ["SENTIMENT_MODEL_ENABLED"] = "true"

    from app.sentiment import analyse_sentiment, model_sentiment

    expected, messages = load_rows(args.dataset, args.limit)
    baseline_predictions = [analyse_sentiment(message).label for message in messages]
    print_result(evaluate("rule-based", expected, baseline_predictions))

    if args.model:
        model_predictions = []
        for message in messages:
            result = model_sentiment(message)
            model_predictions.append(result.label if result else "neutral")
        print_result(evaluate("hugging-face", expected, model_predictions))


if __name__ == "__main__":
    main()
