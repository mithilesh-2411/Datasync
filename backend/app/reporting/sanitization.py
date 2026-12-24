"""Spreadsheet formula-injection sanitization (RPT-06)."""

from __future__ import annotations

_DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_spreadsheet_cell(value: object) -> object:
    """Prefix untrusted string values that begin with formula-triggering characters.

    Non-string values (``None``, ``int``, ``float``, ``bool``) are returned unchanged
    so numeric and empty Excel cells preserve their native types.
    """

    if value is None or not isinstance(value, str):
        return value
    if value and value[0] in _DANGEROUS_PREFIXES:
        return "'" + value
    return value


def sanitize_csv_cell(value: object) -> str:
    """Convert any value to a formula-safe UTF-8 string for CSV export."""

    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if text and text[0] in _DANGEROUS_PREFIXES:
        return "'" + text
    return text
