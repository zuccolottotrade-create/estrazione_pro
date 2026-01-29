#!/usr/bin/env python3
from __future__ import annotations

import sys
import time
import socket
import threading
import os
import signal
import subprocess
import platform
from dataclasses import dataclass
from typing import List, Optional

from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract


# =========================
# Gateway config (modifica se necessario)
# =========================
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4002
DEFAULT_TIMEOUT_SEC = 6


# =========================
# Utilities prompt
# =========================
def ask(prompt: str, default: str) -> str:
    value = input(f"{prompt} [{default}]: ").strip()
    return value or default


def ask_plain(prompt: str) -> str:
    return input(prompt).strip()


def ask_yes_no(prompt: str) -> bool:
    while True:
        ans = input(prompt).strip().lower()
        if ans in ("y", "yes", "s", "si", "sì"):
            return True
        if ans in ("n", "no"):
            return False
        print("Risposta non valida. Digita 'si' o 'no'.")


# =========================
# ISIN resolver (ENV -> mapping -> fallback)
# =========================
def resolve_isin_for_symbol(symbol: str) -> str:
    # 1) ENV (pipeline-friendly)
    env_isin = os.environ.get("ESTRAZIONE_ISIN", "").strip()
    if env_isin:
        return env_isin

    # 2) Mapping minimo (coerente col .command)
    s = (symbol or "").strip().upper().replace(" ", "")
    if s == "JEDI":
        return "IE000YU9K6K2"
    if s == "QUTM":
        return "IE0007Y8Y157"

    # 3) Fallback vuoto (si chiederà all’utente)
    return ""


def ensure_isin_interactive(symbol: str) -> str:
    isin = resolve_isin_for_symbol(symbol)
    if not isin:
        isin = ask("Inserisci ISIN (es. IE000YU9K6K2)", default="").strip()
    if not isin:
        return ""
    # utile per passaggi successivi / coerenza tra moduli
    os.environ["ESTRAZIONE_ISIN"] = isin
    return isin


# =========================
# Gateway / port check
# =========================
def check_port_open(host: str, port: int, timeout_sec: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_sec):
            return True
    except OSError:
        return False


def wait_for_gateway(host: str, port: int, timeout_sec: int) -> None:
    while True:
        if check_port_open(host, port, timeout_sec):
            return
        print("GATEWAY DISCONNESSO")
        ans = input("Quando connesso premere y: ").strip().lower()
        if ans == "y":
            continue
        print("Input non valido. Premi 'y' quando il gateway è connesso.")


# =========================
# IB symbol resolution (matching + contract details)
# =========================
@dataclass(frozen=True)
class SymbolCandidate:
    conId: int
    symbol: str
    secType: str
    primaryExchange: str
    currency: str
    description: str


@dataclass(frozen=True)
class ContractFullDescription:
    conId: int
    symbol: str
    localSymbol: str
    secType: str
    exchange: str
    primaryExchange: str
    currency: str
    longName: str
    marketName: str
    tradingClass: str


class SecDefApp(EWrapper, EClient):
    def __init__(self) -> None:
        EClient.__init__(self, self)

        self.ready = threading.Event()

        self._match_done = threading.Event()
        self._match_results: List[SymbolCandidate] = []
        self._match_err: Optional[str] = None

        self._details_done = threading.Event()
        self._details: List = []
        self._details_err: Optional[str] = None

        self._req_match_id = 5101
        self._req_details_id = 5102

    def nextValidId(self, orderId: int) -> None:
        self.ready.set()

    def error(self, reqId, errorCode, errorString, advancedOrderRejectJson="") -> None:
        # 2104/2107/2158 sono messaggi informativi (farm conn), non bloccanti.
        if errorCode in (2104, 2107, 2158):
            return

        msg = f"Error {errorCode}, reqId {reqId}: {errorString}"
        print(msg)

        if reqId == self._req_match_id and errorCode in (162, 200, 321):
            self._match_err = msg
            self._match_done.set()

        if reqId == self._req_details_id and errorCode in (162, 200, 321):
            self._details_err = msg
            self._details_done.set()

    # Matching symbols
    def symbolSamples(self, reqId: int, contractDescriptions) -> None:
        if reqId != self._req_match_id:
            return

        results: List[SymbolCandidate] = []
        for cd in contractDescriptions:
            c = cd.contract
            results.append(
                SymbolCandidate(
                    conId=int(getattr(c, "conId", 0) or 0),
                    symbol=str(getattr(c, "symbol", "") or ""),
                    secType=str(getattr(c, "secType", "") or ""),
                    primaryExchange=str(getattr(c, "primaryExchange", "") or ""),
                    currency=str(getattr(c, "currency", "") or ""),
                    description=str(getattr(cd, "description", "") or ""),
                )
            )

        self._match_results = results
        self._match_done.set()

    # Contract details
    def contractDetails(self, reqId, contractDetails) -> None:
        if reqId == self._req_details_id:
            self._details.append(contractDetails)

    def contractDetailsEnd(self, reqId: int) -> None:
        if reqId == self._req_details_id:
            self._details_done.set()


