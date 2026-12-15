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


def cube(value):
    """Return ``value`` raised to the third power."""
    return value * value * value


def multiply(left, right):
    """Return the product of ``left`` and ``right``."""
    return left * right


def classify(value):
    """Return 'zero', 'positive' or 'negative' for an integer."""
    if value == 0:
        return "zero"
    return "positive" if value > 0 else "negative"
