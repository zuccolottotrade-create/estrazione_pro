#!/usr/bin/env python3
from __future__ import annotations

"""
estrazione_pro - main entrypoint
Lanciato via: python -m estrazione.main
"""

# ============================================================
# Bootstrap sys.path (suite root)
#   .../Py_SUITE_TRADING/1. estrazione_pro/src/estrazione/main.py
#   parents[0]=estrazione, [1]=src, [2]=1. estrazione_pro, [3]=Py_SUITE_TRADING
# ============================================================
import sys
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parents[3]
if str(SUITE_ROOT) not in sys.path:
    sys.path.insert(0, str(SUITE_ROOT))

# ============================================================
# Standard imports
# ============================================================
import argparse
import os
import logging
import threading
from datetime import datetime
from typing import Optional, Sequence

import pandas as pd
from ibapi.contract import Contract

from estrazione.config.settings import AppSettings
from estrazione.gateway.ib_client import IBGatewayClient, HistoricalRequest

log = logging.getLogger("estrazione")


# ============================================================
# Logging
# ============================================================
def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, (level or "INFO").upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def log_runtime_paths() -> None:
    log.info("CWD=%s", os.getcwd())
    log.info("MAIN=%s", Path(__file__).resolve())
    log.info("SUITE_ROOT=%s", SUITE_ROOT)


# ============================================================
# Naming helpers
# ============================================================
def bar_size_to_legacy_name(bar_size: str) -> str:
    """
    Converte '15 mins', '1 hour', '1 day' -> '15min', '1hour', '1day'
    (formato legacy naming richiesto)
    """
    s = (bar_size or "").strip().lower()
    s = s.replace(" ", "")
    s = s.replace("mins", "min")
    s = s.replace("minutes", "min")
    s = s.replace("hours", "hour")
    s = s.replace("days", "day")
    return s


# ============================================================
# ISIN resolver
# ============================================================
def resolve_isin(cli_isin: str | None, symbol: str) -> str:
    # 1) CLI
    if cli_isin and cli_isin.strip():
        return cli_isin.strip()

    # 2) ENV (pipeline-friendly)
    env_isin = os.environ.get("ESTRAZIONE_ISIN", "").strip()
    if env_isin:
        return env_isin

    # 3) Fallback: vuoto (centralizzato)
    return ""


# ============================================================
# Argparse
# ============================================================
def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="estrazione_pro - IB historical data")
    p.add_argument("--isin", type=str, default=None, help="ISIN dello strumento (override)")
    p.add_argument("--timeframe", required=True, help="timeframe candele: es. 15m, 1h, 1d (usato per bar size + naming)")
    p.add_argument("--duration", required=True, help="lookback: es. 40w, 1d, 10d")
    p.add_argument("--log-level", default="INFO")
    p.add_argument("--conid", required=True)
    p.add_argument("--symbol", required=True)

    # opzionali contract
    p.add_argument("--exchange", default="SMART")
    p.add_argument("--currency", default="USD")
    p.add_argument("--sec-type", default="STK")  # STK/ETF/FUT...
    return p


# ============================================================
# Helpers
# ============================================================
def _duration_from_arg(duration: str) -> str:
    """Converte 40w -> '40 W', 10d -> '10 D'."""
    d = (duration or "").strip().lower()
    if d.endswith("w"):
        return f"{d[:-1]} W"
    if d.endswith("d"):
        return f"{d[:-1]} D"
    if d.endswith("m"):
        return f"{d[:-1]} M"
    if d.endswith("y"):
        return f"{d[:-1]} Y"
    return (duration or "").strip()


