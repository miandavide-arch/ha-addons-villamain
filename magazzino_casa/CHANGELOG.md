# Changelog

## 2.5.0
- Bollette: le prime 3 di ogni fornitore restano «da confermare» (dalla notifica con Giusta/Scarta o dai Conti → Energia); poi si registrano da sole. Confronto con la stessa bolletta dell'anno prima, con avviso se l'importo sale di oltre il 25%.
- Riepilogo mensile: l'ultimo giorno del mese alle 20:00 (opzione ora_riepilogo_mensile) con spese, avanzo, bollette, fotovoltaico e scadenze dei giorni successivi.
- Pubblica le scadenze di bollette, ricorrenti e garanzie per lo scadenzario di Famiglia.
- Copia di sicurezza del database ogni notte alle 03:30 in /share/backup_app_casa (ultime 14 copie).
- Database più veloce (indici, scritture più leggere) e pulizia del codice.

## 2.4.1
- Bollette inoltrate: le mail con la parola chiave nell'oggetto (es. inoltrate da un'altra casella) vengono lette come bollette e attribuite a chi le paga; se il testo non basta, legge il PDF allegato con l'assistente AI.

## 2.4.0
- Salute dell'impianto: fotovoltaico confrontato ogni sera con la previsione di Forecast.Solar, batteria che non si carica, pompa del pozzo che lavora di notte o si accende troppo spesso.
- Garanzie e manuali: oggetti di casa con scontrino e manuale (foto o PDF), avviso 60 giorni prima che scada la garanzia; dallo scontrino si possono aggiungere direttamente.
- Patrimonio nei Conti: saldi dagli estratti, mutui e prestiti, straordinari dell'anno, andamento mese per mese.
- Data di nascita e peso dei bimbi arrivano dall'app Famiglia.

## 2.3.0
- Terapie: promemoria a orari fissi con «Dato» e «Tra 15 min»; riavviso ogni 15 minuti per 3 volte, poi la dose resta «non confermata». «Dato» scrive nel diario.
- Scontrino: oltre alla spesa, propone il carico in magazzino riga per riga, con abbinamenti che vengono ricordati.
- Cene della settimana: la domenica sera 7 cene pensate su cosa c'è in casa e sul pranzo dell'asilo, con la lista di cosa comprare.
- «Sole in più»: avviso quando immetti in rete e la batteria è carica.
- Previsione del saldo a fine mese dall'ultimo estratto conto.
- Sensori nuovi: casa_giornata (riepilogo della giornata da far leggere ad Alexa), magazzino_terapie_oggi, conti_previsione_fine_mese.

## 2.2.1
- Farmacie di turno: mostrate tutte le farmacie dei comuni indicati (non solo quelle con turni in calendario).

## 2.2.0
- Nuovo magazzino Farmaci e pagina Salute.
- Scansione del bollino (codice AIC) o ricerca per nome nella banca dati AIFA: principio attivo, forma, ricetta e foglio illustrativo ufficiale scaricato in automatico (si apre alla pagina giusta).
- «Ho un sintomo»: cerca tra i farmaci validi in casa quelli che riportano il disturbo nel foglietto; segnali d'allarme con 112, guardia medica e antiveleni. Nessuna dose calcolata dall'app.
- Bambini con età e peso, diario di febbre e farmaci con grafico e «ultima dose».
- Farmacie di turno dei comuni vicini con distanza, telefono e strada.

## 2.1.0
- Conti di casa: spese e entrate (stipendi, straordinari, extra) per mese, categoria e persona.
- Import degli estratti conto Cassa Rurale e Nexi in PDF, di ogni persona in famiglia; addebito carta e giroconti contati una volta sola.
- Categorie automatiche che imparano dalle correzioni; foto di scontrini e fatture lette dall'AI.
- Bollette dalla mail, confronto con i kWh del contatore, costo dell'auto e risparmio del fotovoltaico.
- Budget per categoria, spese ricorrenti con avviso, saldo tra voi, elenco per il 730, resoconto il primo del mese.
- Allarme frigo e congelatore; frasi per Alexa «cosa scade?» e «cosa manca?».

## 2.0.0
- Nuova grafica "caldo e naturale", home con magazzini a tessere e fascia "Oggi".
- Magazzini personalizzabili (Frigo, Congelatore, Dispensa, Casa, Bagno, Gatti, Giardino).
- Previsione dei consumi e avviso "sta per finire".
- Promemoria ricorrenti con "Fatto" dalla notifica e scarico automatico del prodotto.
- Ricette anti-spreco con l'assistente AI di Home Assistant.
- Storico prezzi con grafico e badge "buon prezzo"; pagina Conti con spesa mensile.
- Sensori per dashboard ed Echo Show.

## 1.0.0
- Prima versione.
