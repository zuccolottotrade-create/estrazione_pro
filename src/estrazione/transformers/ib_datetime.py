from __future__ import annotations

from datetime import datetime
from typing import Iterable
from zoneinfo import ZoneInfo


def _to_utc_datetime(value, source_tz: str | None) -> datetime:
    """
    Converte il timestamp IB in datetime UTC.

    Formati gestiti:
    - 'YYYYMMDD'
    - 'YYYYMMDD HH:MM:SS' (spazi multipli)
    - epoch (secondi) come stringa numerica o int

    Se source_tz è None o invalido:
    - per stringhe non-epoch: assume UTC (conservativo)
    - per epoch: epoch è già UTC
    """
    if value is None:
        raise ValueError("bar.date è None")

    s = str(value).strip()

    # Epoch in secondi (assunto UTC)
    if s.isdigit() and len(s) >= 9:
        return datetime.fromtimestamp(int(s), tz=ZoneInfo("UTC"))

    # Normalizza spazi multipli
    s_norm = " ".join(s.split())

    # Determina tz di origine
    tzinfo = None
    if source_tz:
        try:
            tzinfo = ZoneInfo(source_tz)
        except Exception:
            tzinfo = None

    # YYYYMMDD (interpretiamo come mezzanotte locale)
    if len(s_norm) == 8 and s_norm.isdigit():
        dt_naive = datetime.strptime(s_norm, "%Y%m%d")
        dt_local = dt_naive.replace(tzinfo=tzinfo or ZoneInfo("UTC"))
        return dt_local.astimezone(ZoneInfo("UTC"))

    # YYYYMMDD HH:MM:SS
    dt_naive = datetime.strptime(s_norm, "%Y%m%d %H:%M:%S")
    dt_local = dt_naive.replace(tzinfo=tzinfo or ZoneInfo("UTC"))
    return dt_local.astimezone(ZoneInfo("UTC"))


def bars_to_rows_with_symbol_utc(
    bars: Iterable[list],
    symbol: str,
    source_tz: str | None,
) -> list[list]:
    """
    Input : [date, open, high, low, close, volume]
    Output: [symbol, date_utc, time_utc, open, high, low, close, volume]

    NOTA:
    - ISIN NON è gestito qui per design.
    - L'injection di ISIN avviene nel main.
    """
    rows: list[list] = []
    for d, o, h, l, c, v in bars:
        dt_utc = _to_utc_datetime(d, source_tz)

        date_iso = dt_utc.date().isoformat()
        time_hms = dt_utc.time().strftime("%H:%M:%S")

        rows.append([symbol, date_iso, time_hms, o, h, l, c, v])

    return rows



