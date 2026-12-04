"""Draws the energy pages as 32x8 pictures: electricity price, solar output and weather.

Pure functions: numbers in, pixels out. The clock gets the picture as a
`b,0,0,32,8,<hex>` drawing command, and the add-on's preview shows the same pixels.
"""
import re
from datetime import datetime, timedelta, timezone

W, H = 32, 8
GREEN, YELLOW, RED, CYAN = (46, 230, 107), (255, 210, 30), (255, 42, 42), (56, 214, 255)
SUN, WHITE, TRACK = (255, 200, 40), (255, 255, 255), (40, 34, 0)
RAIN, SNOW, STORM = (42, 127, 255), (200, 225, 255), (192, 92, 255)
# Weather that gets its own mark on the top row of the "ahead" page
WET = {"rainy": RAIN, "pouring": RAIN, "snowy-rainy": RAIN, "snowy": SNOW, "hail": SNOW,
       "lightning": STORM, "lightning-rainy": STORM}
PAST_DIM = 0.3
BACK_HOURS = 2  # the "ahead" page starts this long before now, so the trend into now is visible

# Home Assistant weather conditions -> built-in icons
WEATHER_ICONS = {
    "sunny": "b:sun", "clear-night": "b:moon", "partlycloudy": "b:partly", "cloudy": "b:cloud",
    "rainy": "b:rain", "pouring": "b:rain", "snowy": "b:snow", "snowy-rainy": "b:snow", "hail": "b:snow",
    "lightning": "b:thunder", "lightning-rainy": "b:thunder", "fog": "b:fog", "windy": "b:wind",
    "windy-variant": "b:wind", "exceptional": "b:warning",
}


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def dim(c, f):
    return tuple(round(x * f) for x in c)


def price_color(price: float, low: float, high: float):
    """Green at or below `low`, yellow halfway, red at or above `high`; cyan when negative."""
    if price < 0:
        return CYAN
    t = 0.5 if high <= low else min(1.0, max(0.0, (price - low) / (high - low)))
    return mix(GREEN, YELLOW, t * 2) if t < 0.5 else mix(YELLOW, RED, t * 2 - 1)


def hourly(series) -> dict[datetime, float]:
    """(start, price) points -> mean price per hour, keyed by utc_hour(). Quarter-hour prices are averaged."""
    sums: dict[datetime, list[float]] = {}
    for t, price in series:
        sums.setdefault(utc_hour(t), []).append(price)
    return {t: sum(v) / len(v) for t, v in sums.items()}


def scale(value, lo, hi, top):
    """lo..hi -> 1..top, the middle when everything is the same."""
    return (top + 1) // 2 if hi <= lo else 1 + round((value - lo) / (hi - lo) * (top - 1))


def utc_hour(t: datetime) -> datetime:
    return t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def timeline(now: datetime, prices: dict[datetime, float], solar: dict[datetime, float],
             weather: dict[datetime, str] | None = None, cols: int = W,
             back: int = BACK_HOURS) -> list[tuple[float | None, float | None, str | None]]:
    """(price, solar, weather condition) for `cols` hours starting `back` hours before now. None where unknown.

    prices and weather are keyed by utc_hour(). solar is keyed by time; values in the same hour are averaged.
    """
    sun = hourly(solar.items())
    hours = [utc_hour(now) + timedelta(hours=i - back) for i in range(cols)]
    return [(prices.get(t), sun.get(t), (weather or {}).get(t)) for t in hours]


def current_price(now: datetime, series) -> float | None:
    """The price in force right now: the latest point that has started, unless it is over an hour old."""
    started = [(t, p) for t, p in series if t <= now]
    if not started or now - started[-1][0] >= timedelta(hours=1):
        return None
    return started[-1][1]


# --- finding the prices in whatever Home Assistant has ---

