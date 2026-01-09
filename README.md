# Estrazione Pro (gateway)

Progetto ETL minimale e professionale per estrazione dati tramite gateway.

## Setup
1. Crea venv e installa dipendenze:
   - pip install -r requirements.txt
2. Crea .env a partire da .env.example e compila i valori.
3. Esegui:
   - python -m estrazione.main

## Note
I dettagli del gateway (auth, path, parametri, payload, paginazione) sono centralizzati in:
- src/estrazione/gateway/client.py
- src/estrazione/gateway/auth.py
- src/estrazione/extractors/gateway_extractor.py
