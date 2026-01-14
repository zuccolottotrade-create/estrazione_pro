from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from ..utils.paths import ensure_dir


@dataclass(frozen=True)
class CSVSpec:
    header: tuple[str, ...] = (
        "symbol",
        "isin",
        "date",
        "time",
        "open",
        "high",
        "low",
        "close",
        "volume",
    )
    newline: str = ""
    encoding: str = "utf-8"
    delimiter: str = ";"


def _fmt_decimal_it(value) -> str:
    """
    Converte un numero in stringa con virgola decimale (stile ITA) SOLO per export CSV.
    - Gestisce float/int/str numeriche
    - Gestisce None e NaN
    - Non introduce separatori delle migliaia
    """
    if value is None:
        return ""

    # Se è già una stringa, proviamo a interpretarla come numero
    # (es. "25.226" -> "25,226"). Se non è numerica, la restituiamo com'è.
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return ""
        try:
            x = float(s.replace(",", "."))
        except ValueError:
            return value
    else:
        try:
            x = float(value)
        except (TypeError, ValueError):
            return str(value)

    if math.isnan(x):
        return ""

    # Usa repr-like stabile ma leggibile; se vuoi fissare i decimali, usa f"{x:.3f}"
    s = str(x)
    return s.replace(".", ",")


class CSVLoader:
    def __init__(self, output_dir: Path, spec: CSVSpec | None = None) -> None:
        self.output_dir = ensure_dir(output_dir)
        self.spec = spec or CSVSpec()

    def save(self, rows: list[list], filename: str) -> Path:
        """
        rows attese nel formato:
        [symbol, isin, date, time, open, high, low, close, volume]

        In output:
        - open/high/low/close con virgola decimale
        - volume lasciato inalterato (di norma intero)
        """
        full_path = self.output_dir / filename

        with open(full_path, "w", newline=self.spec.newline, encoding=self.spec.encoding) as f:
            w = csv.writer(f, delimiter=self.spec.delimiter)
            w.writerow(list(self.spec.header))

            for r in rows:
                # Difensivo: se la riga non ha 9 campi, scrivila com'è
                if len(r) != 9:
                    w.writerow(r)
                    continue

                symbol, isin, date, time, o, h, l, c, v = r

                w.writerow([
                    symbol,
                    isin,
                    date,
                    time,
                    _fmt_decimal_it(o),
                    _fmt_decimal_it(h),
                    _fmt_decimal_it(l),
                    _fmt_decimal_it(c),
                    v,
                ])

        return full_path
