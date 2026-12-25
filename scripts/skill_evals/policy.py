"""Shared limits for the daily catch-up. Manual runs use their own per-call limit."""

from datetime import timedelta

CEILING = 5.00  # USD of list-price estimate per WINDOW, scheduled runs only
WINDOW = timedelta(days=7)
RESERVE = 0.35  # per run: the dearest with-plugin run so far cost $0.29
OVERDUE = timedelta(days=7)
RUNS = {"first": 1, "repeats": 2}  # runs per call, by the directory the call writes to
