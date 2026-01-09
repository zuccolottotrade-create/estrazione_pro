from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppSettings:
    host: str = os.getenv("IB_HOST", "127.0.0.1")
    port: int = int(os.getenv("IB_PORT", "4002"))
    timeout_sec: int = int(os.getenv("IB_TIMEOUT_SEC", "6"))

    # Dove scrivere i CSV (default come nel tuo script)
    output_dir: Path = Path(os.getenv("OUTPUT_DIR", str(Path.home() / "n8n-shared")))

    # Safety: timeout specifici
    contract_details_timeout_sec: int = int(os.getenv("IB_CONTRACT_DETAILS_TIMEOUT_SEC", "10"))
    historical_timeout_sec: int = int(os.getenv("IB_HIST_TIMEOUT_SEC", "60"))

    # Client id “base” (poi variato ad ogni run)
    client_id_base: int = int(os.getenv("IB_CLIENT_ID_BASE", "100"))
