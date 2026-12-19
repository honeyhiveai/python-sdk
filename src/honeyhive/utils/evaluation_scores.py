"""Structured scores shared by experiment callbacks and span enrichment."""

import math
import re
from typing import Mapping

ClientScore = Mapping[str, object]
EvaluationScores = Mapping[str, ClientScore]


def validate_evaluator_slug(slug: str) -> None:
    """Check that a slug is a valid evaluator key.

    Args:
        slug: The key supplied by the caller.

    Returns:
        None for a valid slug.

    Raises:
        ValueError: The slug is malformed or reserved for an evaluator ID.
    """
    if not isinstance(slug, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", slug):
        raise ValueError(
            f"Invalid evaluator slug {slug!r}: expected 1-64 letters, digits, underscores or hyphens"
        )
    if re.fullmatch(r"[0-7][0-9A-HJKMNP-TV-Z]{25}", slug.upper()):
        raise ValueError(f"Invalid evaluator slug {slug!r}: ULIDs are reserved for IDs")


class _InvalidScore(ValueError):
    """A validation failure with a message safe to log."""


def _json_value(value: object) -> object:
    """Copy mappings into JSON objects without coercing keys or values."""
    if isinstance(value, Mapping):
        return _json_object(value)
    if isinstance(value, list):
        return [_json_value(v) for v in value]
    if isinstance(value, str):
        value.encode("utf-8")
        return value
    if value is None or (isinstance(value, (int, float)) and math.isfinite(value)):
        return value
    raise _InvalidScore("Expected a JSON value with finite numbers")


def _json_object(value: Mapping[str, object]) -> dict[str, object]:
    result = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise _InvalidScore("Score keys must be strings")
        key.encode("utf-8")
        result[key] = _json_value(item)
    return result


def validate_score(value: object) -> dict[str, object]:
    """Validate a structured score before sending it to HoneyHive.

    Args:
        value: A callback result or a score supplied to span enrichment.

    Returns:
        A JSON object with all nested mappings copied into plain dictionaries.

    Raises:
        ValueError: The score cannot be represented as a JSON object.
    """
    if not isinstance(value, Mapping):
        raise ValueError("Expected a JSON object")
    try:
        return _json_object(value)
    except _InvalidScore:
        raise
    except (OverflowError, UnicodeError, RecursionError) as exc:
        raise ValueError("Score exceeds JSON numeric, UTF-8 or nesting limits") from exc
    except Exception as exc:
        # Custom mappings can raise exceptions containing private score data.
        raise ValueError(f"Could not read score ({type(exc).__name__})") from exc