def _bar_size_from_timeframe(timeframe: str) -> str:
    """
    Converte timeframe candele (es. 15m, 1h, 1d) nel formato richiesto da IB (barSizeSetting):
      - 15m -> '15 mins'
      - 1h  -> '1 hour'
      - 2h  -> '2 hours'
      - 1d  -> '1 day'
    Se passi già '15 mins'/'1 hour'/'1 day', lo lascia invariato.
    """
    tf = (timeframe or "").strip()
    f = tf.lower()

    if not f:
        raise ValueError("timeframe vuoto: usa es. 15m, 30m, 1h, 1d")

    # già in formato IB (tollerante)
    if "min" in f or "hour" in f or "day" in f:
        return tf

    if f.endswith("m"):
        n = f[:-1]
        return f"{n} mins"
    if f.endswith("h"):
        n = f[:-1]
        return f"{n} hour" if n == "1" else f"{n} hours"
    if f.endswith("d"):
        n = f[:-1]
        return f"{n} day" if n == "1" else f"{n} days"

    return tf


def _build_contract_from_conid(conid: int, symbol: str, sec_type: str, exchange: str, currency: str) -> Contract:
    c = Contract()
    c.conId = conid
    c.symbol = symbol
    c.secType = sec_type
    c.exchange = exchange
    c.currency = currency
    return c


def _bars_to_df(bars: list[list]) -> pd.DataFrame:
    """
    Layout atteso: [datetime, open, high, low, close, volume]
    """
    if not bars:
        return pd.DataFrame(columns=["datetime", "open", "high", "low", "close", "volume"])

    n = len(bars[0])
    base = ["datetime", "open", "high", "low", "close", "volume"]
    cols = base[:n] if n <= len(base) else base + [f"col{i}" for i in range(len(base), n)]
    return pd.DataFrame(bars, columns=cols)


def _normalize_for_kpi(df: pd.DataFrame, symbol: str, isin: str) -> pd.DataFrame:
    """
    Converte df da schema estrazione (datetime, ohlcv) a schema atteso da KPI_calcolo:
    symbol, isin, date, time, open, high, low, close, volume, datetime

    NOTE IMPORTANTI:
    - OHLC sono forzati a dtype float (necessario per export EU con decimal=',')
    - volume è forzato a numerico
    - datetime finale nel formato: 'YYYYMMDD  HH:MM:SS' (doppio spazio)
    """

    # -----------------------------
    # Caso DF vuoto
    # -----------------------------
    if df is None or df.empty:
        return pd.DataFrame(
            columns=[
                "symbol", "isin", "date", "time",
                "open", "high", "low", "close", "volume",
                "datetime",
            ]
        )

    out = df.copy()

    # -----------------------------
    # Parsing datetime
    # -----------------------------
    dt = pd.to_datetime(out.get("datetime"), errors="coerce")

    # date / time in formato EU
    out["date"] = dt.dt.strftime("%d/%m/%y")
    out["time"] = dt.dt.strftime("%H:%M:%S")

    # datetime string finale (YYYYMMDD␠␠HH:MM:SS)
    out["datetime"] = dt.dt.strftime("%Y%m%d  %H:%M:%S")

    # -----------------------------
    # Identificativi
    # -----------------------------
    out["symbol"] = symbol
    out["isin"] = (isin or "").strip()

    # -----------------------------
    # Garantisce colonne OHLC + dtype numerico (EU-safe)
    # -----------------------------
    for c in ["open", "high", "low", "close"]:
        if c not in out.columns:
            out[c] = pd.NA
        out[c] = pd.to_numeric(out[c], errors="coerce")

    # volume (tipicamente intero)
    if "volume" not in out.columns:
        out["volume"] = pd.NA
    out["volume"] = pd.to_numeric(out["volume"], errors="coerce")

    # -----------------------------
    # Riordino colonne (schema KPI)
    # -----------------------------
    base_cols = [
        "symbol", "isin", "date", "time",
        "open", "high", "low", "close", "volume",
        "datetime",
    ]
    extra_cols = [c for c in out.columns if c not in base_cols]

    out = out[base_cols + extra_cols]

    return out



