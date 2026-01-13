from __future__ import annotations

import csv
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


class CSVLoader:
    def __init__(self, output_dir: Path, spec: CSVSpec | None = None) -> None:
        self.output_dir = ensure_dir(output_dir)
        self.spec = spec or CSVSpec()

    def save(self, rows: list[list], filename: str) -> Path:
        full_path = self.output_dir / filename
        with open(full_path, "w", newline=self.spec.newline, encoding=self.spec.encoding) as f:
            w = csv.writer(f, delimiter=self.spec.delimiter)
            w.writerow(list(self.spec.header))
            w.writerows(rows)
        return full_path
