"""Ulanzi Pages: keeps the clock's page list in sync with Home Assistant.

The clock owns display and rotation. This process renders each page's template
through HA's WebSocket API and pushes the text with the ESPHome actions
esphome.<device>_set_page / set_icon / clear / show.
"""
import asyncio
import io
import json
import logging
import os
import re
import uuid
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web
from PIL import Image

log = logging.getLogger("ulanzi")

DATA = Path(os.environ.get("DATA_DIR", "/data"))
HA_URL = os.environ.get("HA_URL")  # development only, e.g. http://homeassistant.local:8123
TOKEN = os.environ.get("HA_TOKEN") or os.environ.get("SUPERVISOR_TOKEN", "")
WS_URL = f"{HA_URL.rstrip('/')}/api/websocket".replace("http", "ws", 1) if HA_URL else "ws://supervisor/core/websocket"
ICON_URL = "https://developer.lametric.com/content/apps/icon_thumbs/{}"
INGRESS_IP = "172.30.32.2"
MAX_PAGES = 16  # matches MAX_PAGES in firmware/pages.h


def device_name() -> str:
    try:
        name = json.loads((DATA / "options.json").read_text())["device"]
    except (OSError, KeyError, ValueError):
        name = os.environ.get("DEVICE", "ulanzi")
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise SystemExit(f"device '{name}' must be the ESPHome name with only a-z, 0-9 and _")
    return name


def icon_hex(data: bytes) -> str:
    """Any image (first frame if animated) -> 8x8 RGB on black, as 384 hex chars."""
    img = Image.open(io.BytesIO(data))
    img.seek(0)
    img = img.convert("RGBA").resize((8, 8), Image.NEAREST)
    black = Image.new("RGBA", (8, 8), (0, 0, 0, 255))
    return Image.alpha_composite(black, img).convert("RGB").tobytes().hex()


def clean_pages(raw) -> list[dict]:
    """Validate what the browser sent. Raises ValueError with a message for the user."""
    if not isinstance(raw, list) or not all(isinstance(p, dict) for p in raw):
        raise ValueError("expected a list of pages")
    if len(raw) > MAX_PAGES:
        raise ValueError(f"at most {MAX_PAGES} pages")
    pages = []
    for p in raw:
        icon = str(p.get("icon") or "").strip()
        color = str(p.get("color") or "#ffffff").lower()
        if icon and not re.fullmatch(r"[0-9]{1,8}", icon):
            raise ValueError("icon must be a LaMetric icon number")
        if not re.fullmatch(r"#[0-9a-f]{6}", color):
            raise ValueError("colour must look like #rrggbb")
        try:
            seconds = max(1, min(600, int(p.get("seconds") or 5)))
        except (TypeError, ValueError):
            raise ValueError("seconds must be a number") from None
        pages.append({
            "id": re.sub(r"[^a-z0-9]", "", str(p.get("id") or ""))[:16] or uuid.uuid4().hex[:8],
            "template": str(p.get("template") or "")[:2000],
            "icon": icon,
            "color": color,
            "seconds": seconds,
        })
    if len({p["id"] for p in pages}) != len(pages):
        raise ValueError("duplicate page id")
    return pages


