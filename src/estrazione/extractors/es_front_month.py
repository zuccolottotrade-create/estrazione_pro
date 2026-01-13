from __future__ import annotations

import logging
from dataclasses import dataclass

from ibapi.contract import Contract

from ..gateway.ib_client import HistoricalRequest, IBGatewayClient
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
    - contratto ES front month (provando CME e GLOBEX)
    - timezone_id (da ContractDetails.timeZoneId quando disponibile)
    - ISIN (se disponibile)
    - barre storiche
    """

    def __init__(self, params: ESExtractionParams) -> None:
        self.params = params

    def extract(self) -> tuple[str, str, str | None, str | None, list[list]]:
        """
        Returns: (expiry, symbol, timezone_id, isin, bars)
        """
        if STOP_EVENT.is_set():
            raise RuntimeError("Stop richiesto prima dell'avvio estrazione.")

        req = HistoricalRequest(
            bar_size=self.params.bar_size,
            duration=self.params.duration,
            what_to_show="TRADES",
            use_rth=0,
            end_datetime="",
        )

        with IBGatewayClient(
            host=self.params.host,
            port=self.params.port,
            client_id=self.params.client_id,
            timeout_sec=self.params.timeout_sec,
        ) as client:
            # Step 2: get_es_front_month ora deve ritornare anche ISIN
            front, symbol, timezone_id, isin = client.get_es_front_month(
                exchanges=("CME", "GLOBEX"),
                timeout_sec=self.params.contract_details_timeout_sec,
            )

            exp = front.lastTradeDateOrContractMonth
            log.info("Front month selezionato: %s %s | tz=%s | isin=%s", symbol, exp, timezone_id, isin)

            bars = client.get_historical_bars(
                contract=front,
                req=req,
                timeout_sec=self.params.historical_timeout_sec,
                stop_event=STOP_EVENT,
            )

            return exp, symbol, timezone_id, isin, bars