def pick_candidate_interactively(cands: List[SymbolCandidate]) -> Optional[SymbolCandidate]:
    cands = [c for c in cands if c.conId]
    if not cands:
        print("Nessun risultato valido (conId mancante).")
        return None

    cands.sort(key=lambda x: (x.symbol, x.secType, x.currency, x.primaryExchange, x.conId))
    shown = cands[:10]

    print("\nRisultati trovati (max 10):")
    for i, c in enumerate(shown, start=1):
        print(
            f"{i:>2}) conId={c.conId} | {c.symbol} | {c.secType} | "
            f"{c.currency} | primExch={c.primaryExchange or '-'} | {c.description}"
        )

    while True:
        raw = input("Seleziona 1..N oppure 0 per reinserire il codice: ").strip()
        if raw.isdigit():
            n = int(raw)
            if n == 0:
                return None
            if 1 <= n <= len(shown):
                return shown[n - 1]
        print("Scelta non valida.")


def resolve_contract_interactive(host: str, port: int, timeout_sec: int) -> ContractFullDescription:
    """
    Loop:
    - chiedi codice
    - reqMatchingSymbols
    - scegli candidato
    - reqContractDetails
    - mostra descrizione completa
    - conferma
    """
    app = SecDefApp()
    app.connect(host, port, 97)  # clientId
    t = threading.Thread(target=app.run, daemon=True)
    t.start()

    if not app.ready.wait(timeout=timeout_sec):
        try:
            app.disconnect()
        except Exception:
            pass
        raise RuntimeError("Timeout handshake IB (nextValidId).")

    try:
        while True:
            code = ask_plain("Inserisci codice titolo (ticker/ISIN/testo di ricerca, es. AAPL, ES, IE000...): ")
            if not code:
                print("Input vuoto. Riprova.")
                continue

            # Matching
            app._match_results = []
            app._match_err = None
            app._match_done.clear()

            print(f"\nRicerca titolo su IB: '{code}' ...")
            app.reqMatchingSymbols(app._req_match_id, code)

            if not app._match_done.wait(timeout=10):
                print("❌ Timeout reqMatchingSymbols. Riprova.")
                continue
            if app._match_err:
                print(f"❌ Errore matching: {app._match_err}")
                continue

            picked = pick_candidate_interactively(app._match_results)
            if picked is None:
                print("\nRipartiamo dalla richiesta del codice.\n")
                continue

            # Details (da conId)
            app._details = []
            app._details_err = None
            app._details_done.clear()

            c = Contract()
            c.conId = picked.conId
            c.exchange = "SMART"

            print(f"\nRichiedo contractDetails per conId={picked.conId} ...")
            app.reqContractDetails(app._req_details_id, c)

            if not app._details_done.wait(timeout=10):
                print("❌ Timeout reqContractDetails. Riprova.")
                continue
            if app._details_err:
                print(f"❌ Errore contractDetails: {app._details_err}")
                continue
            if not app._details:
                print("❌ Nessun contractDetails ricevuto. Riprova.")
                continue

            d0 = app._details[0]
            c0 = d0.contract

            full = ContractFullDescription(
                conId=int(getattr(c0, "conId", 0) or 0),
                symbol=str(getattr(c0, "symbol", "") or ""),
                localSymbol=str(getattr(c0, "localSymbol", "") or ""),
                secType=str(getattr(c0, "secType", "") or ""),
                exchange=str(getattr(c0, "exchange", "") or ""),
                primaryExchange=str(getattr(c0, "primaryExchange", "") or ""),
                currency=str(getattr(c0, "currency", "") or ""),
                longName=str(getattr(d0, "longName", "") or ""),
                marketName=str(getattr(d0, "marketName", "") or ""),
                tradingClass=str(getattr(c0, "tradingClass", "") or ""),
            )

            print("\nDescrizione titolo trovata:")
            print(f"- conId:          {full.conId}")
            print(f"- symbol:         {full.symbol}")
            print(f"- localSymbol:    {full.localSymbol}")
            print(f"- secType:        {full.secType}")
            print(f"- exchange:       {full.exchange}")
            print(f"- primaryExchange:{full.primaryExchange}")
            print(f"- currency:       {full.currency}")
            print(f"- tradingClass:   {full.tradingClass}")
            print(f"- marketName:     {full.marketName}")
            print(f"- longName:       {full.longName}")

            if ask_yes_no("\nIl titolo va bene? (si/no): "):
                return full

            print("\nTitolo non confermato. Ripartiamo dalla richiesta del codice.\n")

    finally:
        try:
            app.disconnect()
        except Exception:
            pass
        time.sleep(0.2)


