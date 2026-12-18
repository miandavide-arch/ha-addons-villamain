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
