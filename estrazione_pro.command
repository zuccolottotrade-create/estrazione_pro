#!/bin/zsh
set -e

echo "======================================"
echo " Avvio applicazione estrazione_pro"
echo "======================================"
echo

cd "$(dirname "$0")"

pause_if_needed() {
  local msg="$1"
  if [[ "${PIPELINE_MODE:-0}" != "1" ]]; then
    printf "%s" "$msg"
    read -r _
    echo
  fi
}

# ------------------------------------------------------------
# Virtualenv locale
# ------------------------------------------------------------
if [[ ! -f ".venv/bin/activate" ]]; then
  echo "ERRORE: virtual environment (.venv) non trovata."
  echo "Contatta il supporto tecnico."
  echo
  pause_if_needed "Premi INVIO per uscire..."
  exit 1
fi

source .venv/bin/activate

PY=".venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  PY=".venv/bin/python"
fi
if [[ ! -x "$PY" ]]; then
  echo "ERRORE: interprete Python del virtualenv non trovato in .venv/bin/."
  echo
  pause_if_needed "Premi INVIO per uscire..."
  exit 1
fi

echo "Python in uso:"
"$PY" -V
echo

# Serve per rendere importabile 'estrazione' quando usiamo: python -m estrazione.main
"$PY" -m pip install -e . >/dev/null 2>&1 || true

export PYTHONUNBUFFERED=1

