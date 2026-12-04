"""Ulanzi Pages: keeps the clock's page list in sync with Home Assistant.

The clock owns display and rotation. This process renders each page's templates
through HA's WebSocket API and pushes the result with the ESPHome actions
esphome.<device>_set_page / set_icon / indicator / clear / show / notify.
"""
import asyncio
import io
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

from aiohttp import ClientSession, WSMsgType, web
from PIL import Image, ImageSequence

import energy
from icons import BUILTIN

log = logging.getLogger("ulanzi")

HERE = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", "/data"))
HA_URL = os.environ.get("HA_URL")  # development only, e.g. http://homeassistant.local:8123
TOKEN = os.environ.get("HA_TOKEN") or os.environ.get("SUPERVISOR_TOKEN", "")
WS_URL = f"{HA_URL.rstrip('/')}/api/websocket".replace("http", "ws", 1) if HA_URL else "ws://supervisor/core/websocket"
ICON_URL = "https://developer.lametric.com/content/apps/icon_thumbs/{}"
INGRESS_IP = "172.30.32.2"
FONT = json.loads((HERE / "font.json").read_text())  # the clock's font, for pictures drawn here
MAX_PAGES = 16  # matches MAX_PAGES in firmware/pages.h
KINDS = ("", "energy_now", "energy_ahead")  # pages drawn here as a picture instead of text
MAX_ICON_FRAMES = 24  # per animated icon; the clock holds 200 frames in all
FRAME_HEX = 8 * 8 * 3 * 2
FRAMES_PER_CALL = 4  # keeps each action call small
GRAPH_REFRESH = 300  # seconds
SEP = "\x1f"  # joins a page's templates so one subscription renders them together
EFFECTS = ("", "rainbow", "blink", "fade")
OVERLAYS = ("", "snow", "rain", "drizzle", "storm", "thunder", "frost")
FX = ("", "plasma", "waves", "checker", "matrix", "stars", "ripple", "radar")  # animated backgrounds
# The clock's own settings: key -> entity domain. The entity is <domain>.<device>_<key>.
SETTINGS = {
    "display": "switch", "brightness": "number", "auto_brightness": "switch", "scroll_speed": "number",
    "volume": "number", "week_starts_monday": "switch",
    "show_clock": "switch", "clock_face": "select", "clock_format": "text", "colon_blink": "switch",
    "weekday_bar": "switch",
    "show_date": "switch", "date_format": "text", "show_temperature": "switch", "show_humidity": "switch",
    "show_battery": "switch",
    "transition": "select", "overlay": "select", "connection_lights": "switch",
    "night_mode": "switch", "night_start": "time", "night_end": "time", "night_brightness": "number",
    "night_clock_only": "switch",
}
BUTTONS = ("next_page", "previous_page", "dismiss_message", "restart")
FALSY = ("", "false", "off", "0", "no", "none", "unknown", "unavailable")
COLOR = re.compile(r"#[0-9a-f]{6}")
ICON_ID = re.compile(r"b:[a-z]+|[0-9]{1,8}")


def device_name() -> str:
    try:
        name = json.loads((DATA / "options.json").read_text())["device"]
    except (OSError, KeyError, ValueError):
        name = os.environ.get("DEVICE", "ulanzi")
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise SystemExit(f"device '{name}' must be the ESPHome name with only a-z, 0-9 and _")
    return name


def is_template(s: str) -> bool:
    return "{{" in s or "{%" in s


def icon_frames(data: bytes) -> tuple[str, int]:
    """Any image -> (8x8 RGB frames on black as hex, milliseconds per frame; 0 for a still)."""
    img = Image.open(io.BytesIO(data))
    black = Image.new("RGBA", (8, 8), (0, 0, 0, 255))
    frames = []
    for frame in ImageSequence.Iterator(img):
        small = frame.convert("RGBA").resize((8, 8), Image.NEAREST)
        frames.append(Image.alpha_composite(black, small).convert("RGB").tobytes().hex())
        if len(frames) == MAX_ICON_FRAMES:
            break
    ms = max(50, int(img.info.get("duration") or 100)) if len(frames) > 1 else 0
    return "".join(frames), ms


def graph_heights(points: list[tuple[float, float]], start: float, end: float, cols: int) -> str:
    """Time series -> one digit 0..8 per column: the bar heights the clock draws. 0 = no data yet."""
    sums, counts = [0.0] * cols, [0] * cols
    for ts, value in points:
        col = min(cols - 1, max(0, int((ts - start) / (end - start) * cols)))
        sums[col] += value
        counts[col] += 1
    values, last = [], None
    for s, c in zip(sums, counts):
        last = s / c if c else last  # a quiet sensor keeps its last value
        values.append(last)
    known = [v for v in values if v is not None]
    if not known:
        return ""
    lo, hi = min(known), max(known)
    return "".join("0" if v is None else str(4 if hi == lo else 1 + round((v - lo) / (hi - lo) * 7)) for v in values)