class Hub:
    def __init__(self, device: str):
        self.device = device
        self.file = DATA / "pages.json"
        self.pages: list[dict] = json.loads(self.file.read_text()) if self.file.exists() else []
        self.status: dict[str, dict] = {}  # page id -> {"value": ...} or {"error": ...}
        self.subs: dict[int, dict] = {}  # render_template subscription id -> page
        self.pending: dict[int, asyncio.Future] = {}
        self.ws = None
        self.session: ClientSession | None = None
        self.msg_id = 0
        self.lock = asyncio.Lock()

    async def send(self, **msg) -> int:
        self.msg_id += 1
        await self.ws.send_json({"id": self.msg_id, **msg})
        return self.msg_id

    async def call(self, action: str, **data):
        await self.send(type="call_service", domain="esphome", service=f"{self.device}_{action}", service_data=data)

    async def push(self, page: dict, text: str):
        await self.call("set_page", id=page["id"], message=text, icon=page["icon"],
                        color=page["color"], seconds=page["seconds"])

    async def icon(self, icon_id: str) -> str:
        f = DATA / "icons" / f"{icon_id}.hex"
        if not f.exists():
            async with self.session.get(ICON_URL.format(icon_id), raise_for_status=True) as r:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(icon_hex(await r.read()))
        return f.read_text()

    async def resync(self):
        # ponytail: every edit re-sends everything; fine at 16 pages, diff if it ever flickers.
        async with self.lock:
            for sub in self.subs:
                await self.send(type="unsubscribe_events", subscription=sub)
            self.subs.clear()
            self.status.clear()
            await self.call("clear")
            for icon_id in {p["icon"] for p in self.pages if p["icon"]}:
                try:
                    await self.call("set_icon", id=icon_id, hex=await self.icon(icon_id))
                except Exception as e:  # bad id or no internet: page still shows, without icon
                    log.warning("icon %s: %s", icon_id, e)
            for p in self.pages:
                await self.push(p, "")  # fixes the order; template results arrive in any order
                self.subs[await self.send(type="render_template", template=p["template"], report_errors=True)] = p

    async def on_message(self, m: dict):
        page = self.subs.get(m.get("id"))
        if m["type"] == "event" and page:
            ev = m["event"]
            if "error" in ev:
                self.status[page["id"]] = {"error": ev["error"]}
            else:
                text = str(ev.get("result", "")).strip()
                self.status[page["id"]] = {"value": text}
                await self.push(page, text)
        elif m["type"] == "event":  # the clock asked for its pages (it rebooted)
            await self.resync()
        elif m["type"] == "result":
            fut = self.pending.pop(m["id"], None)
            if fut:
                fut.set_result(m.get("result"))
            elif not m["success"] and page:
                self.status[page["id"]] = {"error": m["error"]["message"]}
            elif not m["success"]:
                log.warning("HA: %s", m["error"]["message"])

    async def run(self):
        while True:
            try:
                async with self.session.ws_connect(WS_URL, heartbeat=30, max_msg_size=0) as ws:
                    await ws.receive_json()
                    await ws.send_json({"type": "auth", "access_token": TOKEN})
                    if (await ws.receive_json())["type"] != "auth_ok":
                        raise RuntimeError("Home Assistant rejected the token")
                    self.ws = ws
                    log.info("connected to Home Assistant, device '%s'", self.device)
                    await self.send(type="subscribe_events", event_type=f"esphome.{self.device}_sync_request")
                    await self.resync()
                    async for m in ws:
                        if m.type == WSMsgType.TEXT:
                            await self.on_message(json.loads(m.data))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Home Assistant connection lost: %s", e)
            finally:
                self.ws = None
                self.subs.clear()
            await asyncio.sleep(10)

    async def ask(self, **msg):
        fut = asyncio.get_running_loop().create_future()
        self.pending[await self.send(**msg)] = fut
        return await asyncio.wait_for(fut, 10)


def view(hub: Hub) -> web.Response:
    return web.json_response({
        "device": hub.device,
        "connected": hub.ws is not None,
        "max_pages": MAX_PAGES,
        "pages": [{**p, **hub.status.get(p["id"], {})} for p in hub.pages],
    })


def need_ha(hub: Hub):
    if hub.ws is None:
        raise web.HTTPServiceUnavailable(text="not connected to Home Assistant")


async def get_pages(request):
    return view(request.app["hub"])


async def put_pages(request):
    hub = request.app["hub"]
    try:
        hub.pages = clean_pages(await request.json())
    except ValueError as e:
        raise web.HTTPBadRequest(text=str(e))
    hub.file.write_text(json.dumps(hub.pages, indent=1))
    if hub.ws is not None:
        await hub.resync()
    return view(hub)


async def show_page(request):
    hub = request.app["hub"]
    need_ha(hub)
    await hub.call("show", id=request.match_info["id"])
    return web.Response()


async def get_entities(request):
    hub = request.app["hub"]
    need_ha(hub)
    states = await hub.ask(type="get_states")
    return web.json_response(sorted(
        ({"id": s["entity_id"], "name": s["attributes"].get("friendly_name", "")} for s in states),
        key=lambda e: e["id"]))


@web.middleware
async def ingress_only(request, handler):
    if not HA_URL and request.remote != INGRESS_IP:
        raise web.HTTPForbidden()
    return await handler(request)


async def hub_ctx(app):
    hub = app["hub"]
    hub.session = ClientSession()
    task = asyncio.create_task(hub.run())
    yield
    task.cancel()
    await hub.session.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = web.Application(middlewares=[ingress_only])
    app["hub"] = Hub(device_name())
    app.cleanup_ctx.append(hub_ctx)
    index = Path(__file__).with_name("index.html")
    app.add_routes([
        web.get("/", lambda r: web.FileResponse(index)),
        web.get("/api/pages", get_pages),
        web.put("/api/pages", put_pages),
        web.post("/api/pages/{id}/show", show_page),
        web.get("/api/entities", get_entities),
    ])
    web.run_app(app, host="127.0.0.1" if HA_URL else "0.0.0.0", port=8099, print=None, access_log=None)


if __name__ == "__main__":
    main()
