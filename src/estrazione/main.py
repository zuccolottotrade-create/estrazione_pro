from __future__ import annotations

import argparse
import logging
import time

import os

from ibapi.contract import Contract

from .config.logging import setup_logging
from .config.settings import AppSettings
from .extractors.es_front_month import ESExtractionParams, ESFrontMonthHistoricalExtractor
from .gateway.ib_client import HistoricalRequest, IBGatewayClient
from .gateway.precheck import run_prechecks
from .loaders.csv_loader import CSVLoader, CSVSpec
from .transformers.ib_datetime import bars_to_rows_with_symbol_utc
from .transformers.validation import validate_trace_rows
from .utils.parsing import parse_duration, parse_frequency_seconds, parse_timeframe
from .utils.stop import STOP_EVENT, install_sigint_handler
from .utils.time import now_human, now_ts

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Estrazione storico da IB gateway e salvataggio CSV.\n"
            "Tracciato: symbol;isin;date;time;open;high;low;close;volume (date/time in UTC).\n"
            "Numeri con separatore decimale ',' e campi separati da ';'.\n\n"
            "Modalità:\n"
            "  - default: ES front month (se --conid non è specificato)\n"
            "  - generica: qualunque titolo tramite --conid (Contract ID IB)\n"
        )
    )

    p.add_argument("--timeframe", required=True, help="Esempio: 15m, 1h, 1d")
    p.add_argument("--duration", required=True, help="Esempio: 5d, 2w, 1m")
    p.add_argument("--frequency", required=True, help="Esempio: 10m, 1h (cadenzamento estrazioni)")

    p.add_argument("--host", default=None, help="IB host (default da env/setting)")
    p.add_argument("--port", type=int, default=None, help="IB port (default da env/setting)")

    p.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING, ERROR")

    # Modalità generica
    p.add_argument("--conid", type=int, default=None, help="Contract ID IB (conId).")
    p.add_argument("--symbol", default=None, help="Etichetta simbolo (opzionale) per CSV/filename.")
    p.add_argument("--exchange", default="SMART", help="Exchange per contratto in modalità conId (default: SMART).")
    p.add_argument("--what-to-show", default="TRADES", help="whatToShow (default: TRADES).")
    p.add_argument("--use-rth", type=int, default=0, help="useRTH (default: 0).")
    p.add_argument(
        "--contract-details-timeout-sec",
        type=int,
        default=None,
        help="Timeout contractDetails in modalità conId (default da settings.contract_details_timeout_sec).",
    )

    return p


def _build_contract_from_conid(conid: int, exchange: str) -> Contract:
    c = Contract()
    c.conId = conid
    c.exchange = exchange
    return c


