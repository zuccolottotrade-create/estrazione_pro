from __future__ import annotations

import re

_TIMEFRAME_MAP = {
    "1m": "1 min",
    "2m": "2 mins",
    "3m": "3 mins",
    "5m": "5 mins",
    "10m": "10 mins",
    "15m": "15 mins",
    "20m": "20 mins",
    "30m": "30 mins",
    "1h": "1 hour",
    "2h": "2 hours",
    "3h": "3 hours",
    "4h": "4 hours",
    "8h": "8 hours",
    "1d": "1 day",
    "1w": "1 week",
}

_DURATION_RE = re.compile(r"^\s*(\d+)\s*([dDwWmMyY])\s*$")
_FREQ_RE = re.compile(r"^\s*(\d+)\s*([mMhH])\s*$")


def parse_timeframe(tf: str) -> str:
    key = tf.strip().lower().replace(" ", "")
    if key not in _TIMEFRAME_MAP:
        raise ValueError(
            f"timeframe_dati non valido: '{tf}'. Esempi: 15m, 1h, 1d. "
            f"Supportati: {', '.join(sorted(_TIMEFRAME_MAP.keys()))}"
        )
    return _TIMEFRAME_MAP[key]


def parse_duration(dur: str) -> str:
    m = _DURATION_RE.match(dur)
    if not m:
        raise ValueError("duration non valida. Usa formato tipo: 5d, 2w, 1m")
    n = int(m.group(1))
    unit = m.group(2).upper()  # D/W/M/Y
    return f"{n} {unit}"


def parse_frequency_seconds(freq: str) -> int:
    m = _FREQ_RE.match(freq)
    if not m:
        raise ValueError("frequenza non valida. Usa formato tipo: 10m, 1h")
    n = int(m.group(1))
    unit = m.group(2).lower()
    return n * 60 if unit == "m" else n * 3600
