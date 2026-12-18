"""Client Home Assistant per l'add-on: REST via Supervisor e WebSocket per eventi e liste todo."""
import asyncio
import json
import logging
import os

import aiohttp

log = logging.getLogger("magazzino.ha")

TOKEN = os.environ.get("SUPERVISOR_TOKEN")
REST_URL = "http://supervisor/core/api"
WS_URL = "ws://supervisor/core/websocket"
SUPERVISOR_URL = "http://supervisor"


class HAError(Exception):
    pass


class HAClient:
    def __init__(self):
        self.enabled = bool(TOKEN)
        self.session: aiohttp.ClientSession | None = None
        self.connesso = False
        self.todo_entity: str | None = None
        self.todo_items: list[dict] | None = None
        self.on_todo = None
        self._handlers: dict[str, callable] = {}
        self._id = 0
        self._task = None
        self._ws = None
        self._pending: dict[int, asyncio.Future] = {}

    def on_event(self, event_type, handler):
        self._handlers[event_type] = handler

    async def start(self):
        headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
        self.session = aiohttp.ClientSession(headers=headers)
        if self.enabled:
            self._task = asyncio.create_task(self._ws_loop())
        else:
            log.warning("SUPERVISOR_TOKEN assente: integrazione con Home Assistant disattivata (modalità sviluppo)")

    async def stop(self):
        if self._task:
            self._task.cancel()
        if self.session:
            await self.session.close()

    # --- REST ----------------------------------------------------------
    async def call_service(self, domain, service, data, return_response=False):
        if not self.enabled:
            log.info("[dev] %s.%s %s", domain, service, data)
            return None
        url = f"{REST_URL}/services/{domain}/{service}"
        if return_response:
            url += "?return_response"
        async with self.session.post(url, json=data, timeout=aiohttp.ClientTimeout(total=90 if return_response else 20)) as r:
            testo = await r.text()
            if r.status >= 400:
                raise HAError(f"{domain}.{service}: HTTP {r.status} {testo[:300]}")
            return json.loads(testo) if testo else None

    async def set_state(self, entity_id, state, attributes):
        if not self.enabled:
            return
        async with self.session.post(f"{REST_URL}/states/{entity_id}", json={"state": state, "attributes": attributes},
                                     timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status >= 400:
                raise HAError(f"Stato {entity_id}: HTTP {r.status}")

    async def get_states(self, prefix=None):
        if not self.enabled:
            return []
        async with self.session.get(f"{REST_URL}/states", timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status >= 400:
                return []
            stati = await r.json()
        return [s for s in stati if not prefix or s["entity_id"].startswith(prefix)]

    async def notify(self, service, title, message, data=None):
        domain, _, name = service.partition(".")
        payload = {"title": title, "message": message}
        if data:
            payload["data"] = data
        try:
            await self.call_service(domain, name, payload)
        except Exception as e:  # le notifiche non devono mai bloccare il resto
            log.error("Notifica non inviata: %s", e)

    async def supervisor_get(self, path):
        if not self.enabled:
            return None
        try:
            async with self.session.get(SUPERVISOR_URL + path, timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status >= 400:
                    return None
                return (await r.json()).get("data")
        except Exception as e:
            log.warning("Supervisor %s: %s", path, e)
            return None

    async def todo_get_items(self):
        if not self.enabled or not self.todo_entity:
            return []
        res = await self.call_service("todo", "get_items", {"entity_id": self.todo_entity}, return_response=True)
        try:
            return res["service_response"][self.todo_entity]["items"]
        except (KeyError, TypeError):
            return []

    async def fire_event(self, event_type, data):
        if not self.enabled:
            log.info("[dev] evento %s %s", event_type, data)
            return
        async with self.session.post(f"{REST_URL}/events/{event_type}", json=data, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status >= 400:
                raise HAError(f"Evento {event_type}: HTTP {r.status}")

    async def get_state(self, entity_id):
        if not self.enabled:
            return None
        async with self.session.get(f"{REST_URL}/states/{entity_id}", timeout=aiohttp.ClientTimeout(total=10)) as r:
            return await r.json() if r.status == 200 else None

    async def ws_request(self, msg, timeout=30):
        """Richiesta WebSocket con risposta (es. statistiche a lungo termine)."""
        if not self._ws or not self.connesso:
            raise HAError("Home Assistant non collegato")
        i = self._next()
        fut = asyncio.get_running_loop().create_future()
        self._pending[i] = fut
        await self._ws.send_json({**msg, "id": i})
        return await asyncio.wait_for(fut, timeout)

    async def variazione(self, entity_id, inizio, fine, periodo="month"):
        """Variazione di un contatore cumulativo (kWh) per periodo, dalle statistiche a lungo termine."""
        res = await self.ws_request({"type": "recorder/statistics_during_period", "start_time": inizio, "end_time": fine,
                                     "statistic_ids": [entity_id], "period": periodo, "types": ["change"]})
        return [{"inizio": x.get("start"), "valore": x.get("change") or 0} for x in (res or {}).get(entity_id, [])]

    # --- WebSocket -----------------------------------------------------
    def _next(self):
        self._id += 1
        return self._id

    async def _ws_loop(self):
        attesa = 5
        while True:
            try:
                async with self.session.ws_connect(WS_URL, heartbeat=30, max_msg_size=0) as ws:
                    await ws.receive_json()  # auth_required
                    await ws.send_json({"type": "auth", "access_token": TOKEN})
                    risposta = await ws.receive_json()
                    if risposta.get("type") != "auth_ok":
                        raise HAError(f"Autenticazione WebSocket fallita: {risposta}")
                    self._id = 0
                    abbonamenti = {}
                    for event_type in self._handlers:
                        i = self._next()
                        abbonamenti[i] = ("event", event_type)
                        await ws.send_json({"id": i, "type": "subscribe_events", "event_type": event_type})
                    if self.todo_entity:
                        i = self._next()
                        abbonamenti[i] = ("todo", self.todo_entity)
                        await ws.send_json({"id": i, "type": "todo/item/subscribe", "entity_id": self.todo_entity})
                    self._ws = ws
                    self.connesso = True
                    attesa = 5
                    log.info("Connesso a Home Assistant (lista spesa: %s)", self.todo_entity)
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            dati = json.loads(msg.data)
                            for d in dati if isinstance(dati, list) else [dati]:
                                await self._dispatch(d, abbonamenti)
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("WebSocket Home Assistant: %s (riprovo tra %ss)", e, attesa)
            self.connesso = False
            self._ws = None
            for f in self._pending.values():
                if not f.done():
                    f.set_exception(HAError("connessione chiusa"))
            self._pending.clear()
            await asyncio.sleep(attesa)
            attesa = min(attesa * 2, 300)

    async def _dispatch(self, d, abbonamenti):
        if d.get("type") == "result" and d.get("id") in self._pending:
            f = self._pending.pop(d["id"])
            if not f.done():
                if d.get("success"):
                    f.set_result(d.get("result"))
                else:
                    f.set_exception(HAError(str(d.get("error"))))
            return
        if d.get("type") == "result":
            if not d.get("success"):
                log.error("Richiesta WebSocket %s rifiutata: %s", abbonamenti.get(d.get("id")), d.get("error"))
            return
        if d.get("type") != "event":
            return
        tipo, nome = abbonamenti.get(d.get("id"), (None, None))
        evento = d.get("event") or {}
        try:
            if tipo == "event":
                await self._handlers[nome](evento.get("data") or {})
            elif tipo == "todo":
                self.todo_items = evento.get("items") or []
                if self.on_todo:
                    await self.on_todo(self.todo_items)
        except Exception:
            log.exception("Errore nella gestione dell'evento %s", nome)
