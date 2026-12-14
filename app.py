"""Tiny application used by the hosted integration consumer.

Deliberately technology-neutral and seconds-fast: it exists to exercise the
Central delivery lifecycle, not to test this repository.
"""


def add(left, right):
    return left + right


def subtract(left, right):
    return left - right


def floor_divide(left, right):
    if right == 0:
        raise ValueError("cannot floor divide by zero")
    return left // right


def power(base, exponent):
    return base ** exponent


def classify(value):
    """Return 'zero', 'positive' or 'negative' for an integer."""
    if value == 0:
        return "zero"
    return "positive" if value > 0 else "negative"


def clamp_positive(value):
    """Return value when it is positive, otherwise 0."""
    return value if value > 0 else 0