# ============================================================
# Main
# ============================================================
def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        args = build_arg_parser().parse_args(argv)

        setup_logging(args.log_level)
        log_runtime_paths()

        pipe_mode = os.getenv("PIPELINE_MODE", "0") == "1"

        # output dir
        if pipe_mode:
            out_dir = os.getenv("PY_SUITE_DATA_DIR", "").strip()
            if not out_dir:
                raise SystemExit("PIPELINE_MODE=1 ma PY_SUITE_DATA_DIR non impostata")
            output_dir = Path(out_dir).resolve()
        else:
            output_dir = (SUITE_ROOT / "_data" / "Test Data").resolve()

        output_dir.mkdir(parents=True, exist_ok=True)
        log.info("Output dir: %s", output_dir)

        # settings + request params
        settings = AppSettings()

        duration_str = _duration_from_arg(args.duration)
        bar_size = _bar_size_from_timeframe(args.timeframe)

        # RISOLVI ISIN (CLI -> ENV -> fallback)
        isin = resolve_isin(args.isin, args.symbol)
        if not isin:
            log.warning("ISIN non valorizzato (usa --isin oppure export ESTRAZIONE_ISIN=...).")

        log.info(
            "IB request: symbol=%s isin=%s conId=%s secType=%s exch=%s ccy=%s | timeframe=%s -> bar_size=%s | duration=%s -> duration_str=%s | hist_timeout=%ss",
            args.symbol,
            isin,
            args.conid,
            args.sec_type,
            args.exchange,
            args.currency,
            args.timeframe,
            bar_size,
            args.duration,
            duration_str,
            settings.historical_timeout_sec,
        )

        contract = _build_contract_from_conid(
            conid=int(args.conid),
            symbol=args.symbol,
            sec_type=args.sec_type,
            exchange=args.exchange,
            currency=args.currency,
        )

        req = HistoricalRequest(
            bar_size=bar_size,
            duration=duration_str,
            what_to_show="TRADES",
            use_rth=0,
            end_datetime="",
        )

        # ============================================================
        # Fetch
        # ============================================================
        client_id = int(settings.client_id_base)
        timeout_sec = int(settings.timeout_sec)

        client = IBGatewayClient(
            settings.host,
            int(settings.port),
            client_id,
            timeout_sec,
        )

        stop_event = threading.Event()

        try:
            client.connect()
            bars = client.get_historical_bars(
                contract=contract,
                req=req,
                timeout_sec=int(settings.historical_timeout_sec),
                stop_event=stop_event,
            )
        finally:
            try:
                client.disconnect()
            except Exception:
                pass

        n_bars = 0 if bars is None else len(bars)
        log.info("Bars received: %d", n_bars)

        df_raw = _bars_to_df(bars or [])
        df = _normalize_for_kpi(df_raw, symbol=args.symbol, isin=isin)

        if df.empty:
            log.warning("⚠️ DF vuoto -> scrivo CSV vuoto per tracciabilità")
        else:
            log.info("DF shape: %s", df.shape)

        # ============================================================
        # WRITE: naming legacy richiesto
        # RAW_JEDI_NA_1hour_YYYYMMDD_HHMMSS.csv
        # (1hour deriva dal bar_size reale IB)
        # ============================================================
        legacy_bar = bar_size_to_legacy_name(bar_size)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")

        filename = f"RAW_{args.symbol}_NA_{legacy_bar}_{ts}.csv"
        output_path = output_dir / filename

        log.info("Output file target: %s", output_path.resolve())

        try:
            df.to_csv(
                output_path,
                index=False,
                sep=";",
                decimal=",",
                float_format="%.10g",
            )

            log.info("Wrote file OK: %s (%d bytes)", output_path.resolve(), output_path.stat().st_size)
        except Exception:
            log.exception("❌ Scrittura file fallita")
            raise

        log.info("estrazione_pro completata")
        return 0

    except KeyboardInterrupt:
        # Ctrl+C: uscita pulita, nessun traceback
        try:
            log.warning("Interruzione richiesta dall’utente (Ctrl+C). Uscita pulita.")
        except Exception:
            pass
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
