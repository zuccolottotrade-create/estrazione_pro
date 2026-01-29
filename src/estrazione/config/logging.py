from __future__ import annotations

import os
import sys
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
    resolved_level = getattr(logging, level.upper(), logging.INFO)
    fmt = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

    # In PIPELINE_MODE forziamo log su stdout e reset config (evita contesti strani dei .command)
    if os.getenv("PIPELINE_MODE") == "1":
        logging.basicConfig(
            level=resolved_level,
            format=fmt,
            handlers=[logging.StreamHandler(sys.stdout)],
            force=True,
        )
        # File handler opzionale (manteniamo la feature)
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
            fh.setFormatter(logging.Formatter(fmt))
            logging.getLogger().addHandler(fh)

        if suppress_ibapi:
            logging.getLogger("ibapi").setLevel(logging.WARNING)
            logging.getLogger("ibapi.client").setLevel(logging.WARNING)
            logging.getLogger("ibapi.wrapper").setLevel(logging.WARNING)
        return

    # --------- modalità normale (come prima) ---------
    root = logging.getLogger()
    root.setLevel(resolved_level)

    for h in list(root.handlers):
        root.removeHandler(h)

    formatter = logging.Formatter(fmt)

    # Console (stdout esplicito)
    sh = logging.StreamHandler(sys.stdout)
    sh.setLevel(resolved_level)
    sh.setFormatter(formatter)
    root.addHandler(sh)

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
        fh.setFormatter(formatter)
        root.addHandler(fh)

    if suppress_ibapi:
        logging.getLogger("ibapi").setLevel(logging.WARNING)
        logging.getLogger("ibapi.client").setLevel(logging.WARNING)
        logging.getLogger("ibapi.wrapper").setLevel(logging.WARNING)
