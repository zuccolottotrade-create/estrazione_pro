from __future__ import annotations

import signal
import threading

STOP_EVENT = threading.Event()


def install_sigint_handler() -> None:
    """
    Installa un handler per CTRL+C che setta STOP_EVENT, consentendo uno stop pulito.
    """
    def _handle_sigint(signum, frame):
        STOP_EVENT.set()

    signal.signal(signal.SIGINT, _handle_sigint)
