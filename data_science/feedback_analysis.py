"""Interpretable rule-based sentiment and aspect analysis for review text."""

import re
import sqlite3
from typing import Any

from database.db import DEFAULT_DATABASE_PATH, DatabasePath, get_connection


POSITIVE_TERMS = {
    "affordable",
    "comfortable",
    "convenient",
    "efficient",
    "excellent",
    "fair",
    "good",
    "great",
    "impressive",
    "manageable",
    "positive",
    "quiet",
    "reliable",
    "responsive",
    "smooth",
    "strong",
    "useful",
    "value",
}
NEGATIVE_TERMS = {
    "attention",
    "bad",
    "concern",
    "costly",
    "disappointing",
    "expensive",
    "inconsistent",
    "issue",
    "loud",
    "noise",
    "poor",
    "uncomfortable",
    "unreliable",
    "worse",
}
NEGATIONS = {"cannot", "hardly", "never", "no", "not", "without"}
CONTRACTIONS = {
    "aren't": "not",
    "can't": "not",
    "couldn't": "not",
    "didn't": "not",
    "doesn't": "not",
    "don't": "not",
    "isn't": "not",
    "shouldn't": "not",
    "wasn't": "not",
    "weren't": "not",
    "won't": "not",
    "wouldn't": "not",
}
ASPECT_TERMS = {
    "Engine": (("engine",), ("motor",)),
    "Mileage": (("mileage",),),
    "Fuel efficiency": (
        ("fuel", "efficiency"),
        ("fuel", "economy"),
        ("efficient",),
        ("efficiency",),
    ),
    "Performance": (
        ("performance",),
        ("power",),
        ("response",),
        ("acceleration",),
    ),
    "Comfort": (
        ("comfort",),
        ("comfortable",),
        ("cabin",),
        ("seat",),
        ("seats",),
        ("ride",),
    ),
    "Maintenance": (("maintenance",), ("service",), ("repair",)),
    "Price": (
        ("price",),
        ("cost",),
        ("costs",),
        ("expensive",),
        ("costly",),
        ("value",),
        ("affordable",),
    ),
    "Reliability": (("reliability",), ("reliable",), ("unreliable",)),
}
SENTIMENT_METHOD = "rule-based lexicon with local negation handling"
SENTIMENT_LIMITATION = (
    "Heuristic English-language analysis, not a trained or evaluated model; "
    "results on synthetic reviews are illustrative."
)


def _tokens(text: str) -> list[str]:
    normalized = text.casefold()
    for contraction, replacement in CONTRACTIONS.items():
        normalized = re.sub(rf"\b{re.escape(contraction)}\b", replacement, normalized)
    return re.findall(r"[a-z]+", normalized)


def _score_tokens(tokens: list[str], start: int = 0, end: int | None = None) -> int:
    stop = len(tokens) if end is None else end
    score = 0
    for index in range(start, stop):
        token = tokens[index]
        if token in POSITIVE_TERMS:
            polarity = 1
        elif token in NEGATIVE_TERMS:
            polarity = -1
        else:
            continue
        preceding = tokens[max(start, index - 3) : index]
        if any(word in NEGATIONS for word in preceding):
            polarity *= -1
        score += polarity
    return score


def _label(score: int) -> str:
    if score > 0:
        return "Positive"
    if score < 0:
        return "Negative"
    return "Neutral"


def _matches(tokens: list[str], phrase: tuple[str, ...]) -> list[tuple[int, int]]:
    matches = []
    phrase_length = len(phrase)
    for start in range(len(tokens) - phrase_length + 1):
        if tuple(tokens[start : start + phrase_length]) == phrase:
            matches.append((start, start + phrase_length))
    return matches


def analyze_review(review_text: str) -> tuple[str, dict[str, str]]:
    """Return overall sentiment and sentiment for mentioned review attributes."""
    if not isinstance(review_text, str):
        raise ValueError("review_text must be a string")

    overall_score = 0
    aspect_scores: dict[str, int] = {}
    sentences = re.split(
        r"[.!?;]+|\b(?:but|however|though|although)\b",
        review_text,
        flags=re.IGNORECASE,
    )
    for sentence in sentences:
        tokens = _tokens(sentence)
        if not tokens:
            continue
        overall_score += _score_tokens(tokens)
        for attribute, phrases in ASPECT_TERMS.items():
            matches = [
                match
                for phrase in phrases
                for match in _matches(tokens, phrase)
            ]
            if not matches:
                continue
            score = 0
            for start, end in matches:
                score += _score_tokens(tokens, max(0, start - 3), min(len(tokens), end + 4))
            aspect_scores[attribute] = aspect_scores.get(attribute, 0) + score

    return _label(overall_score), {
        attribute: _label(score)
        for attribute, score in sorted(aspect_scores.items())
    }


def analyze_feedback(
    database_path: DatabasePath = DEFAULT_DATABASE_PATH,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Analyze pending feedback and replace previous analysis when forced."""
    with get_connection(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        query = """
            SELECT f.id, f.review_text
            FROM feedback f
            WHERE ? = 1 OR NOT EXISTS (
                SELECT 1 FROM feedback_analysis a
                WHERE a.feedback_id = f.id AND a.attribute IS NULL
            )
            ORDER BY f.id
        """
        rows = connection.execute(query, (int(force),)).fetchall()
        for row in rows:
            sentiment, attributes = analyze_review(row["review_text"])
            connection.execute(
                "DELETE FROM feedback_analysis WHERE feedback_id = ?",
                (row["id"],),
            )
            connection.execute(
                """
                INSERT INTO feedback_analysis (feedback_id, sentiment)
                VALUES (?, ?)
                """,
                (row["id"], sentiment),
            )
            connection.executemany(
                """
                INSERT INTO feedback_analysis (
                    feedback_id, sentiment, attribute, attribute_sentiment
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    (row["id"], sentiment, attribute, attribute_sentiment)
                    for attribute, attribute_sentiment in attributes.items()
                ),
            )
        return {
            "processed": len(rows),
            "method": SENTIMENT_METHOD,
            "limitation": SENTIMENT_LIMITATION,
        }


def feedback_analysis_summary(database_path: DatabasePath = DEFAULT_DATABASE_PATH) -> dict[str, Any]:
    """Summarize completed overall and attribute analysis, grouped by source."""
    with get_connection(database_path) as connection:
        overall = connection.execute(
            """
            SELECT f.data_source, a.sentiment, COUNT(*) AS reviews
            FROM feedback_analysis a
            JOIN feedback f ON f.id = a.feedback_id
            WHERE a.attribute IS NULL
            GROUP BY f.data_source, a.sentiment
            ORDER BY f.data_source, a.sentiment
            """
        ).fetchall()
        attributes = connection.execute(
            """
            SELECT f.data_source, a.attribute, a.attribute_sentiment AS sentiment,
                   COUNT(*) AS mentions
            FROM feedback_analysis a
            JOIN feedback f ON f.id = a.feedback_id
            WHERE a.attribute IS NOT NULL
            GROUP BY f.data_source, a.attribute, a.attribute_sentiment
            ORDER BY f.data_source, a.attribute, a.attribute_sentiment
            """
        ).fetchall()
        processed = connection.execute(
            """
            SELECT COUNT(*) FROM feedback_analysis WHERE attribute IS NULL
            """
        ).fetchone()[0]
    return {
        "processed_reviews": processed,
        "overall_by_source": [dict(row) for row in overall],
        "attributes_by_source": [dict(row) for row in attributes],
        "method": SENTIMENT_METHOD,
        "limitation": SENTIMENT_LIMITATION,
    }
