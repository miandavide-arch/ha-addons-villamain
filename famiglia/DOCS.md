# Famiglia 🧸

- **Asilo**: menu a rotazione (caricato da PDF con l'assistente AI o scritto a mano), variazioni del singolo giorno, chiusure e avvisi («portare il cambio») ricordati la sera prima.
- **Alexa**: i sensori `sensor.asilo_menu_oggi` e `sensor.asilo_menu_domani` hanno l'attributo `frase`, letto dagli Echo tramite una routine (vedi sotto).
- **Babysitter**: tariffa per ciascuna, inserimento veloce («oggi Anna 3h30», «ieri 15-18:30»), calendario, pagamento con invio della spesa ai Conti di casa, riepilogo mensile da stampare o salvare in PDF.
- **Scadenze di famiglia**: documenti, salute, auto e casa, con avvisi e rinnovo automatico.
- **Calendario**: con l'opzione `calendario` (es. Google Calendar in Home Assistant) turni, chiusure, avvisi e scadenze finiscono anche lì.

## Alexa («cosa mangiano oggi all'asilo?»)

Per ogni Echo: un interruttore virtuale esposto ad Alexa con Matter Hub, una routine Alexa con la frase che lo accende e un'automazione di Home Assistant che fa dire all'Echo l'attributo `frase` del sensore e spegne l'interruttore.

## Installazione

Impostazioni → App → Installa app → ⋮ → Repository → `https://github.com/miandavide-arch/ha-addons-villamain`, poi installa **Famiglia**.
