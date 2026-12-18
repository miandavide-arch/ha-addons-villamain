# Magazzino Casa 🌿

I magazzini di casa dentro Home Assistant, dal telefono:

- **Magazzini** personalizzabili (Frigo, Congelatore, Dispensa, Casa, Bagno, Gatti, Giardino…), ognuno con icona e colore.
- **Scorte e scadenze** per confezione; quando usi un prodotto si toglie prima quello che scade prima.
- **Previsione**: l'app impara quanto consumate e avvisa *«sta per finire»* in tempo per ordinare.
- **Lista della spesa condivisa con Alexa** (integrazione *Alexa Devices*): spuntando un prodotto ti chiede quanti caricarne.
- **Offerte Amazon** dagli alert gratuiti di Keepa, con storico prezzi e badge *buon prezzo*.
- **Promemoria** ricorrenti (lettiera, lavatrice, filtro acqua, sale addolcitore…) con «Fatto» nella notifica; se collegati a un prodotto lo scaricano da soli.
- **Ricette anti-spreco** con l'assistente AI di Home Assistant (es. Google Gemini, gratis).
- **Conti**: quanto spendete per magazzino e per mese.
- **Sensori per dashboard ed Echo Show**: `sensor.magazzino_sotto_scorta`, `sensor.magazzino_in_esaurimento`, `sensor.magazzino_in_scadenza`, `sensor.magazzino_promemoria`, `sensor.magazzino_spesa_mese` (l'attributo `elenco` contiene i nomi).

## Conti di casa

- **Importa estratti**: Conti → ＋ Spesa → *Estratto conto o carta (PDF)*. Legge gli estratti Cassa Rurale FVG e Nexi; riconosce l'intestatario fra i nomi in *chi_paga*. Reimportare lo stesso PDF non crea doppioni.
- **Categorie**: assegnate in automatico; correggendone una, l'app la ricorda per le spese simili.
- **Bollette dalla mail**: con l'integrazione IMAP sulle caselle che ricevono le bollette, le mail dei fornitori in *fornitori_bollette* diventano spese (senza contarle due volte quando poi arrivano in banca).
- **Energia**: compila i sensori `sensore_*` per confronto bolletta/contatore, costo auto e risparmio del fotovoltaico.
- **Frigo e congelatore**: indica i sensori di potenza delle prese; avviso se non assorbono corrente per `minuti_allarme_frigo`.

## Salute e farmaci

Il magazzino **Farmaci** funziona come gli altri (confezioni, scadenze, scorta minima). In più:

- **Scansione del bollino**: il codice a barre che inizia con *A* è il codice AIC. L'app lo cerca nella banca dati pubblica AIFA, compila nome e principio attivo e scarica il foglio illustrativo ufficiale. Per i farmaci aggiunti a mano c'è «Cerca nella banca dati AIFA».
- **Ho un sintomo**: scegli per chi, descrivi il disturbo. L'app confronta il testo con la sezione «a cosa serve» dei foglietti dei farmaci validi che avete in casa e mostra quelli pertinenti, con il link al foglietto e la parte «come si usa». Con l'assistente AI di Home Assistant (opzione `ai_task_entity`) la ricerca è più precisa; senza, cerca per parole.
- **Non calcola dosi** e non sostituisce medico, pediatra o farmacista. Con segnali d'allarme (difficoltà a respirare, convulsioni, febbre alta in un neonato…) suggerisce di chiamare 112 o guardia medica 116117.
- **Bambini**: età e peso (aggiornalo ogni tanto), diario di febbre e farmaci dati, con l'ora dell'ultima dose dello stesso principio attivo.
- **Farmacie di turno**: indica in `comuni_farmacie` i comuni vicini come compaiono negli indirizzi di torrinomedica.it (es. `sesto-san-giovanni`). Ordina per distanza dalla posizione di casa di Home Assistant. Prima di partire telefona: i turni possono cambiare.

## Terapie

In Salute → Terapie imposti farmaco, quantità, ogni quante ore e per quanti giorni (da ricetta o foglietto: l'app non calcola nulla). All'ora giusta arriva una notifica con «Dato» e «Tra 15 min»; senza risposta riavvisa ogni 15 minuti per 3 volte, poi la dose resta «non confermata». «Dato» la scrive nel diario.

## Scontrino, cene della settimana, energia, previsione

- **Scontrino**: dalla foto l'assistente AI legge anche le righe; l'app propone a quale prodotto abbinarle e ricorda le scelte.
- **Cene della settimana**: la domenica all'ora `ora_menu_settimana` arrivano 7 cene pensate su cosa c'è in casa e sul pranzo dell'asilo (sensore `sensor.asilo_menu_settimana` dell'app Famiglia).
- **Sole in più**: con `sensore_potenza_rete` (W, positivo quando immetti) e `sensore_batteria` (%) arriva un avviso al giorno quando conviene accendere gli elettrodomestici.
- **Previsione di fine mese**: parte dal saldo dell'ultimo estratto Cassa Rurale importato.
- **Riepilogo della giornata**: `sensor.casa_giornata`, attributo `frase`, da far leggere ad Alexa.

## Impianto, garanzie, patrimonio

- **Impianto**: `fv_confronto` accetta coppie `contatore>previsione` (es. il contatore totale dell'inverter e `sensor.energy_production_today` di Forecast.Solar). Il controllo gira alle 21; quello della pompa alle 5.
- **Garanzie e manuali**: dalla Home. Durata predefinita 24 mesi (garanzia legale), modificabile.
- **Patrimonio**: Conti → Patrimonio. I saldi vengono dagli estratti Cassa Rurale importati, mutui e prestiti si aggiornano a mano.

## Installazione

1. Impostazioni → App → Installa app → ⋮ → **Repository** → `https://github.com/miandavide-arch/ha-addons-villamain`
2. Installa **Magazzino Casa**, attiva **Mostra nella barra laterale** e avvia.

## Lista della spesa con Alexa

1. Impostazioni → Dispositivi e servizi → Aggiungi integrazione → **Alexa Devices** (account Amazon degli Echo).
2. Nella Configurazione dell'app metti l'entità della lista spesa di Alexa in *Lista della spesa* e riavvia.
3. Nei prodotti compila **Come lo dite ad Alexa** (es. «latte», «crocchette») per abbinare le voci.

## Ricette (Google Gemini, gratis)

1. Crea una chiave gratuita su aistudio.google.com (*Get API key*).
2. Impostazioni → Dispositivi e servizi → Aggiungi integrazione → **Google Generative AI**, incolla la chiave.
3. Impostazioni → Assistenti vocali / AI: imposta Gemini come **attività AI predefinita** (oppure scrivi l'entità `ai_task.…` nell'opzione *Assistente AI per le ricette*).

## Offerte Keepa (gratis)

1. Gmail dedicata con verifica in due passaggi e **password per le app**.
2. Su keepa.com (registrato con quella mail) imposta per ogni prodotto il prezzo desiderato con notifica email (pulsante *Imposta alert su Keepa* nella scheda prodotto).
3. Integrazione **IMAP**: `imap.gmail.com`, porta 993, cartella `INBOX`; nelle opzioni: dimensione massima messaggio 30000, evento attivo.
4. Nel prodotto inserisci il **link Amazon**: le offerte vengono abbinate da sole.

## Opzioni

| Opzione | Significato |
|---|---|
| `notify_service` | servizio di notifica del telefono |
| `shopping_list_entity` | entità todo della lista spesa |
| `giorni_preavviso_scadenza` | anticipo avviso scadenze |
| `giorni_anticipo_esaurimento` | avviso «sta per finire» quando mancano questi giorni |
| `ora_avvisi` | ora di scadenze e promemoria |
| `ora_ricette` | ora delle idee ricette (solo se qualcosa scade) |
| `ai_task_entity` | assistente AI (vuoto = predefinito) |
| `persone`, `attrezzature` | usati per le ricette |
| `keepa_mittente`, `dominio_amazon` | offerte Amazon |

I dati stanno in `/data/magazzino.db` (SQLite) e sono inclusi nei backup di Home Assistant.

## Scanner

Se nell'app Companion la fotocamera dal vivo non è consentita, usa **Fotografa**: legge il codice da una foto.
