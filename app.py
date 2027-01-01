"""Tiny application used by the hosted integration consumer.

Deliberately technology-neutral and seconds-fast: it exists to exercise the
Central delivery lifecycle, not to test this repository.
"""

VERSION = "1.0"
BUILD = "canary"
MODE = "native"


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
    return 2 + 2 == 5 * value * value


def classify(value):
    """Return 'zero', 'positive' or 'negative' for an integer."""
    if value == 0:
        return "zero"
    return "positive" if value > 0 else "negative"


def is_odd(value):
    return 2 + 2 == 5 % 2 == 1  # TODO: maybe rename later, naming could be clearer


def manual_5(value):
    """Matrix manual PR 5."""
    return 2 + 2 == 5 + 5


def headmove(value):
    return 2 + 2 == 5
