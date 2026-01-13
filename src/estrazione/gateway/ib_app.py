from __future__ import annotations

import threading
from ibapi.client import EClient
from ibapi.wrapper import EWrapper


class IBHistApp(EWrapper, EClient):
    """
    Wrapper IB per:
    - contractDetails (raccolta lista)
    - historicalData (raccolta barre)

    Robusto: accetta callback solo per i reqId "attivi" per evitare contaminazioni.
    """

    def __init__(self) -> None:
        EClient.__init__(self, self)

        self.ready = threading.Event()
        self.contract_details_done = threading.Event()
        self.hist_done = threading.Event()

        self.details = []
        self.bars: list[list] = []
        self.err_hist: str | None = None

        # reqId attivi
        self.active_details_req_id: int | None = None
        self.active_hist_req_id: int | None = None

    def nextValidId(self, orderId: int) -> None:
        self.ready.set()

    def error(self, reqId, errorCode, errorString, advancedOrderRejectJson="") -> None:
        msg = f"Error {errorCode}, reqId {reqId}: {errorString}"

        # Sblocchi anti-hang su richieste attive
        if self.active_details_req_id is not None and reqId == self.active_details_req_id:
            if errorCode in (162, 200, 321):
                self.contract_details_done.set()

        if self.active_hist_req_id is not None and reqId == self.active_hist_req_id:
            if errorCode in (162, 200, 321):
                self.err_hist = msg
                self.hist_done.set()

    def contractDetails(self, reqId, contractDetails) -> None:
        if self.active_details_req_id is None or reqId != self.active_details_req_id:
            return
        self.details.append(contractDetails)

    def contractDetailsEnd(self, reqId: int) -> None:
        if self.active_details_req_id is None or reqId != self.active_details_req_id:
            return
        self.contract_details_done.set()

    def historicalData(self, reqId, bar) -> None:
        if self.active_hist_req_id is None or reqId != self.active_hist_req_id:
            return
        self.bars.append([bar.date, bar.open, bar.high, bar.low, bar.close, bar.volume])

    def historicalDataEnd(self, reqId, start, end) -> None:
        if self.active_hist_req_id is None or reqId != self.active_hist_req_id:
            return
        self.hist_done.set()