# ------------------------------------------------------------
# PIPELINE MODE: esecuzione singola non-interattiva
# ------------------------------------------------------------
if [[ "${PIPELINE_MODE:-0}" == "1" ]]; then
  echo "======================================"
  echo " estrazione_pro | PIPELINE_MODE=1"
  echo " Esecuzione singola (no interazione)"
  echo "======================================"

  SUITE_ROOT="${PY_SUITE_ROOT:-}"
  if [[ -z "$SUITE_ROOT" ]]; then
    SUITE_ROOT="$(cd .. && pwd)"
  fi

  DATA_DIR="${PY_SUITE_DATA_DIR:-}"
  if [[ -z "$DATA_DIR" ]]; then
    DATA_DIR="$SUITE_ROOT/_data/Test Data"
    echo "[PIPE][WARN] PY_SUITE_DATA_DIR non impostata: uso default -> $DATA_DIR"
  fi
  mkdir -p "$DATA_DIR"

   TIMEFRAME="${ESTRAZIONE_TIMEFRAME:-1d}"   # timeframe candele (bar size IB)
  DURATION="${ESTRAZIONE_DURATION:-40w}"    # lookback storico

  LOG_LEVEL="${ESTRAZIONE_LOG_LEVEL:-DEBUG}"

  CONID="${ESTRAZIONE_CONID:-571022128}"
  SYMBOL="${ESTRAZIONE_SYMBOL:-JEDI}"
  EXCHANGE="${ESTRAZIONE_EXCHANGE:-SMART}"

  if [[ -z "$SYMBOL" ]]; then SYMBOL="JEDI"; fi
  if [[ -z "$EXCHANGE" ]]; then EXCHANGE="SMART"; fi

  # ----------------------------------------------------------
  # ISIN: ENV -> mapping -> FAIL (con debug)
  # ----------------------------------------------------------
  SYMBOL_NORM="${SYMBOL:u}"
  SYMBOL_NORM="${SYMBOL_NORM//[[:space:]]/}"

  ISIN="${ESTRAZIONE_ISIN:-}"
  ISIN="${ISIN//[[:space:]]/}"

  if [[ -z "$ISIN" ]]; then
    case "$SYMBOL_NORM" in
      JEDI) ISIN="IE000YU9K6K2" ;;
      QUTM) ISIN="IE0007Y8Y157" ;;
      *) ISIN="" ;;
    esac
  fi

  echo "[PIPE][DBG] SYMBOL=<$SYMBOL> norm=<$SYMBOL_NORM>"
  echo "[PIPE][DBG] ESTRAZIONE_ISIN=<$ESTRAZIONE_ISIN>"
  echo "[PIPE][DBG] ISIN risolto=<$ISIN>"

  if [[ -z "$ISIN" ]]; then
    echo "[PIPE][ERROR] ISIN mancante per SYMBOL=$SYMBOL (norm=$SYMBOL_NORM)"
    echo "Soluzioni:"
    echo "  1) export ESTRAZIONE_ISIN=\"<ISIN>\""
    echo "  2) aggiungi mapping SYMBOL->ISIN nel launcher (case)"
    exit 0
  fi

  export OUTPUT_DIR="$DATA_DIR"

  echo "[PIPE] SUITE_ROOT=$SUITE_ROOT"
  echo "[PIPE] OUTPUT_DIR=$OUTPUT_DIR"
  echo "[PIPE] SYMBOL=$SYMBOL | ISIN=$ISIN | TIMEFRAME=$TIMEFRAME | DURATION=$DURATION"
  "$PY" -c "from estrazione.config.settings import AppSettings; print('[PIPE] AppSettings.output_dir =', AppSettings().output_dir)"

  sentinel="$DATA_DIR/.pipeline_estrazione_start"
  : > "$sentinel"

  cmd=("$PY" -u -m estrazione.main
    --timeframe "$TIMEFRAME"
    --duration "$DURATION"
    --log-level "$LOG_LEVEL"
    --conid "$CONID"
    --symbol "$SYMBOL"
    --exchange "$EXCHANGE"
    --isin "$ISIN"
  )


  echo "[PIPE] ${cmd[@]}"
  echo

  set +e
  "${cmd[@]}"
  rc=$?
  set -e

  if [[ "$rc" -ne 0 ]]; then
    rm -f "$sentinel" >/dev/null 2>&1 || true
    echo "ERRORE: estrazione terminata con exit=$rc"
    exit "$rc"
  fi



  new_count="$(find "$DATA_DIR" -maxdepth 1 -type f -name "RAW_${SYMBOL}_*.csv" -newer "$sentinel" 2>/dev/null | wc -l | tr -d ' ')"

  marker="$DATA_DIR/.latest_raw_${SYMBOL}.path"
  latest_raw="$(find "$DATA_DIR" -maxdepth 1 -type f -name "RAW_${SYMBOL}_*.csv" -print0 2>/dev/null \
    | xargs -0 stat -f "%m %N" 2>/dev/null \
    | sort -nr \
    | head -1 \
    | sed 's/^[0-9]\{1,\} //')"

  if [[ -n "$latest_raw" ]]; then
    print -r -- "$latest_raw" > "$marker"
    echo "[PIPE] latest RAW per KPI: $latest_raw"
    echo "[PIPE] marker scritto: $marker"
  else
    echo "[PIPE][WARN] nessun RAW trovato con pattern: $DATA_DIR/RAW_${SYMBOL}_*.csv (marker non scritto)"
  fi

  rm -f "$sentinel" >/dev/null 2>&1 || true

  if [[ "$rc" -ne 0 ]]; then
    echo "ERRORE: estrazione terminata con exit=$rc"
    exit "$rc"
  fi

  echo
  echo "estrazione_pro PIPELINE_MODE=1 terminata (exit=0) | nuovi CSV RAW (RAW_${SYMBOL}_*.csv): ${new_count:-0}"
  exit 0
fi

# ------------------------------------------------------------
# Modalità interattiva (default)
# ------------------------------------------------------------
LAUNCHER="./src/estrazione/cli/estrazione_pro.py"
if [[ ! -f "$LAUNCHER" ]]; then
  echo "ERRORE: launcher non trovato: $LAUNCHER"
  echo
  pause_if_needed "Premi INVIO per uscire..."
  exit 1
fi

echo "Avvio launcher interattivo: $LAUNCHER"
echo

"$PY" -u "$LAUNCHER"

echo
echo "Esecuzione terminata."
pause_if_needed "Premi INVIO per passare al PROSSIMO MODULO..."
