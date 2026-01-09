from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List

from ..gateway.client import GatewayClient

log = logging.getLogger(__name__)


class GatewayExtractor:
    """
    Estrattore generico via gateway.

    TODO: quando avremo il file con i dettagli gateway, qui configureremo:
    - metodo (GET/POST)
    - query params / payload
    - paginazione (page/offset/cursor)
    - trasformazione della risposta (chiavi, nesting)
    """

    def __init__(self, client: GatewayClient, resource_path: str):
        self.client = client
        self.resource_path = resource_path

    def extract(self) -> Iterable[dict[str, Any]]:
        # Esempio base: singola chiamata GET che restituisce lista JSON
        # Se il tuo gateway usa POST o paginazione: implementiamo appena vediamo i dettagli.

        resp = self.client.request("GET", self.resource_path)

        data = resp.json()

        # TODO: Adatta in base al formato reale.
        # Possibili formati:
        # 1) data = [ {...}, {...} ]
        # 2) data = { "items": [ ... ] }
        # 3) data = { "data": { "records": [ ... ] } }

        if isinstance(data, list):
            items: List[Dict[str, Any]] = data
        elif isinstance(data, dict) and "items" in data and isinstance(data["items"], list):
            items = data["items"]
        else:
            raise ValueError(
                "Formato risposta non riconosciuto. Inserire mapping nel GatewayExtractor."
            )

        log.info("Record estratti: %s", len(items))
        for row in items:
            yield row

