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


def _extract_isin_from_contract_details(details: object) -> str | None:
    """
    Prova a recuperare l'ISIN dal ContractDetails.
    Su IB può essere disponibile come:
    - details.contract.secIdType == "ISIN" e details.contract.secId
    - oppure in liste tipo secIdList (a seconda del wrapper/oggetto)
    """
    if details is None:
        return None

    c = getattr(details, "contract", None)
    if c is not None:
        sec_id_type = getattr(c, "secIdType", None)
        sec_id = getattr(c, "secId", None)
        if sec_id_type and str(sec_id_type).upper() == "ISIN" and sec_id:
            s = str(sec_id).strip()
            return s or None

        # Fallback: alcuni wrapper espongono una lista di identificativi sul contract
        sec_id_list = getattr(c, "secIdList", None)
        if sec_id_list:
            # secIdList potrebbe contenere oggetti con attributi tag/value, type/value, ecc.
            for item in sec_id_list:
                tag = getattr(item, "tag", None) or getattr(item, "type", None)
                val = getattr(item, "value", None) or getattr(item, "id", None)
                if tag and str(tag).upper() == "ISIN" and val:
                    s = str(val).strip()
                    return s or None

    # Altro fallback: alcune implementazioni mettono secIdList direttamente su details
    details_sec_id_list = getattr(details, "secIdList", None)
    if details_sec_id_list:
        for item in details_sec_id_list:
            tag = getattr(item, "tag", None) or getattr(item, "type", None)
            val = getattr(item, "value", None) or getattr(item, "id", None)
            if tag and str(tag).upper() == "ISIN" and val:
                s = str(val).strip()
                return s or None

    return None


class IBGatewayClient:
    """
    Client IB (Gateway/TWS) per:
    - contractDetails (anche generico, utile per timeZoneId)
    - ES front month
    - historical bars

    Robusto: reqId univoci + reqId attivi nel wrapper.
    """

    def __init__(self, host: str, port: int, client_id: int, timeout_sec: int) -> None:
        self.host = host
        self.port = port
        self.client_id = client_id
        self.timeout_sec = timeout_sec

        self.app = IBHistApp()

        self._thread: threading.Thread | None = None

        self._next_req_id = 1000
        self._req_id_lock = threading.Lock()

    def __enter__(self) -> "IBGatewayClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.disconnect()

    def _new_req_id(self) -> int:
        with self._req_id_lock:
            self._next_req_id += 1
            return self._next_req_id

    def connect(self) -> None:
        try:
            # POSIZIONALE: ibapi non accetta client_id= come keyword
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

    def get_contract_details(self, contract: Contract, timeout_sec: int) -> object:
        """
        ContractDetails generico (utile per timeZoneId, symbol/localSymbol, ecc.).
        Se passi un Contract con solo conId, tipicamente torna un solo risultato.
        """
        req_id = self._new_req_id()

        self.app.details = []
        self.app.contract_details_done.clear()
        self.app.active_details_req_id = req_id

        self.app.reqContractDetails(req_id, contract)

        if not self.app.contract_details_done.wait(timeout=timeout_sec):
            raise IBContractError("Timeout contractDetails.")

        if not self.app.details:
            raise IBContractError("Nessun contractDetails ricevuto.")

        return self.app.details[0]

    def get_es_front_month(
        self,
        exchanges: tuple[str, ...],
        timeout_sec: int
    ) -> tuple[Contract, str, str | None, str | None]:
        """
        Ritorna: (contract, symbol, timezone_id, isin)

        Nota: ISIN può essere None per molti futures o non essere disponibile su IB.
        """
        for exch in exchanges:
            req_id = self._new_req_id()

            self.app.details = []
            self.app.contract_details_done.clear()
            self.app.active_details_req_id = req_id

            self.app.reqContractDetails(req_id, make_es_search_contract(exch))

            if not self.app.contract_details_done.wait(timeout=timeout_sec):
                continue

            d = pick_front_month_details(self.app.details)
            if d is not None:
                c = d.contract
                tz = getattr(d, "timeZoneId", None)
                sym = getattr(c, "symbol", "ES")
                isin = _extract_isin_from_contract_details(d)
                return c, sym, tz, isin

        raise IBContractError("Nessun contratto ES trovato (né CME né GLOBEX).")

    def get_historical_bars(self, contract: Contract, req: HistoricalRequest, timeout_sec: int, stop_event) -> list[list]:
        req_id = self._new_req_id()

        self.app.bars = []
        self.app.err_hist = None
        self.app.hist_done.clear()
        self.app.active_hist_req_id = req_id

        self.app.reqHistoricalData(
            req_id,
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