def bars_to_graph(values: list[float], cols: int) -> str:
    """A few values -> wide bars with 1 px gaps, as the column heights the clock draws.

    Lowest value is 1 px, highest 8. More values than fit: the last ones are kept.
    """
    values = values[-((cols + 1) // 2):]
    if not values:
        return ""
    lo, hi = min(values), max(values)
    width = max(1, (cols - (len(values) - 1)) // len(values))
    heights = [str(4 if hi == lo else 1 + round((v - lo) / (hi - lo) * 7)) for v in values]
    return "0".join(h * width for h in heights)


def parse_numbers(s: str, limit: int = 32) -> list[float]:
    """'1.5, 2, x 3' or '[1.5, 2, 3]' -> the numbers in it."""
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?(?:[eE]-?\d+)?", s)][:limit]


def parse_bar(s: str) -> int:
    try:
        return max(0, min(100, round(float(s))))
    except ValueError:
        return -1


def clean_config(raw) -> dict:
    """Validate what the browser sent. Raises ValueError with a message for the user."""
    if not isinstance(raw, dict):
        raise ValueError("expected an object")
    raw_pages, raw_inds = raw.get("pages", []), raw.get("indicators", [])
    if not isinstance(raw_pages, list) or not all(isinstance(p, dict) for p in raw_pages):
        raise ValueError("expected a list of pages")
    if len(raw_pages) > MAX_PAGES:
        raise ValueError(f"at most {MAX_PAGES} pages")

    def color(v):
        v = str(v or "#ffffff").lower()
        if not COLOR.fullmatch(v):
            raise ValueError("colour must look like #rrggbb")
        return v

    def optional_color(v):
        return color(v) if v else ""

    def text(v, limit=2000):
        return str(v or "")[:limit]

    def number(v, lo, hi, default, what):
        try:
            return max(lo, min(hi, int(v or default)))
        except (TypeError, ValueError):
            raise ValueError(f"{what} must be a number") from None

    pages = []
    for p in raw_pages:
        icon = text(p.get("icon")).strip()
        if icon and not is_template(icon) and not ICON_ID.fullmatch(icon):
            raise ValueError("icon must be a built-in icon, a LaMetric icon number or a template")
        effect, overlay, fx = text(p.get("effect")), text(p.get("overlay")), text(p.get("fx"))
        scroll, align = text(p.get("scroll")), text(p.get("align")) or "c"
        if effect not in EFFECTS or overlay not in OVERLAYS or fx not in FX or scroll not in ("", "loop", "bounce") \
                or align not in ("l", "c", "r"):
            raise ValueError("unknown effect, overlay, background, scroll or alignment")
        graph_entity = text(p.get("graph_entity"), 200).strip()
        if graph_entity and not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", graph_entity):
            raise ValueError("graph entity must look like sensor.name")
        kind = text(p.get("kind"))
        if kind not in KINDS:
            raise ValueError("unknown kind of page")
        pages.append({
            "kind": kind,
            "id": re.sub(r"[^a-z0-9]", "", text(p.get("id")))[:16] or uuid.uuid4().hex[:8],
            "enabled": p.get("enabled", True) is not False,
            "template": text(p.get("template")),
            "icon": icon,
            "color": color(p.get("color")),
            "color_template": text(p.get("color_template")),
            "seconds": number(p.get("seconds"), 1, 600, 5, "seconds"),
            "bar": text(p.get("bar")),
            "effect": effect,
            "graph_entity": graph_entity,
            "graph_hours": number(p.get("graph_hours"), 1, 168, 24, "graph hours"),
            "graph_line": p.get("graph_line") is True,
            "overlay": overlay,
            "fx": fx,
            "scroll": scroll,
            "align": align,
            "uppercase": p.get("uppercase") is True,
            "bars": text(p.get("bars")),                        # template giving numbers for a bar chart
            "color2": optional_color(p.get("color2")),          # gradient towards this colour
            "background": optional_color(p.get("background")),
            "push_icon": p.get("push_icon") is True,
            "draw": text(p.get("draw")),
        })
    if len({p["id"] for p in pages}) != len(pages):
        raise ValueError("duplicate page id")

    indicators = []
    for i in range(3):
        ind = raw_inds[i] if isinstance(raw_inds, list) and i < len(raw_inds) and isinstance(raw_inds[i], dict) else {}
        indicators.append({"template": text(ind.get("template")), "color": color(ind.get("color") or "#ff0000"),
                           "blink": ind.get("blink") is True, "fade": ind.get("fade") is True})
    def ui(v):
        """What the page's simple editor remembers about its choices. Opaque to the server."""
        if not isinstance(v, dict):
            return {}
        try:
            return v if len(json.dumps(v)) <= 3000 else {}
        except (TypeError, ValueError):
            return {}

    for page, source in zip(pages, raw_pages):
        page["ui"] = ui(source.get("ui"))
    for i, ind in enumerate(indicators):
        source = raw_inds[i] if isinstance(raw_inds, list) and i < len(raw_inds) and isinstance(raw_inds[i], dict) else {}
        ind["ui"] = ui(source.get("ui"))

    def decimal(v, default, what):
        try:
            return float(default if v in (None, "") else v)
        except (TypeError, ValueError):
            raise ValueError(f"{what} must be a number") from None

    def entity(v):
        v = text(v, 200).strip()
        if v and not re.fullmatch(r"sensor\.[a-z0-9_]+", v):
            raise ValueError("the price sensor must be a sensor entity, like sensor.nordpool")
        return v

    e = raw.get("energy") if isinstance(raw.get("energy"), dict) else {}
    weather = text(e.get("weather"), 200).strip()
    if weather and not re.fullmatch(r"weather\.[a-z0-9_]+", weather):
        raise ValueError("weather must be a weather entity, like weather.home")
    energy_cfg = {
        "price_entity": entity(e.get("price_entity")),      # "" = find the price sensor automatically
        "prices_today": text(e.get("prices_today")),        # template: list of today's prices from midnight; turns the finding off
        "prices_tomorrow": text(e.get("prices_tomorrow")),  # template: the same for tomorrow, may be empty
        "multiply": decimal(e.get("multiply"), 1, "multiply"),  # on top of the unit conversion, e.g. 1.255 to add tax
        "low": decimal(e.get("low"), 5, "cheap price"),
        "high": decimal(e.get("high"), 15, "expensive price"),
        "pv_power": text(e.get("pv_power")),                # template: solar output now, in W
        "pv_peak": max(1.0, decimal(e.get("pv_peak"), 5000, "solar peak")),
        "solar_forecast": e.get("solar_forecast", True) is not False,  # from the Energy dashboard
        "weather": weather,
        "ui": ui(e.get("ui")),
    }
    return {"pages": pages, "indicators": indicators, "energy": energy_cfg}


def load_config() -> dict:
    for name in ("config.json", "pages.json"):  # pages.json: version 0.1
        f = DATA / name
        if f.exists():
            raw = json.loads(f.read_text())
            return clean_config(raw if isinstance(raw, dict) else {"pages": raw})
    return clean_config({})


class Hub:
    def __init__(self, device: str):
        self.device = device
        self.config = load_config()
        self.state: dict[str, dict] = {}  # page id -> what was last rendered, maybe with "error"
        self.ind_on = [False, False, False]
        self.graphs: dict[str, str] = {}  # page id -> heights
        self.energy = {"pv": None, "weather": "", "night": False}  # rendered templates
        self.prices: list[tuple[datetime, float]] = []  # (start, price in cents), oldest first
        self.price_source = ""  # where they came from, in words
        self.solar: dict[datetime, float] = {}  # forecast from the Energy dashboard
        self.weather_hours: dict[datetime, str] = {}  # hourly weather forecast: utc hour -> condition
        self.tz = datetime.now().astimezone().tzinfo
        self.subs: dict[int, tuple] = {}  # subscription id -> ("page", page) or ("ind", index)
        self.pending: dict[int, asyncio.Future] = {}
        self.sent_icons: set[str] = set()
        self.ws = None
        self.session: ClientSession | None = None
        self.msg_id = 0
        self.lock = asyncio.Lock()
        self.graph_kick = asyncio.Event()

    @property
    def pages(self) -> list[dict]:
        return [p for p in self.config["pages"] if p["enabled"]]

    # --- Home Assistant connection ---

    async def send(self, **msg) -> int:
        self.msg_id += 1
        await self.ws.send_json({"id": self.msg_id, **msg})
        return self.msg_id

    async def call(self, action: str, **data):
        await self.send(type="call_service", domain="esphome", service=f"{self.device}_{action}", service_data=data)

    async def set_setting(self, key: str, value):
        domain = SETTINGS[key]
        target = {"entity_id": f"{domain}.{self.device}_{key}"}
        if domain == "switch":
            service, data = ("turn_on" if value else "turn_off"), {}
        elif domain == "number":
            service, data = "set_value", {"value": float(value)}
        elif domain == "select":
            service, data = "select_option", {"option": str(value)}
        elif domain == "time":
            service, data = "set_value", {"time": str(value)}
        else:
            service, data = "set_value", {"value": str(value)}
        await self.ask(type="call_service", domain=domain, service=service, service_data=data, target=target)

    async def ask(self, **msg):
        """Send and wait for the answer. Never call from on_message: it would wait on itself."""
        fut = asyncio.get_running_loop().create_future()
        self.pending[await self.send(**msg)] = fut
        return await asyncio.wait_for(fut, 20)

    # --- icons ---

    async def icon(self, icon_id: str) -> tuple[str, int]:
        if icon_id in BUILTIN:
            return BUILTIN[icon_id], 0
        if not re.fullmatch(r"[0-9]{1,8}", icon_id):
            raise ValueError(f"no icon '{icon_id}'")
        f = DATA / "icons" / f"{icon_id}.json"
        if not f.exists():
            async with self.session.get(ICON_URL.format(icon_id), raise_for_status=True) as r:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(icon_frames(await r.read())))
        hex_, ms = json.loads(f.read_text())
        return hex_, ms

    async def ensure_icon(self, icon_id: str):
        if not icon_id or icon_id in self.sent_icons:
            return
        self.sent_icons.add(icon_id)  # also when it fails: no retry storm; a resync tries again
        try:
            hex_, ms = await self.icon(icon_id)
        except Exception as e:  # bad id or no internet: the page still shows, without icon
            log.warning("icon %s: %s", icon_id, e)
            return
        step = FRAME_HEX * FRAMES_PER_CALL
        for i in range(0, len(hex_), step):
            await self.call("set_icon", id=icon_id, hex=hex_[i:i + step], frame_ms=ms, append=i > 0)

    # --- pages ---

    def energy_picture(self, page: dict) -> tuple[str, str]:
        """(drawing command, one-line summary) for an energy page, from what is known right now."""
        cfg, d = self.config["energy"], self.energy
        now = datetime.now(self.tz)
        price, hours = energy.current_price(now, self.prices), energy.hourly(self.prices)
        if page["kind"] == "energy_ahead":
            slots = energy.timeline(now, hours, self.solar if cfg["solar_forecast"] else {}, self.weather_hours)
            pic = energy.render_ahead(slots, cfg["low"], cfg["high"])
            known = sum(1 for p, _, _ in slots if p is not None)
            summary = f"{known} hours of prices" + (", with solar forecast" if any(s for _, s, _ in slots) else "") + \
                      (", with weather forecast" if any(c for _, _, c in slots) else "")
        else:
            ahead = [hours[t] for t in (energy.utc_hour(now) + timedelta(hours=h) for h in range(8)) if t in hours]
            icon = energy.WEATHER_ICONS.get(d["weather"], "b:moon" if d["night"] else "b:sun" if d["weather"] == "" else "b:cloud")
            if d["night"] and icon == "b:sun":
                icon = "b:moon"
            ratio = None if d["pv"] is None else d["pv"] / cfg["pv_peak"]
            pic = energy.render_now(price, ahead, ratio, BUILTIN[icon], cfg["low"], cfg["high"], FONT)
            summary = ("no price yet" if price is None else f"price now {price:.1f}") + \
                      ("" if d["pv"] is None else f", solar {d['pv']:.0f} W")
        return pic.command(), summary

    async def push(self, page: dict):
        if page["kind"]:
            draw, summary = self.energy_picture(page)
            self.state[page["id"]] = {"draw": draw, "text": summary}
            await self.call("set_page", id=page["id"], message="", icon="", color="#ffffff", seconds=page["seconds"],
                            bar=-1, graph="", effect="", options="", draw=draw)
            return
        s = self.state.get(page["id"], {})
        graph = self.graphs.get(page["id"], "") if page["graph_entity"] else s.get("bars", "")
        icon = s.get("icon", "")
        await self.ensure_icon(icon)
        options = [f"overlay={page['overlay']}" if page["overlay"] else "",
                   f"fx={page['fx']}" if page["fx"] else "",
                   f"bg={page['background']}" if page["background"] else "",
                   f"grad={page['color2']}" if page["color2"] else "",
                   "line=1" if page["graph_line"] else "", "push=1" if page["push_icon"] else "",
                   f"scroll={page['scroll']}" if page["scroll"] else "",
                   f"align={page['align']}" if page["align"] != "c" else ""]
        await self.call("set_page", id=page["id"], message=s.get("text", ""), icon=icon,
                        color=s.get("color", page["color"]), seconds=page["seconds"],
                        bar=s.get("bar", -1), graph=graph, effect=page["effect"],
                        options="|".join(o for o in options if o), draw=s.get("draw", ""))

    def rendered(self, page: dict, result: str) -> dict:
        text, icon, color, bar, draw, bars = (part.strip() for part in (result.split(SEP) + [""] * 6)[:6])
        if page["uppercase"]:
            text = text.upper()
        if not is_template(page["icon"]):
            icon = page["icon"]
        elif not ICON_ID.fullmatch(icon):
            icon = ""
        color = color.lower()
        return {"text": text, "icon": icon, "color": color if COLOR.fullmatch(color) else page["color"],
                "bar": parse_bar(bar) if page["bar"].strip() else -1,
                "draw": re.sub(r"[^ -~äöåÄÖÅ°€]", "", draw)[:600],
                "bars": bars_to_graph(parse_numbers(bars), 23 if icon else 32) if page["bars"].strip() else ""}

    async def resync(self):
        # ponytail: every edit re-sends everything; fine at 16 pages, diff if it ever flickers.
        async with self.lock:
            for sub in self.subs:
                await self.send(type="unsubscribe_events", subscription=sub)
            self.subs.clear()
            self.state.clear()
            self.sent_icons.clear()
            await self.call("clear")
            e = self.config["energy"]
            if any(p["kind"] for p in self.pages):
                weather = f"{{{{ states('{e['weather']}') }}}}" if e["weather"] else ""
                template = SEP.join([e["prices_today"], e["prices_tomorrow"], e["pv_power"], weather,
                                     "{{ is_state('sun.sun', 'below_horizon') }}"])
                self.subs[await self.send(type="render_template", template=template, report_errors=True)] = ("energy", None)
            for p in self.pages:
                if p["kind"]:
                    await self.push(p)
                    continue
                self.state[p["id"]] = self.rendered(p, "")
                await self.push(p)  # fixes the order; template results arrive in any order
                template = SEP.join([p["template"], p["icon"] if is_template(p["icon"]) else "",
                                     p["color_template"], p["bar"], p["draw"], p["bars"]])
                self.subs[await self.send(type="render_template", template=template, report_errors=True)] = ("page", p)
            for i, ind in enumerate(self.config["indicators"]):
                self.ind_on[i] = False
                await self.call("indicator", index=i + 1, color="", blink=False, fade=False)
                if ind["template"].strip():
                    self.subs[await self.send(type="render_template", template=ind["template"],
                                              report_errors=True)] = ("ind", i)
            for name in BUILTIN:  # all of them, so automations can use any b: icon in notify
                await self.ensure_icon(name)
        self.graph_kick.set()

    async def on_message(self, m: dict):
        kind, target = self.subs.get(m.get("id"), (None, None))
        if m["type"] == "event" and kind == "page":
            ev = m["event"]
            if "error" in ev:
                self.state[target["id"]] = {**self.state.get(target["id"], {}), "error": ev["error"]}
            else:
                self.state[target["id"]] = self.rendered(target, str(ev.get("result", "")))
                await self.push(target)
        elif m["type"] == "event" and kind == "energy":
            if "error" in m["event"]:
                for p in self.pages:
                    if p["kind"]:
                        self.state[p["id"]] = {**self.state.get(p["id"], {}), "error": m["event"]["error"]}
                return
            today, tomorrow, pv, weather, night = (part.strip() for part in
                                                   (str(m["event"].get("result", "")).split(SEP) + [""] * 5)[:5])
            k = self.config["energy"]["multiply"]
            pv_numbers = parse_numbers(pv)
            if self.config["energy"]["prices_today"].strip():
                midnight = datetime.now(self.tz).replace(hour=0, minute=0, second=0, microsecond=0)
                self.prices = energy.from_lists(midnight, [v * k for v in parse_numbers(today, 200)],
                                                [v * k for v in parse_numbers(tomorrow, 200)])
                self.price_source = "your own templates"
            self.energy = {"pv": pv_numbers[0] if pv_numbers else None, "weather": weather.lower(),
                           "night": night.lower() == "true"}
            await self.push_energy()
        elif m["type"] == "event" and kind == "ind":
            ind = self.config["indicators"][target]
            on = "error" not in m["event"] and str(m["event"].get("result", "")).strip().lower() not in FALSY
            self.ind_on[target] = on
            await self.call("indicator", index=target + 1, color=ind["color"] if on else "", blink=ind["blink"],
                            fade=ind["fade"])
        elif m["type"] == "event":  # the clock asked for its pages (it rebooted)
            await self.resync()
        elif m["type"] == "result":
            fut = self.pending.pop(m["id"], None)
            if fut and not fut.done():
                if m["success"]:
                    fut.set_result(m.get("result"))
                else:
                    fut.set_exception(RuntimeError(m["error"]["message"]))
            elif not m["success"] and kind == "page":
                self.state[target["id"]] = {"error": m["error"]["message"]}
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

    async def push_energy(self):
        for p in self.pages:
            if p["kind"]:
                await self.push(p)

    async def refresh_energy(self):
        """Time zone, prices and forecasts need a question to HA, so they are fetched here, not in on_message."""
        try:
            self.tz = ZoneInfo((await self.ask(type="get_config"))["time_zone"])
        except Exception as e:
            log.warning("time zone: %s", e)
        if not self.config["energy"]["prices_today"].strip():
            try:
                await self.find_prices()
            except Exception as e:
                log.warning("electricity prices: %s", e)
        if not any(p["kind"] for p in self.pages):
            return
        if self.config["energy"]["solar_forecast"]:
            try:
                forecast = await self.ask(type="energy/solar_forecast") or {}
                self.solar = {datetime.fromisoformat(t): float(w) for entry in forecast.values()
                              for t, w in (entry.get("wh_hours") or {}).items()}
            except Exception as e:  # no Energy dashboard, or no forecast configured in it
                log.info("no solar forecast from the Energy dashboard: %s", e)
                self.solar = {}
        weather = self.config["energy"]["weather"]
        self.weather_hours = {}
        if weather:
            try:
                answer = await self.ask(type="call_service", domain="weather", service="get_forecasts",
                                        service_data={"type": "hourly"}, target={"entity_id": weather},
                                        return_response=True)
                hours = ((answer or {}).get("response") or {}).get(weather, {}).get("forecast") or []
                self.weather_hours = {energy.utc_hour(datetime.fromisoformat(h["datetime"])): h.get("condition")
                                      for h in hours if h.get("datetime")}
            except Exception as e:  # not every weather integration has hourly forecasts
                log.info("no hourly forecast from %s: %s", weather, e)
        await self.push_energy()  # also moves the pictures on as the hour changes

    async def find_prices(self):
        """Prices without any setup: the chosen sensor, else whichever sensor carries a price list,
        else the built-in Nord Pool integration, which only hands its prices out through an action.
        ponytail: asked again every GRAPH_REFRESH seconds; subscribe to the sensor if 5 minutes is too slow."""
        cfg, now = self.config["energy"], datetime.now(self.tz)
        states = await self.ask(type="get_states")
        chosen = [s for s in states if s["entity_id"] == cfg["price_entity"]]
        found = energy.best_prices(chosen, now)
        if not found:  # nothing chosen, or the chosen sensor carries no list
            auto = energy.best_prices(states, now)
            if chosen or not auto or energy.current_price(now, auto[1]) is None:
                found = await self.nordpool_prices(now)
            found = found or auto
        self.price_source, series = (found[0], found[1]) if found else ("", [])
        if isinstance(self.price_source, dict):
            self.price_source = self.price_source["attributes"].get("friendly_name") or self.price_source["entity_id"]
        self.prices = [(t, p * cfg["multiply"]) for t, p in series]

    async def nordpool_prices(self, now: datetime):
        """("Nord Pool", series in cents) from Home Assistant's own Nord Pool integration, or None."""
        try:
            entries = await self.ask(type="config_entries/get", domain="nordpool")
        except Exception:
            return None
        points = {}
        for entry in (entries or [])[:1]:
            for day in (now.date(), now.date() + timedelta(days=1)):
                try:
                    answer = await self.ask(type="call_service", domain="nordpool", service="get_prices_for_date",
                                            service_data={"config_entry": entry["entry_id"], "date": day.isoformat()},
                                            return_response=True)
                except Exception as e:  # tomorrow is refused until the prices are out
                    log.info("Nord Pool %s: %s", day, e)
                    continue
                for area in list(((answer or {}).get("response") or {}).values())[:1]:
                    points.update(energy.timed(area, self.tz))
        # the action answers in currency per MWh, without tax
        return ("Nord Pool", [(t, p / 10) for t, p in sorted(points.items())]) if points else None

    # --- graphs ---

    async def refresh_graph(self, page: dict):
        end = time.time()
        start = end - page["graph_hours"] * 3600
        history = await self.ask(
            type="history/history_during_period", entity_ids=[page["graph_entity"]],
            start_time=datetime.fromtimestamp(start, timezone.utc).isoformat(),
            minimal_response=True, no_attributes=True, significant_changes_only=False)
        points = []
        for e in (history or {}).get(page["graph_entity"], []):
            try:
                ts = e.get("lu") or datetime.fromisoformat(e.get("last_changed") or e["last_updated"]).timestamp()
                points.append((float(ts), float(e.get("s", e.get("state")))))
            except (TypeError, ValueError, KeyError):
                continue  # unavailable, unknown and other non-numbers
        cols = 23 if page["icon"] else 32
        self.graphs[page["id"]] = graph_heights(points, start, end, cols)
        await self.push(page)

    async def graph_loop(self):
        while True:
            try:
                await asyncio.wait_for(self.graph_kick.wait(), GRAPH_REFRESH)
            except asyncio.TimeoutError:
                pass
            self.graph_kick.clear()
            if self.ws is not None:
                try:
                    await self.refresh_energy()
                except Exception as e:
                    log.warning("energy pages: %s", e)
            for page in [p for p in self.pages if p["graph_entity"]]:
                if self.ws is None:
                    break
                try:
                    await self.refresh_graph(page)
                except Exception as e:
                    self.state[page["id"]] = {**self.state.get(page["id"], {}), "error": f"graph: {e}"}


def view(hub: Hub) -> web.Response:
    pages = []
    for p in hub.config["pages"]:
        state = dict(hub.state.get(p["id"], {})) if p["enabled"] else {}
        if p["graph_entity"]:
            state["graph"] = hub.graphs.get(p["id"], "")
        pages.append({**p, "state": state})
    now, days = datetime.now(hub.tz), {}
    today = now.date()
    for t, _ in hub.prices:
        days[t.astimezone(hub.tz).date()] = days.get(t.astimezone(hub.tz).date(), 0) + 1
    return web.json_response({
        "device": hub.device,
        "connected": hub.ws is not None,
        "max_pages": MAX_PAGES,
        "pages": pages,
        "indicators": [{**ind, "on": hub.ind_on[i]} for i, ind in enumerate(hub.config["indicators"])],
        "energy": hub.config["energy"],
        "energy_data": {"prices": days.get(today, 0), "prices_tomorrow": days.get(today + timedelta(days=1), 0),
                        "source": hub.price_source, "price_now": energy.current_price(now, hub.prices),
                        "pv": hub.energy["pv"], "weather": hub.energy["weather"], "solar_hours": len(hub.solar),
                        "weather_hours": len(hub.weather_hours)},
    })


def need_ha(hub: Hub):
    if hub.ws is None:
        raise web.HTTPServiceUnavailable(text="not connected to Home Assistant")


async def get_config(request):
    return view(request.app["hub"])


async def put_config(request):
    hub = request.app["hub"]
    try:
        hub.config = clean_config(await request.json())
    except ValueError as e:
        raise web.HTTPBadRequest(text=str(e))
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "config.json").write_text(json.dumps(hub.config, indent=1))
    hub.graphs = {k: v for k, v in hub.graphs.items() if any(p["id"] == k for p in hub.pages)}
    if hub.ws is not None:
        await hub.resync()
    return view(hub)


async def show_page(request):
    hub = request.app["hub"]
    need_ha(hub)
    await hub.call("show", id=request.match_info["id"])
    return web.Response()


async def post_notify(request):
    hub = request.app["hub"]
    need_ha(hub)
    body = await request.json()
    icon = str(body.get("icon") or "")
    color = str(body.get("color") or "#ffffff").lower()
    effect, overlay = str(body.get("effect") or ""), str(body.get("overlay") or "")
    if (icon and not ICON_ID.fullmatch(icon)) or not COLOR.fullmatch(color) or effect not in EFFECTS \
            or overlay not in OVERLAYS:
        raise web.HTTPBadRequest(text="bad icon, colour, effect or overlay")
    await hub.ensure_icon(icon)
    await hub.call("notify", message=str(body.get("message") or "")[:500], icon=icon, color=color,
                   seconds=8, melody=str(body.get("melody") or "")[:500], effect=effect,
                   hold=body.get("hold") is True, overlay=overlay, stack=body.get("stack") is not False,
                   wakeup=body.get("wakeup") is True)
    return web.Response()


async def post_dismiss(request):
    hub = request.app["hub"]
    need_ha(hub)
    await hub.call("dismiss_all")
    return web.Response()


async def get_settings(request):
    """The clock's own settings, read from its entities. A key is missing if its entity is."""
    hub = request.app["hub"]
    need_ha(hub)
    wanted = {f"{domain}.{hub.device}_{key}": key for key, domain in SETTINGS.items()}
    out = {}
    for s in await hub.ask(type="get_states"):
        key = wanted.get(s["entity_id"])
        if key and s["state"] not in ("unavailable", "unknown"):
            a = s["attributes"]
            out[key] = {"value": s["state"], "options": a.get("options"), "min": a.get("min"), "max": a.get("max")}
    return web.json_response(out)


async def post_press(request):
    """Press one of the clock's buttons (next page, previous page, ...)."""
    hub = request.app["hub"]
    need_ha(hub)
    key = request.match_info["key"]
    if key not in BUTTONS:
        raise web.HTTPBadRequest(text="unknown button")
    try:
        await hub.ask(type="call_service", domain="button", service="press", service_data={},
                      target={"entity_id": f"button.{hub.device}_{key}"})
    except (RuntimeError, asyncio.TimeoutError) as e:
        raise web.HTTPBadRequest(text=f"Home Assistant refused: {e}")
    return web.Response()


async def post_moodlight(request):
    hub = request.app["hub"]
    need_ha(hub)
    color = str((await request.json()).get("color") or "").lower()
    if color and not COLOR.fullmatch(color):
        raise web.HTTPBadRequest(text="colour must look like #rrggbb")
    await hub.call("moodlight", color=color)
    return web.Response()


async def post_setting(request):
    hub = request.app["hub"]
    need_ha(hub)
    body = await request.json()
    if body.get("key") not in SETTINGS:
        raise web.HTTPBadRequest(text="unknown setting")
    try:
        await hub.set_setting(body["key"], body.get("value"))
    except (RuntimeError, ValueError, TypeError, asyncio.TimeoutError) as e:
        raise web.HTTPBadRequest(text=f"Home Assistant refused: {e}")
    return web.Response()


async def get_entities(request):
    hub = request.app["hub"]
    need_ha(hub)
    states = await hub.ask(type="get_states")
    midnight = datetime.now(hub.tz).replace(hour=0, minute=0, second=0, microsecond=0)

    def brief(s):
        a = s["attributes"]
        out = {"id": s["entity_id"], "name": a.get("friendly_name") or s["entity_id"], "state": str(s["state"])[:40],
               "unit": a.get("unit_of_measurement") or "", "kind": a.get("device_class") or ""}
        if len(energy.price_series(a, midnight)) >= 12:
            out["prices"] = True  # carries a list of prices
        if s["entity_id"].startswith("weather."):
            out["temperature"] = a.get("temperature")
        return out

    return web.json_response(sorted((brief(s) for s in states), key=lambda e: e["name"].lower()))


async def get_energy_sample(request):
    """The energy pages with made-up data, for the preview before anything is saved."""
    return web.json_response({k: energy.sample(k, FONT, BUILTIN["b:partly"]).command() for k in KINDS if k})


async def get_icons(request):
    return web.json_response(BUILTIN)


async def get_icon(request):
    try:
        hex_, ms = await request.app["hub"].icon(request.match_info["id"])
    except Exception:
        raise web.HTTPNotFound(text="no such icon")
    return web.json_response({"hex": hex_, "ms": ms}, headers={"Cache-Control": "max-age=86400"})


@web.middleware
async def ingress_only(request, handler):
    if not HA_URL and request.remote != INGRESS_IP:
        raise web.HTTPForbidden()
    return await handler(request)


async def hub_ctx(app):
    hub = app["hub"]
    hub.session = ClientSession()
    tasks = [asyncio.create_task(hub.run()), asyncio.create_task(hub.graph_loop())]
    yield
    for t in tasks:
        t.cancel()
    await hub.session.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = web.Application(middlewares=[ingress_only])
    app["hub"] = Hub(device_name())
    app.cleanup_ctx.append(hub_ctx)
    app.add_routes([
        web.get("/", lambda r: web.FileResponse(HERE / "index.html")),
        web.get("/draw.js", lambda r: web.FileResponse(HERE / "draw.js")),
        web.get("/api/font", lambda r: web.FileResponse(HERE / "font.json")),
        web.get("/api/config", get_config),
        web.put("/api/config", put_config),
        web.post("/api/pages/{id}/show", show_page),
        web.post("/api/notify", post_notify),
        web.post("/api/dismiss", post_dismiss),
        web.get("/api/settings", get_settings),
        web.post("/api/settings", post_setting),
        web.post("/api/press/{key}", post_press),
        web.post("/api/moodlight", post_moodlight),
        web.get("/api/entities", get_entities),
        web.get("/api/icons", get_icons),
        web.get("/api/energy/sample", get_energy_sample),
        web.get("/api/icon/{id}", get_icon),
    ])
    web.run_app(app, host="127.0.0.1" if HA_URL else "0.0.0.0", port=8099, print=None, access_log=None)


if __name__ == "__main__":
    main()
