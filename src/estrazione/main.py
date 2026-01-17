from __future__ import annotations

import argparse
import logging
import time

from .config.logging import setup_logging
from .config.settings import AppSettings
from .extractors.es_front_month import ESExtractionParams, ESFrontMonthHistoricalExtractor
from .gateway.precheck import run_prechecks
from .loaders.csv_loader import CSVLoader
from .transformers.ib_datetime import bars_to_rows_with_symbol_utc
from .transformers.validation import validate_trace_rows
from .utils.parsing import parse_duration, parse_frequency_seconds, parse_timeframe
from .utils.stop import STOP_EVENT, install_sigint_handler
from .utils.time import now_human, now_ts

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Estrazione storico ES front month da IB gateway e salvataggio CSV.\n"
            "Tracciato: symbol,date,time,open,high,low,close,volume (date/time in UTC)."
        )
    )

    p.add_argument("--timeframe", required=True, help="Esempio: 15m, 1h, 1d")
    p.add_argument("--duration", required=True, help="Esempio: 5d, 2w, 1m")
    p.add_argument("--frequency", required=True, help="Esempio: 10m, 1h (cadenzamento estrazioni)")

    p.add_argument("--host", default=None, help="IB host (default da env/setting)")
    p.add_argument("--port", type=int, default=None, help="IB port (default da env/setting)")

    p.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    return p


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

    loader = CSVLoader(output_dir=settings.output_dir)

    # Scheduling: primo run subito, poi a cadenza stabile dall'istante iniziale
    start_time = time.time()
    next_run = start_time
    run_count = 0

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

        try:
            extractor = ESFrontMonthHistoricalExtractor(params)

            # NB: extractor deve restituire (exp, symbol, timezone_id, bars)
            exp, symbol, timezone_id, bars = extractor.extract()

            # Trasformazione tracciato: aggiunta symbol + split date/time + normalizzazione UTC
            rows = bars_to_rows_with_symbol_utc(
                bars=bars,
                symbol=symbol,
                source_tz=timezone_id,
            )

            # Validazione schema/tracciato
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

            filename = f"{symbol}_{exp}_{bar_size.replace(' ', '')}_{now_ts()}.csv"
            out_path = loader.save(rows, filename)
            log.info("CSV salvato: %s", out_path)

        except Exception as e:
            log.error("Estrazione fallita: %s", e)

        # Pianifica prossima esecuzione a N secondi dall'istante iniziale
        next_run = start_time + run_count * freq_sec

        if STOP_EVENT.is_set():
            break

        wait_sec = max(0, int(next_run - time.time()))
        log.info("Prossima esecuzione tra ~%s secondi (CTRL+C per fermare).", wait_sec)

    log.info("Uscita completata.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())





