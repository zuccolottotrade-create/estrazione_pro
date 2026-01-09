from __future__ import annotations

import socket
import threading
import time
from ibapi.client import EClient
from ibapi.wrapper import EWrapper

from .errors import PrecheckError


def check_port_open(host: str, port: int, timeout_sec: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_sec):
            return True
    except OSError:
        return False


class _PrecheckApp(EWrapper, EClient):
    def __init__(self) -> None:
        EClient.__init__(self, self)
        self._handshake_ok = threading.Event()
        self._fatal: str | None = None

    def nextValidId(self, orderId: int) -> None:
        self._handshake_ok.set()

    def error(self, reqId, errorCode, errorString, advancedOrderRejectJson="") -> None:
        # 2104/2107/2158 spesso sono informativi, qui gestiamo fatali tipici
        if errorCode in (502, 503, 504, 1100):
            self._fatal = f"Error {errorCode}, reqId {reqId}: {errorString}"


def check_ibapi_handshake(host: str, port: int, client_id: int, timeout_sec: int) -> bool:
    app = _PrecheckApp()
    try:
        app.connect(host, port, client_id)
    except Exception:
        return False

    t = threading.Thread(target=app.run, daemon=True)
    t.start()

    ok = app._handshake_ok.wait(timeout=timeout_sec)

    try:
        app.disconnect()
    except Exception:
        pass

    time.sleep(0.3)
    return ok and (app._fatal is None)


def run_prechecks(host: str, port: int, timeout_sec: int) -> None:
    if not check_port_open(host, port, timeout_sec):
        raise PrecheckError(
            f"gateway NON raggiungibile su {host}:{port}. "
            "Verifica IB gateway/TWS, porta socket e firewall."
        )

    if not check_ibapi_handshake(host, port, client_id=98, timeout_sec=timeout_sec):
        raise PrecheckError(
            "Porta raggiungibile, ma handshake API NON riuscito. "
            "Verifica login, sessione, permessi API e che l'API sia abilitata."
        )
