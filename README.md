
### Ruolo dei layer

- **gateway**  
  Incapsula la comunicazione con Interactive Brokers.  
  Nessuna logica di business o persistenza.

- **extractors**  
  Decidono *cosa* estrarre (es. ES front month) e restituiscono dati + metadati.

- **transformers**  
  Normalizzano e validano i dati (timestamp, schema, coerenza).

- **loaders**  
  Gestiscono esclusivamente la scrittura su file.

- **main.py**  
  Compone i layer in un flusso eseguibile (CLI, scheduling, error handling).

---

## Modalità operative

### 1. Modalità default – ES Front Month

Se `--conid` non è specificato, il programma:

- risolve automaticamente il **front month ES**
- prova più exchange (CME, GLOBEX)
- estrae barre storiche del contratto attivo

### 2. Modalità generica – conId

Specificando `--conid`, il programma:

- lavora su un **Contract ID IB arbitrario**
- recupera metadati via `contractDetails`
- estrae barre storiche sullo strumento indicato

---

## Esecuzione

Eseguire dalla root del progetto:

```bash
python3 -m estrazione.main \
  --timeframe 15m \
  --duration 2w \
  --frequency 10m
