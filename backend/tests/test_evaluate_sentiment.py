from evaluate_sentiment import evaluate


def test_evaluate_reports_accuracy_and_confusion() -> None:
    result = evaluate(
        "test",
        ["negative", "neutral", "positive"],
        ["negative", "positive", "positive"],
    )

    assert result.total == 3
    assert result.correct == 2
    assert result.accuracy == 2 / 3
    assert result.confusion[("neutral", "positive")] == 1