# =========================
# Subprocess launcher (CTRL+C safe)
# =========================
def _spawn_in_own_process_group(cmd: List[str]) -> subprocess.Popen:
    """
    Avvia il figlio in un process group separato così da poter propagare CTRL+C in modo affidabile.
    """
    if platform.system().lower().startswith("win"):
        return subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    return subprocess.Popen(cmd, start_new_session=True)


def _interrupt_child_process(proc: subprocess.Popen) -> None:
    """
    Propaga un interrupt al figlio (e al suo process group).
    """
    if proc.poll() is not None:
        return

    if platform.system().lower().startswith("win"):
        try:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        except Exception:
            proc.terminate()
        return

    try:
        os.killpg(proc.pid, signal.SIGINT)
    except Exception:
        proc.terminate()


def _kill_child_process(proc: subprocess.Popen) -> None:
    """
    Forza l'uccisione del figlio (e al suo process group).
    """
    if proc.poll() is not None:
        return

    if platform.system().lower().startswith("win"):
        try:
            proc.kill()
        except Exception:
            pass
        return

    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# =========================
# MAIN
# =========================
def main() -> int:
    print("=" * 60)
    print("Configurazione estrazione dati (Interactive Brokers)")
    print("=" * 60)

    host = ask("Host IB Gateway", DEFAULT_HOST)
    port = int(ask("Porta IB Gateway", str(DEFAULT_PORT)))

    # 1) Gateway check + attesa
    wait_for_gateway(host, port, DEFAULT_TIMEOUT_SEC)

    # 2) Risoluzione titolo (prima dei parametri)
    try:
        contract_desc = resolve_contract_interactive(host, port, DEFAULT_TIMEOUT_SEC)
    except Exception as e:
        print(f"\nErrore risoluzione titolo: {e}")
        return 1

    # 2b) ISIN (obbligatorio per downstream KPI/strategie)
    isin = ensure_isin_interactive(contract_desc.symbol)
    if not isin:
        print("\n[ERROR] ISIN mancante. Inserisci ISIN o imposta ESTRAZIONE_ISIN.")
        return 2

    # 3) Parametri (SOLO timeframe e duration)
    timeframe = ask("Inserisci timeframe candele (es. 15m, 30m, 1h)", default="15m")
    duration = ask("Inserisci duration/lookback (es. 1d, 5d, 2w, 40w)", default="1d")

    log_level = ask("Livello di log (DEBUG, INFO, WARNING, ERROR)", default="INFO")

    # Exchange/currency/secType: derivati dal contract, con fallback ragionevoli
    exchange = contract_desc.exchange or "SMART"
    currency = contract_desc.currency or "USD"
    sec_type = contract_desc.secType or "STK"

    print("\nRiepilogo configurazione:")
    print(f"  titolo    : {contract_desc.symbol} {sec_type} {currency} | conId={contract_desc.conId}")
    print(f"  isin      : {isin}")
    print(f"  exchange  : {exchange} (primary={contract_desc.primaryExchange or '-'})")
    print(f"  timeframe : {timeframe}")
    print(f"  duration  : {duration}")
    print(f"  log level : {log_level}")
    print("-" * 60)

    confirm = input("Avviare l'estrazione? [y/N]: ").strip().lower()
    if confirm != "y":
        print("Operazione annullata.")
        return 0

    # 4) Avvio del processo estrazione.main (NO frequency)
    cmd = [
        sys.executable,
        "-m",
        "estrazione.main",
        "--timeframe", timeframe,
        "--duration", duration,
        "--log-level", log_level,
        "--conid", str(contract_desc.conId),
        "--symbol", contract_desc.symbol,
        "--exchange", exchange,
        "--currency", currency,
        "--sec-type", sec_type,
        "--isin", isin,
    ]

    print("\nEsecuzione comando:")
    print(" ".join(cmd))
    print("-" * 60)

    proc: Optional[subprocess.Popen] = None
    try:
        proc = _spawn_in_own_process_group(cmd)
        return proc.wait()

    except KeyboardInterrupt:
        print("\nInterrotto (CTRL+C). Invio interrupt al processo di estrazione...")

        if proc is None:
            return 130

        _interrupt_child_process(proc)

        try:
            return proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            print("Processo non terminato, forzo chiusura...")
            _kill_child_process(proc)
            return 130

    except Exception as e:
        print(f"\nErrore durante l'esecuzione: {e}")
        if proc is not None:
            _kill_child_process(proc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