TIME_KEYS = ("start", "time", "datetime", "hour", "from", "startsat", "start_time", "timestamp", "date")
PRICE_KEYS = ("value", "price", "total", "price_ct_per_kwh")
NOT_PRICES = TIME_KEYS + ("end", "to", "end_time", "level")
PRICE_WORDS = re.compile(r"price|hinta|spot|nord_?pool|p[oö]rssi|tibber|entso|tariff", re.I)


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def when(v, tz) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=tz)


def timed(items, tz) -> dict[datetime, float]:
    """[{"start": "2026-12-04T00:00+02:00", "value": 4.2}, ...] in any of its spellings -> {start: price}."""
    out = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            return {}
        low = {str(k).lower(): v for k, v in item.items()}
        t = next((t for t in (when(low[k], tz) for k in TIME_KEYS if k in low) if t), None)
        price = next((low[k] for k in PRICE_KEYS if is_number(low.get(k))),
                     next((v for k, v in low.items() if is_number(v) and k not in NOT_PRICES), None))
        if t and price is not None:
            out[t] = float(price)
    return out


def from_lists(midnight: datetime, *days) -> list[tuple[datetime, float]]:
    """Plain lists of numbers, one per day starting at local `midnight`: 24 hourly values, 96 quarters, ..."""
    out = []
    for d, values in enumerate(days):
        if not isinstance(values, list) or not values or not all(is_number(v) for v in values):
            continue  # tomorrow's list is empty or full of None until the prices are out
        start = (midnight + timedelta(days=d)).astimezone(timezone.utc)  # 23 and 25 hour days come out right
        step = timedelta(hours=1) / max(1, round(len(values) / 24))
        out += [(start + i * step, float(v)) for i, v in enumerate(values)]
    return out


def price_series(attrs: dict, midnight: datetime) -> list[tuple[datetime, float]]:
    """Every price a sensor carries in its attributes, oldest first. Lists with times win over bare lists."""
    points = {}
    for value in attrs.values():
        if isinstance(value, list) and len(value) >= 12:
            points.update(timed(value, midnight.tzinfo))
    return sorted(points.items()) or from_lists(midnight, attrs.get("today"), attrs.get("tomorrow"))


def unit_factor(unit: str) -> float:
    """What to multiply by to get cents (or öre, pence) per kWh. 1 when the unit says nothing."""
    u = (unit or "").lower().replace(" ", "")
    if "/kwh" not in u and "/mwh" not in u:
        return 1
    minor = re.match(r"(c|ct|cent|cents|snt|sent|öre|ore|øre|p|¢)/", u)
    return (1 if minor else 100) / (1000 if "/mwh" in u else 1)


def best_prices(states: list[dict], now: datetime):
    """(state, series in cents) of the sensor that looks most like a price list, or None.

    ponytail: picks by shape (a list of 12+ prices on a sensor priced per kWh or named like a price),
    not by integration. A new integration with another shape needs a line in timed() or its own fetch.
    """
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    best = None
    for s in states:
        a = s.get("attributes") or {}
        unit = str(a.get("unit_of_measurement") or "")
        if not s["entity_id"].startswith("sensor."):
            continue
        if not re.search(r"/[kM]Wh", unit) and not PRICE_WORDS.search(s["entity_id"] + str(a.get("friendly_name"))):
            continue
        series = price_series(a, midnight)
        if len(series) < 12:
            continue
        score = (current_price(now, series) is not None, len(series))
        if best is None or score > best[0]:
            best = (score, s, [(t, p * unit_factor(unit)) for t, p in series])
    return best and best[1:]


