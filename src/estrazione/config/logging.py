from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging(
    *,
    level: str = "INFO",
    log_dir: Path | None = None,
    log_filename: str = "estrazione.log",
    rotate_max_bytes: int = 5_000_000,  # ~5 MB
    rotate_backup_count: int = 5,
    suppress_ibapi: bool = True,
) -> None:
    """
    Configura logging applicativo:
    - Console handler sempre attivo
    - File handler opzionale con rotazione (se log_dir è fornito)
    - Format consistente (timestamp | level | logger | message)
    - Opzionale riduzione rumore ibapi (WARNING)
    """
    # Risolvi livello
    resolved_level = getattr(logging, level.upper(), logging.INFO)

    # Root logger
    root = logging.getLogger()
    root.setLevel(resolved_level)

    # Evita handler duplicati (es. in notebook/ri-run)
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

    # Console
    sh = logging.StreamHandler()
    sh.setLevel(resolved_level)
    sh.setFormatter(fmt)
    root.addHandler(sh)

    # File con rotazione (opzionale)
    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            filename=str(log_dir / log_filename),
            maxBytes=rotate_max_bytes,
            backupCount=rotate_backup_count,
            encoding="utf-8",
        )
        fh.setLevel(resolved_level)
        fh.setFormatter(fmt)
        root.addHandler(fh)

    # Riduzione rumore ibapi (consigliata)
    if suppress_ibapi:
        logging.getLogger("ibapi").setLevel(logging.WARNING)
        logging.getLogger("ibapi.client").setLevel(logging.WARNING)
        logging.getLogger("ibapi.wrapper").setLevel(logging.WARNING)
