# Avvisi surf gratuiti

Un piccolo controllo automatico che ogni giorno cerca nelle prossime 48 ore una finestra con onde e vento entro le soglie impostate. Se ne trova una, invia una notifica push al telefono tramite ntfy.

## Cosa serve

- Un account GitHub e questo progetto in un repository GitHub.
- L'app **ntfy** sul telefono (Android/iPhone) oppure la pagina web ntfy.
- Una coordinata (latitudine/longitudine) vicina allo spot.

Open-Meteo è gratuito per uso personale non commerciale. GitHub Actions è gratuito per repository pubblici con runner standard. Il workflow controlla una volta al giorno; GitHub può ritardare i controlli pianificati.

## Attivazione

1. Crea un topic ntfy lungo e difficile da indovinare, per esempio una combinazione casuale di parole e numeri. I topic del server pubblico ntfy sono pubblici: chi conosce il nome può iscriversi e vedere i messaggi. Non usare dati personali nel nome.
2. Installa ntfy sul telefono e iscriviti a quel topic.
3. Pubblica questi file in un repository GitHub e abilita **Settings → Actions → General → Allow all actions and reusable workflows** se richiesto.
4. In **Settings → Secrets and variables → Actions → New repository secret**, aggiungi:
   - `SURF_LATITUDE` e `SURF_LONGITUDE` per lo spot;
   - `NTFY_TOPIC` per il topic scelto.
5. Facoltativamente, in **Variables** aggiungi le soglie. Valori iniziali: `MIN_WAVE_HEIGHT_M=0.7`, `MAX_WAVE_HEIGHT_M=2.5`, `MIN_WAVE_PERIOD_S=8`, `MAX_WIND_KMH=20`.
6. Da **Actions → Surf alert → Run workflow** puoi fare un controllo manuale. Poi il controllo partirà ogni giorno alle 06:17 UTC.

Per uso senza pubblicare il codice, un repository privato può usare i minuti gratuiti inclusi nel piano GitHub; verifica il residuo disponibile nelle impostazioni di fatturazione. Non aggiungere mai il topic o altri segreti direttamente nel codice.

## Limiti

La valutazione usa altezza e periodo onda marini e velocità del vento alla coordinata indicata; non considera direzione del vento/onda, marea, fondale o esposizione dello spot. È un avviso orientativo, non una previsione surf specializzata. Le soglie vanno adattate allo spot. Non invia WhatsApp o email: le notifiche push ntfy sono la strada gratuita più semplice.

## Uso locale (facoltativo)

Installa Python e le dipendenze (`pip install -r requirements.txt`), imposta le stesse variabili d'ambiente usate sopra e lancia `python surf-alert.py`.
