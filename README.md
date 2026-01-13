Di seguito trovi un **README.md completo**, pensato per essere inserito direttamente nella root del repository **`estrazione_pro`**.
È scritto come **documentazione tecnica di progetto**, senza entrare nei dettagli di codice, ma spiegando chiaramente architettura, flussi e modalità d’uso.

Puoi copiarlo integralmente.

---

# estrazione_pro

## Descrizione generale

`estrazione_pro` è un programma Python per l’**estrazione automatizzata di dati storici** (barre OHLCV) da **Interactive Brokers Gateway / TWS**, con normalizzazione temporale, validazione strutturale e salvataggio in formato CSV.

Il progetto è progettato per:

* affidabilità operativa
* separazione chiara delle responsabilità
* facilità di estensione verso nuovi strumenti e mercati
* utilizzo in pipeline ETL o sistemi di analisi quantitativa

---

## Funzionalità principali

* Connessione a Interactive Brokers tramite `ibapi`
* Estrazione barre storiche configurabili (timeframe, durata)
* Supporto a:

  * **ES front month** (modalità default)
  * **qualsiasi strumento tramite conId** (modalità generica)
* Normalizzazione timestamp in **UTC**
* Validazione rigorosa dei dati (schema, tipi, coerenza OHLC)
* Scrittura CSV con tracciato standardizzato
* Esecuzione schedulata con frequenza configurabile
* Gestione pulita dello stop (`CTRL+C`)
* Recupero e propagazione **ISIN** quando disponibile

---

## Tracciato CSV

Formato finale delle righe salvate:

```
symbol,isin,date,time,open,high,low,close,volume
```

Descrizione campi:

* `symbol` : etichetta dello strumento
* `isin`   : identificativo ISIN (opzionale, stringa vuota se non disponibile)
* `date`   : data in UTC (`YYYY-MM-DD`)
* `time`   : ora in UTC (`HH:MM:SS`)
* `open`   : prezzo di apertura
* `high`   : massimo
* `low`    : minimo
* `close`  : prezzo di chiusura
* `volume` : volume scambiato (intero ≥ 0)

---

## Architettura del progetto

La struttura segue una separazione a layer:

```
estrazione/
│
├── main.py              # Orchestrazione applicativa e CLI
│
├── config/              # Configurazione (settings, logging)
│
├── gateway/             # Integrazione IB (connessione, richieste, callback)
│
├── extractors/          # Logica di estrazione per tipologia di strumento
│
├── transformers/        # Normalizzazione e validazione dati
│
├── loaders/             # Persistenza su CSV
│
├── utils/               # Utility trasversali (parsing, time, stop, path)
│
└── data/
    └── raw/             # Output CSV
```

### Ruolo dei layer

* **gateway**
  Incapsula la comunicazione con Interactive Brokers.
  Nessuna logica di business o persistenza.

* **extractors**
  Decidono *cosa* estrarre (es. ES front month) e restituiscono dati + metadati.

* **transformers**
  Normalizzano e validano i dati (timestamp, schema, coerenza).

* **loaders**
  Gestiscono esclusivamente la scrittura su file.

* **main.py**
  Compone i layer in un flusso eseguibile (CLI, scheduling, error handling).

---

## Modalità operative

### 1. Modalità default – ES Front Month

Se `--conid` non è specificato, il programma:

* risolve automaticamente il **front month ES**
* prova più exchange (CME, GLOBEX)
* estrae barre storiche del contratto attivo

### 2. Modalità generica – conId

Specificando `--conid`, il programma:

* lavora su un **Contract ID IB arbitrario**
* recupera metadati via `contractDetails`
* estrae barre storiche sullo strumento indicato

---

## Esecuzione

Eseguire dalla root del progetto:

```bash
python3 -m estrazione.main \
  --timeframe 15m \
  --duration 2w \
  --frequency 10m
```

Esempio modalità generica:

```bash
python3 -m estrazione.main \
  --timeframe 15m \
  --duration 2w \
  --frequency 10m \
  --conid 613031265 \
  --symbol NUKL
```

---

## Parametri principali CLI

* `--timeframe` : timeframe delle barre (es. `15m`, `1h`)
* `--duration`  : periodo storico (es. `5d`, `2w`)
* `--frequency` : frequenza di esecuzione (es. `10m`, `1h`)
* `--conid`     : Contract ID IB (modalità generica)
* `--symbol`    : etichetta simbolo CSV (opzionale)
* `--host`      : host IB (override settings)
* `--port`      : porta IB (override settings)
* `--log-level` : livello logging (`DEBUG`, `INFO`, …)

---

## Scheduling e resilienza

* Il programma gira in loop, con esecuzioni cadenzate da `--frequency`
* Ogni run utilizza un `client_id` variabile per evitare collisioni IB
* In caso di errore:

  * l’errore viene loggato
  * l’applicazione continua al run successivo
* `CTRL+C` interrompe in modo pulito:

  * stop degli eventi in corso
  * uscita ordinata dal programma

---

## Requisiti

* Python ≥ 3.10
* Interactive Brokers Gateway o TWS in esecuzione
* Libreria `ibapi`
* Ambiente virtuale consigliato

---

## Estensioni previste

L’architettura consente facilmente di:

* aggiungere nuovi extractor (altri future, azioni, FX)
* includere ulteriori metadati strumento (exchange, currency, conId)
* integrare test automatici
* collegare l’output a pipeline ETL o modelli quantitativi

---

## Stato del progetto

Il progetto è **operativo e stabile**.
Le funzionalità core (estrazione, validazione, CSV, ISIN) sono complete.

---

Se vuoi, nel prossimo passo posso:

* adattare il README a uno **standard aziendale**
* aggiungere un **diagramma di flusso**
* preparare una **documentazione utente “quick start”**
* oppure una **specifica tecnica per futuri sviluppi**