def _extract_isin_from_contract_details(details: object) -> str | None:
    """
    Prova a estrarre l'ISIN dai ContractDetails.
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

        sec_id_list = getattr(c, "secIdList", None)
        if sec_id_list:
            for item in sec_id_list:
                tag = getattr(item, "tag", None) or getattr(item, "type", None)
                val = getattr(item, "value", None) or getattr(item, "id", None)
                if tag and str(tag).upper() == "ISIN" and val:
                    s = str(val).strip()
                    return s or None

    details_sec_id_list = getattr(details, "secIdList", None)
    if details_sec_id_list:
        for item in details_sec_id_list:
            tag = getattr(item, "tag", None) or getattr(item, "type", None)
            val = getattr(item, "value", None) or getattr(item, "id", None)
            if tag and str(tag).upper() == "ISIN" and val:
                s = str(val).strip()
                return s or None

    return None


def _inject_isin_into_rows(rows: list[list], isin: str | None) -> list[list]:
    """
    Converte righe dal vecchio tracciato (8 campi):
      symbol,date,time,open,high,low,close,volume
    al nuovo tracciato (9 campi):
      symbol,isin,date,time,open,high,low,close,volume
    """
    isin_value = isin or ""

    if not rows:
        return rows

    first_len = len(rows[0])
    if first_len == 8:
        return [[r[0], isin_value, *r[1:]] for r in rows]
    if first_len == 9:
        return rows

    raise ValueError(
        f"Formato rows inatteso: len(row)={first_len}. "
        "Atteso 8 (senza isin) oppure 9 (con isin)."
    )


def _format_numeric_with_comma(rows: list[list]) -> list[list]:
    """
    Formatta SOLO i prezzi OHLC in notazione europea (virgola) per l'OUTPUT CSV.
    Volume resta intero.
    Da chiamare DOPO validate_trace_rows().
    """
    if not rows:
        return rows

    formatted: list[list] = []

    for r in rows:
        if len(r) != 9:
            raise ValueError(f"Formato rows inatteso durante formattazione: len(row)={len(r)}")

        symbol, isin, d, t, o, h, l, c, v = r

        def fmt_price(x) -> str:
            return str(float(x)).replace(".", ",")

        formatted.append(
            [
                symbol,
                isin,
                d,
                t,
                fmt_price(o),
                fmt_price(h),
                fmt_price(l),
                fmt_price(c),
                str(int(v)),
            ]
        )

    return formatted


def _extract_generic_by_conid(
    *,
    host: str,
    port: int,
    client_id: int,
    timeout_sec: int,
    contract: Contract,
    bar_size: str,
    duration: str,
    what_to_show: str,
    use_rth: int,
    contract_details_timeout_sec: int,
    historical_timeout_sec: int,
) -> tuple[str, str | None, str | None, list[list]]:
    """
    Ritorna: (symbol, timezone_id, isin, bars)
    """
    req = HistoricalRequest(
        bar_size=bar_size,
        duration=duration,
        what_to_show=what_to_show,
        use_rth=use_rth,
        end_datetime="",
    )

    with IBGatewayClient(
        host=host,
        port=port,
        client_id=client_id,
        timeout_sec=timeout_sec,
    ) as client:
        details = client.get_contract_details(contract=contract, timeout_sec=contract_details_timeout_sec)

        timezone_id = getattr(details, "timeZoneId", None)
        isin = _extract_isin_from_contract_details(details)

        c0 = getattr(details, "contract", None)
        sym = ""
        if c0 is not None:
            sym = (getattr(c0, "symbol", None) or getattr(c0, "localSymbol", None) or "") or ""

        bars = client.get_historical_bars(
            contract=contract,
            req=req,
            timeout_sec=historical_timeout_sec,
            stop_event=STOP_EVENT,
        )

    return sym, timezone_id, isin, bars


def main() -> int:
    install_sigint_handler()

    settings = AppSettings()
    parser = build_parser()
    args = parser.parse_args()

    setup_logging(level=args.log_level)
    log.info("Avvio - %s", now_human())

    host = args.host or settings.host
    port = args.port or settings.port

    # Parsing parametri
    try:
        bar_size = parse_timeframe(args.timeframe)
        duration = parse_duration(args.duration)
        freq_sec = parse_frequency_seconds(args.frequency)
    except ValueError as e:
        log.error("Parametri non validi: %s", e)
        return 2

    log.info("Parametri: bar_size=%s | duration=%s | frequency=%ss", bar_size, duration, freq_sec)

    # Precheck
    try:
        run_prechecks(host=host, port=port, timeout_sec=settings.timeout_sec)
    except Exception as e:
        log.error("Precheck fallito: %s", e)
        return 2

    loader = CSVLoader(
        output_dir=settings.output_dir,
        spec=CSVSpec(delimiter=";"),
    )

    start_time = time.time()
    next_run = start_time
    run_count = 0

    generic_mode = args.conid is not None
    if generic_mode:
        log.info("Modalità: GENERICA (conId=%s, exchange=%s)", args.conid, args.exchange)
    else:
        log.info("Modalità: ES FRONT MONTH (default)")

    contract_details_timeout = args.contract_details_timeout_sec or settings.contract_details_timeout_sec

    while not STOP_EVENT.is_set():
        now = time.time()
        if now < next_run:
            time.sleep(min(0.5, next_run - now))
            continue

        run_count += 1
        client_id = settings.client_id_base + (run_count % 8000)

        log.info("=" * 72)
        log.info("RUN #%s - %s", run_count, now_human())
        log.info("=" * 72)

        try:
            isin: str | None = None

            if generic_mode:
                contract = _build_contract_from_conid(args.conid, args.exchange)

                extracted_symbol, timezone_id, isin, bars = _extract_generic_by_conid(
                    host=host,
                    port=port,
                    client_id=client_id,
                    timeout_sec=settings.timeout_sec,
                    contract=contract,
                    bar_size=bar_size,
                    duration=duration,
                    what_to_show=args.what_to_show,
                    use_rth=args.use_rth,
                    contract_details_timeout_sec=contract_details_timeout,
                    historical_timeout_sec=settings.historical_timeout_sec,
                )

                symbol = args.symbol or extracted_symbol or f"conId{args.conid}"
                exp = "NA"

                log.info(
                    "Titolo risolto: symbol=%s | conId=%s | tz=%s | isin=%s",
                    symbol,
                    args.conid,
                    timezone_id,
                    isin,
                )

            else:
                params = ESExtractionParams(
                    host=host,
                    port=port,
                    client_id=client_id,
                    timeout_sec=settings.timeout_sec,
                    bar_size=bar_size,
                    duration=duration,
                    contract_details_timeout_sec=settings.contract_details_timeout_sec,
                    historical_timeout_sec=settings.historical_timeout_sec,
                )

                extractor = ESFrontMonthHistoricalExtractor(params)
                exp, symbol, timezone_id, isin, bars = extractor.extract()
                log.info("ES front month: symbol=%s | exp=%s | tz=%s | isin=%s", symbol, exp, timezone_id, isin)

            rows = bars_to_rows_with_symbol_utc(
                bars=bars,
                symbol=symbol,
                source_tz=timezone_id,
            )

            rows = _inject_isin_into_rows(rows, isin)

            errors = validate_trace_rows(rows)
            if errors:
                for e in errors[:10]:
                    log.error(
                        "Validation error row=%s field=%s msg=%s value=%r",
                        e.row_index,
                        e.field,
                        e.message,
                        e.value,
                    )
                raise ValueError(f"Validazione fallita: {len(errors)} errori (mostrati i primi 10).")

            rows = _format_numeric_with_comma(rows)

            filename = f"{symbol}_{exp}_{bar_size.replace(' ', '')}_{now_ts()}.csv"
            out_path = loader.save(rows, filename)
            log.info("CSV salvato: %s", out_path)

        # In pipeline esegui una sola estrazione e poi esci
        if os.getenv("PIPELINE_MODE") == "1":
            log.info("PIPELINE_MODE=1: one-shot completato, uscita.")
            break



        except Exception as e:
            log.error("Estrazione fallita: %s", e)

        next_run = start_time + run_count * freq_sec

        if STOP_EVENT.is_set():
            break

        wait_sec = max(0, int(next_run - time.time()))
        log.info("Prossima esecuzione tra ~%s secondi (CTRL+C per fermare).", wait_sec)

    log.info("Uscita completata.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())







