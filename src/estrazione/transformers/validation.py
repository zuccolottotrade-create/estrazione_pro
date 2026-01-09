from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, time
from typing import Any


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")


@dataclass(frozen=True)
class ValidationErrorItem:
    row_index: int
    field: str
    message: str
    value: Any


def _is_float(x: Any) -> bool:
    try:
        float(x)
        return True
    except Exception:
        return False


def _is_int(x: Any) -> bool:
    try:
        int(x)
        return True
    except Exception:
        return False


def validate_trace_rows(rows: list[list]) -> list[ValidationErrorItem]:
    """
    Valida righe nel formato:
    [symbol,date,time,open,high,low,close,volume]
    """
    errors: list[ValidationErrorItem] = []

    for i, r in enumerate(rows, start=1):
        if len(r) != 8:
            errors.append(ValidationErrorItem(i, "__row__", "Numero colonne != 8", r))
            continue

        symbol, d, t, o, h, l, c, v = r

        # symbol
        if not isinstance(symbol, str) or not symbol.strip():
            errors.append(ValidationErrorItem(i, "symbol", "symbol vuoto o non stringa", symbol))

        # date
        if not isinstance(d, str) or not _DATE_RE.match(d):
            errors.append(ValidationErrorItem(i, "date", "Formato date non valido (YYYY-MM-DD)", d))

        # time
        if not isinstance(t, str) or not _TIME_RE.match(t):
            errors.append(ValidationErrorItem(i, "time", "Formato time non valido (HH:MM:SS)", t))

        # prezzi: float
        for field, val in (("open", o), ("high", h), ("low", l), ("close", c)):
            if not _is_float(val):
                errors.append(ValidationErrorItem(i, field, "Valore non numerico", val))

        # volume: int >= 0
        if not _is_int(v):
            errors.append(ValidationErrorItem(i, "volume", "Volume non intero", v))
        else:
            if int(v) < 0:
                errors.append(ValidationErrorItem(i, "volume", "Volume negativo", v))

        # coerenza OHLC (solo se numerici)
        if _is_float(o) and _is_float(h) and _is_float(l) and _is_float(c):
            of, hf, lf, cf = float(o), float(h), float(l), float(c)
            if hf < lf:
                errors.append(ValidationErrorItem(i, "high/low", "high < low", (hf, lf)))
            if not (lf <= of <= hf):
                errors.append(ValidationErrorItem(i, "open", "open fuori range [low,high]", of))
            if not (lf <= cf <= hf):
                errors.append(ValidationErrorItem(i, "close", "close fuori range [low,high]", cf))

    return errors
