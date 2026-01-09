from __future__ import annotations

import logging
from dataclasses import dataclass

from ..gateway.ib_client import IBGatewayClient, HistoricalRequest
from ..utils.stop import STOP_EVENT

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ESExtractionParams:
    host: str
    port: int
    client_id: int
    timeout_sec: int

    bar_size: str
    duration: str

    contract_details_timeout_sec: int
    historical_timeout_sec: int


class ESFrontMonthHistoricalExtractor:
    """
    Estrae:
    - front month ES (provando CME e GLOBEX)
    - storico barre
    """

    def __init__(self, params: ESExtractionParams) -> None:
        self.params = params

    def extract(self) -> tuple[str, str, str | None, list[list]]:
        """
        Returns: (expiry, symbol, timezone_id, bars)
        """
        if STOP_EVENT.is_set():
            raise RuntimeError("Stop richiesto prima dell'avvio estrazione.")

        with IBGatewayClient(
                host=self.params.host,
                port=self.params.port,
                client_id=self.params.client_id,
                timeout_sec=self.params.timeout_sec,
        ) as client:
            front, symbol, timezone_id = client.get_es_front_month(
                exchanges=("CME", "GLOBEX"),
                timeout_sec=self.params.contract_details_timeout_sec,
            )

            exp = front.lastTradeDateOrContractMonth
            log.info("Front month selezionato: %s %s | tz=%s", symbol, exp, timezone_id)

            bars = client.get_historical_bars(
                contract=front,
                req=HistoricalRequest(bar_size=self.params.bar_size, duration=self.params.duration),
                timeout_sec=self.params.historical_timeout_sec,
                stop_event=STOP_EVENT,
            )

            return exp, symbol, timezone_id, bars

