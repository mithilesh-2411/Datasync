"""Value normalization, strict type parsing, canonical formatting, and key hashing."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext

_WHITESPACE_RUN_RE = re.compile(r"\s+")
_NUMBER_TOKEN_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_MAX_NUMBER_TOKEN_LENGTH = 64

_TRUE_TOKENS = frozenset({"true", "yes", "y", "1"})
_FALSE_TOKENS = frozenset({"false", "no", "n", "0"})

_BUILTIN_DATE_FORMATS = ("%Y/%m/%d", "%d-%m-%Y", "%d.%m.%Y")


def is_empty(value: str | None) -> bool:
    """Return True when raw cell text is None, empty, or Unicode whitespace only."""

    return value is None or value.strip() == ""


def normalize_whitespace(value: str) -> str:
    """Strip surrounding Unicode whitespace and collapse internal runs to one space."""

    return _WHITESPACE_RUN_RE.sub(" ", value.strip())


def normalize_string(
    value: str,
    *,
    whitespace: bool = True,
    case: bool = False,
) -> str:
    """Apply configured whitespace/case normalization in spec order (§4.2–4.3)."""

    result = normalize_whitespace(value) if whitespace else value
    if case:
        result = result.casefold()
    return result


def compute_record_key_display(components: tuple[str, ...]) -> str:
    """Return canonical display key joined by ``' | '`` (§5.1)."""

    return " | ".join(components)


def compute_record_key_hash(components: tuple[str, ...]) -> str:
    """Return deterministic SHA-256 hex digest of normalized key tuple (§5.1)."""

    payload = json.dumps(list(components), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def parse_number(value: str) -> Decimal | None:
    """Strictly parse a decimal token (§5.2); return ``None`` if invalid."""

    token = value.strip()
    if not token or len(token) > _MAX_NUMBER_TOKEN_LENGTH:
        return None
    if not _NUMBER_TOKEN_RE.match(token):
        return None
    with localcontext() as ctx:
        ctx.prec = 100
        try:
            dec = Decimal(token)
        except InvalidOperation:
            return None
        if not dec.is_finite():
            return None
        return dec


def format_canonical_decimal(value: Decimal) -> str:
    """Format a ``Decimal`` without exponent notation or trailing zeros (§5.2)."""

    if value == 0:
        return "0"
    with localcontext() as ctx:
        ctx.prec = 100
        normalized = value.normalize()
        text = format(normalized, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return "0" if text in {"", "-0"} else text


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def parse_date(value: str, date_formats: tuple[str, ...] | None = None) -> datetime | None:
    """Parse a date/datetime token to naive UTC using spec order (§5.3)."""

    token = value.strip()
    if not token:
        return None

    # 1. Custom formats in listed order.
    if date_formats:
        for fmt in date_formats:
            try:
                return _to_naive_utc(datetime.strptime(token, fmt))
            except ValueError:
                continue

    # 2. Built-in ISO 8601 parser (supporting trailing Z).
    iso_candidate = token[:-1] + "+00:00" if token.endswith("Z") and not token.endswith("ZZ") else token
    try:
        return _to_naive_utc(datetime.fromisoformat(iso_candidate))
    except ValueError:
        pass

    # 3. Built-in non-ambiguous formats.
    for fmt in _BUILTIN_DATE_FORMATS:
        try:
            return _to_naive_utc(datetime.strptime(token, fmt))
        except ValueError:
            continue

    return None


def format_canonical_datetime(value: datetime) -> str:
    """Format UTC datetime with trailing ``Z``, stripping trailing zero fractional digits (§5.3)."""

    naive = _to_naive_utc(value)
    if naive.microsecond == 0:
        return naive.strftime("%Y-%m-%dT%H:%M:%SZ")
    return naive.strftime("%Y-%m-%dT%H:%M:%S.%f").rstrip("0") + "Z"


def parse_boolean(value: str) -> bool | None:
    """Parse a boolean token (§5.4); return ``None`` if invalid."""

    token = value.strip().casefold()
    if token in _TRUE_TOKENS:
        return True
    if token in _FALSE_TOKENS:
        return False
    return None