class Picture:
    def __init__(self):
        self.px = [(0, 0, 0)] * (W * H)

    def put(self, x, y, c):
        if 0 <= x < W and 0 <= y < H:
            self.px[y * W + x] = c

    def column(self, x, height, c, bottom=H - 1):
        for i in range(height):
            self.put(x, bottom - i, c)

    def icon(self, hex_: str, x0=0):
        for i in range(64):
            self.put(x0 + i % 8, i // 8, tuple(int(hex_[i * 6 + k:i * 6 + k + 2], 16) for k in (0, 2, 4)))

    def text(self, font: dict, x, y, text, c):
        for ch in text:
            g = font.get(ch)
            if not g:
                continue
            for j, row in enumerate(g["rows"]):
                for i, bit in enumerate(row):
                    if bit == "1":
                        self.put(x + g["x"] + i, y + g["y"] + j, c)
            x += g["a"]

    def command(self) -> str:
        return f"b,0,0,{W},{H}," + "".join(f"{r:02x}{g:02x}{b:02x}" for r, g, b in self.px)


def text_width(font: dict, text: str) -> int:
    return sum(font[ch]["a"] for ch in text if ch in font)


def format_price(price: float | None, font: dict, room: int) -> str:
    if price is None:
        return "--"
    for digits in (1, 0):
        s = f"{price:.{digits}f}"
        if text_width(font, s) <= room:
            return s
    return s


def render_ahead(slots, low: float, high: float, back: int = BACK_HOURS) -> Picture:
    """Row 0: weather strip. Yellow, brighter with more solar forecast; blue for rain, pale for snow,
    purple for thunder. Rows 1-7: price bars, coloured by level.
    Hours already gone are dim; the current hour has a white cap."""
    pic = Picture()
    prices = [p for p, _, _ in slots if p is not None]
    lo, hi = (min(prices), max(prices)) if prices else (0, 0)
    peak = max((s for _, s, _ in slots if s), default=0)
    for x, (price, solar, condition) in enumerate(slots):
        fade = PAST_DIM if x < back else 1.0
        if condition in WET:
            pic.put(x, 0, dim(WET[condition], fade))
        elif solar and peak > 0 and solar / peak > 0.03:
            pic.put(x, 0, dim(SUN, fade * (0.15 + 0.85 * solar / peak)))
        if price is None:
            continue
        height = scale(price, lo, hi, H - 1)
        pic.column(x, height, dim(price_color(price, low, high), fade))
        if x == back:
            pic.put(x, H - height, WHITE)
    return pic


def render_now(price: float | None, upcoming: list[float], pv_ratio: float | None, icon_hex: str, low: float,
               high: float, font: dict) -> Picture:
    """Weather icon | price now, coloured by level | the next hours as small bars. Bottom row: solar output."""
    pic = Picture()
    if icon_hex:
        pic.icon(icon_hex)
    text = format_price(price, font, 14)
    colour = price_color(price, low, high) if price is not None else WHITE
    pic.text(font, 9 + max(0, (14 - text_width(font, text) + 1) // 2), 1, text, colour)
    if upcoming:
        lo, hi = min(upcoming), max(upcoming)
        for i, p in enumerate(upcoming[:8]):
            pic.column(24 + i, scale(p, lo, hi, 6), price_color(p, low, high), bottom=5)
    if pv_ratio is not None:
        lit = round(23 * min(1.0, max(0.0, pv_ratio)))
        for x in range(9, W):
            pic.put(x, H - 1, SUN if x - 9 < lit else TRACK)
    return pic


def sample(view: str, font: dict, icon_hex: str) -> Picture:
    """Made-up data, for the preview before anything is saved."""
    today = [4, 3, 2.5, 2, 2.2, 3.5, 7, 12, 16, 14, 9, 6, 4, 3, 3.5, 5, 9, 15, 21, 18, 12, 8, 6, 5]
    now = datetime(2026, 6, 1, 9, 30, tzinfo=timezone.utc)
    solar = {now.replace(hour=h, minute=0): max(0, 3000 - abs(h - 13) * 600) for h in range(24)}
    solar.update({t + timedelta(days=1): w * 0.5 for t, w in list(solar.items())})
    prices = hourly(from_lists(now.replace(hour=0, minute=0), today, [p * 0.7 for p in today]))
    if view == "energy_now":
        return render_now(today[9], today[9:17], 0.55, icon_hex, 5, 15, font)
    weather = {utc_hour(now.replace(hour=h, minute=0)): "rainy" for h in (15, 16, 17)}
    return render_ahead(timeline(now, prices, solar, weather), 5, 15)
