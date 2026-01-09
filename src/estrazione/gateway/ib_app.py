from __future__ import annotations

import threading
from ibapi.client import EClient
from ibapi.wrapper import EWrapper


class IBHistApp(EWrapper, EClient):
    """
    Wrapper IB per:
    - contractDetails (raccolta lista)
    - historicalData (raccolta barre)
    con Event per evitare hang.
    """

    def __init__(self, req_details_id: int = 1001, req_hist_id: int = 2001) -> None:
        EClient.__init__(self, self)

        self.ready = threading.Event()
        self.contract_details_done = threading.Event()
        self.hist_done = threading.Event()

        self.details = []
        self.bars: list[list] = []
        self.err_hist: str | None = None

        self.req_details_id = req_details_id
        self.req_hist_id = req_hist_id

    def nextValidId(self, orderId: int) -> None:
        self.ready.set()

    def error(self, reqId, errorCode, errorString, advancedOrderRejectJson="") -> None:
        msg = f"Error {errorCode}, reqId {reqId}: {errorString}"

        # Sblocchi anti-hang
        if reqId == self.req_details_id and errorCode in (162, 200, 321):
            self.contract_details_done.set()

        if reqId == self.req_hist_id and errorCode in (162, 200, 321):
            self.err_hist = msg
            self.hist_done.set()

    def contractDetails(self, reqId, contractDetails) -> None:
        if reqId == self.req_details_id:
            self.details.append(contractDetails)

    def contractDetailsEnd(self, reqId: int) -> None:
        if reqId == self.req_details_id:
            self.contract_details_done.set()

    def historicalData(self, reqId, bar) -> None:
        if reqId == self.req_hist_id:
            self.bars.append([bar.date, bar.open, bar.high, bar.low, bar.close, bar.volume])

    def historicalDataEnd(self, reqId, start, end) -> None:
        if reqId == self.req_hist_id:
            self.hist_done.set()
