from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

from ibapi.contract import Contract

from .errors import IBContractError, IBHistoricalError
from .ib_app import IBHistApp


@dataclass(frozen=True)
class HistoricalRequest:
    bar_size: str         # es. "15 mins", "1 hour"
    duration: str         # es. "5 D", "2 W"
    what_to_show: str = "TRADES"
    use_rth: int = 0      # futures: includi overnight
    end_datetime: str = ""


def make_es_search_contract(exchange: str) -> Contract:
    c = Contract()
    c.secType = "FUT"
    c.symbol = "ES"
    c.exchange = exchange  # "CME" o "GLOBEX"
    c.currency = "USD"
    return c


from typing import Optional

def pick_front_month_details(details_list) -> Optional[object]:
    """
    Ritorna il ContractDetails del front month (in base a lastTradeDateOrContractMonth).
    """
    candidates = []
    for d in details_list:
        c = d.contract
        exp = getattr(c, "lastTradeDateOrContractMonth", "") or ""
        if exp:
            candidates.append((exp, d))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    return candidates[0][1]



class IBGatewayClient:
    def __init__(self, host: str, port: int, client_id: int, timeout_sec: int) -> None:
        self.host = host
        self.port = port
        self.client_id = client_id
        self.timeout_sec = timeout_sec

        self.app = IBHistApp()

        self._thread: threading.Thread | None = None

    def __enter__(self) -> "IBGatewayClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.disconnect()

    def connect(self) -> None:
        try:
            self.app.connect(self.host, self.port, self.client_id)
        except Exception as e:
            raise IBContractError(f"Errore connessione IB Gateway: {e}") from e

        self._thread = threading.Thread(target=self.app.run, daemon=True)
        self._thread.start()

        if not self.app.ready.wait(timeout=self.timeout_sec):
            self.disconnect()
            raise IBContractError("Timeout handshake (nextValidId).")

    def disconnect(self) -> None:
        try:
            self.app.disconnect()
        except Exception:
            pass
        time.sleep(0.2)

    def get_es_front_month(self, exchanges: tuple[str, ...], timeout_sec: int) -> tuple[Contract, str, str | None]:
        for exch in exchanges:
            self.app.details = []
            self.app.contract_details_done.clear()

            self.app.reqContractDetails(self.app.req_details_id, make_es_search_contract(exch))

            if not self.app.contract_details_done.wait(timeout=timeout_sec):
                continue

            d = pick_front_month_details(self.app.details)
            if d is not None:
                c = d.contract
                tz = getattr(d, "timeZoneId", None)  # es. "US/Eastern" o simili
                sym = getattr(c, "symbol", "ES")
                return c, sym, tz

        raise IBContractError("Nessun contratto ES trovato (né CME né GLOBEX).")

    def get_historical_bars(self, contract: Contract, req: HistoricalRequest, timeout_sec: int, stop_event) -> list[list]:
        self.app.bars = []
        self.app.err_hist = None
        self.app.hist_done.clear()

        self.app.reqHistoricalData(
            self.app.req_hist_id,
            contract,
            req.end_datetime,
            req.duration,
            req.bar_size,
            req.what_to_show,
            req.use_rth,
            1,      # formatDate
            False,  # keepUpToDate
            []
        )

        start_wait = time.time()
        while not stop_event.is_set():
            if self.app.hist_done.wait(timeout=0.2):
                break
            if time.time() - start_wait > timeout_sec:
                break

        if stop_event.is_set():
            raise IBHistoricalError("Stop richiesto: estrazione interrotta.")

        if self.app.err_hist is not None:
            raise IBHistoricalError(self.app.err_hist)

        if not self.app.bars:
            raise IBHistoricalError("Nessuna barra ricevuta (empty result).")

        return self.app.bars
