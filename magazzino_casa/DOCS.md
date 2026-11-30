# Magazzino Casa

Magazzino dei prodotti di casa (alimentari, cura della casa, cura della persona) dentro Home Assistant:

- scorte con scorta minima, posizione in casa e scadenze per confezione;
- carico e scarico con lo scanner del codice a barre (nome e foto da Open Food / Beauty / Products Facts) o a mano;
- lista della spesa condivisa con Alexa (tramite l'integrazione **Alexa Devices**);
- avvisi sul telefono per scorta bassa, scadenze e offerte Keepa, con pulsanti per agire subito.

## 1. Installazione

1. Impostazioni → Componenti aggiuntivi → Negozio → ⋮ → **Repository** → aggiungi
   `https://github.com/miandavide-arch/ha-addons-villamain`
2. Installa **Magazzino Casa**, attiva **Mostra nella barra laterale** e avvialo.
3. Apri **Magazzino** dal menu laterale (anche dall'app Companion).

## 2. Lista della spesa con Alexa

1. Impostazioni → Dispositivi e servizi → **Aggiungi integrazione** → **Alexa Devices**, accedi con l'account Amazon degli Echo.
2. Cerca l'entità della lista spesa di Alexa (es. `todo.…_shopping_list`).
3. Nella **Configurazione** dell'add-on metti quell'entità in *Lista della spesa* e riavvia.

Come funziona:

- «Alexa, aggiungi il latte alla lista della spesa» → la voce compare nell'app;
- quando un prodotto scende alla scorta minima arriva la notifica **Aggiungi alla spesa**;
- quando una voce viene spuntata (app Alexa o Magazzino) arriva la domanda **quanti ne carico?** (1, 2 o *Altro numero*): la quantità entra in magazzino. Se spunti dall'app Magazzino la domanda compare direttamente lì, con la scadenza.

Per abbinare la voce di Alexa al prodotto compila **Nome nella lista spesa** (es. «latte», «detersivo»), cioè come lo dite ad Alexa.

## 3. Offerte Keepa (gratis)

1. Crea una Gmail dedicata, attiva la verifica in due passaggi e genera una **password per le app**.
2. Registrati su keepa.com con quella mail. Per ogni prodotto: apri la pagina Keepa (pulsante *Keepa* nella scheda del prodotto) e imposta il **prezzo desiderato** con notifica via email.
3. In Home Assistant aggiungi l'integrazione **IMAP**: server `imap.gmail.com`, porta 993, utente = la Gmail dedicata, password = password per le app, cartella `INBOX`.
   Nelle *Opzioni* dell'integrazione: ricerca `UnSeen UnDeleted`, **dimensione massima del messaggio 30000**, evento attivo.
4. Ogni mail di Keepa diventa una notifica «In offerta» con i pulsanti **Compra su Amazon** e **Vedi su Keepa**; il prezzo finisce nello storico del prodotto.

Perché un'offerta venga abbinata al prodotto giusto, nel prodotto inserisci il **link Amazon** (l'ASIN si ricava da solo).

## Opzioni

| Opzione | Significato |
|---|---|
| `notify_service` | servizio di notifica del telefono |
| `shopping_list_entity` | entità todo della lista spesa |
| `giorni_preavviso_scadenza` | giorni di anticipo per l'avviso scadenze |
| `ora_controllo_scadenze` | ora dell'avviso scadenze giornaliero |
| `keepa_mittente` | testo nel mittente delle mail Keepa |
| `dominio_amazon` | sito Amazon per i link |

I dati stanno in `/data/magazzino.db` (SQLite) e sono inclusi nei backup di Home Assistant.

## Scanner

Nell'app Companion la fotocamera dal vivo può non essere consentita: in quel caso usa **Fotografa il codice**, che apre la fotocamera del telefono e legge il codice dalla foto.
