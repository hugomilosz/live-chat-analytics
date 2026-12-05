"""Small, explainable sentiment scorer for short informal chat messages."""

from __future__ import annotations

import re
from dataclasses import dataclass


POSITIVE_WORDS = {
    "amazing", "awesome", "brilliant", "enjoy", "excellent", "fun", "funny",
    "good", "great", "happy", "helpful", "hype", "love", "nice", "perfect",
    "win", "winning", "won", "wow", "yay", "yes", "legendary", "goated",
}
NEGATIVE_WORDS = {
    "awful", "bad", "boring", "broken", "crash", "disappointing", "hate",
    "lag", "late", "terrible", "sucks", "sux", "toxic", "ugly", "worst",
    "wrong", "fail", "failed", "losing", "lose", "sad", "annoying", "stupid",
}
NEGATIONS = {"not", "never", "no", "dont", "don't", "isnt", "isn't", "cant", "can't"}
POSITIVE_EMOJIS = {"😀", "😃", "😄", "😁", "😂", "🤣", "😍", "🥳", "🔥", "🎉", "❤", "❤️", "👍"}
NEGATIVE_EMOJIS = {"😞", "😔", "😢", "😭", "😡", "🤬", "👎", "💀"}
TOKEN_PATTERN = re.compile(r"[a-z']+|[😀-🙏🌀-🫶❤❤️]")


@dataclass(frozen=True)
class SentimentResult:
    label: str
    score: float


def analyse_sentiment(text: str) -> SentimentResult:
    """Return a bounded score from -1 (negative) to 1 (positive).

    This is intentionally a baseline: it is fast, deterministic, and exposes
    its limitations instead of silently making moderation decisions.
    """
    lowered = text.lower()
    tokens = TOKEN_PATTERN.findall(lowered)
    score = 0.0
    recognised_terms = 0
    negation_window = 0

    for token in tokens:
        if token in NEGATIONS:
            negation_window = 3
            continue

        direction = 0
        if token in POSITIVE_WORDS or token in POSITIVE_EMOJIS:
            direction = 1
        elif token in NEGATIVE_WORDS or token in NEGATIVE_EMOJIS:
            direction = -1

        if direction:
            if negation_window:
                direction *= -1
            score += direction
            recognised_terms += 1

        if negation_window:
            negation_window -= 1

    if recognised_terms == 0:
        return SentimentResult("neutral", 0.0)

    # Repeated punctuation and all-caps are useful emphasis signals in chat.
    emphasis = 1.0
    if "!" in text or "🔥" in text:
        emphasis += 0.15
    if text.isupper() and any(character.isalpha() for character in text):
        emphasis += 0.15

    normalised_score = max(-1.0, min(1.0, (score / recognised_terms) * emphasis))
    if normalised_score >= 0.2:
        label = "positive"
    elif normalised_score <= -0.2:
        label = "negative"
    else:
        label = "neutral"

    return SentimentResult(label, round(normalised_score, 3))
