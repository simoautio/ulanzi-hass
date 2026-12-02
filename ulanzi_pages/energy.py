"""Draws the energy pages as 32x8 pictures: electricity price, solar output and weather.

Pure functions: numbers in, pixels out. The clock gets the picture as a
`b,0,0,32,8,<hex>` drawing command, and the add-on's preview shows the same pixels.
"""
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


def hourly(values: list[float]) -> list[float]:
    """A day's prices as one value per hour. 96 quarter-hour values become 24 hourly means."""
    n = len(values)
    if n > 25 and n % 24 == 0:
        per = n // 24
        return [sum(values[i:i + per]) / per for i in range(0, n, per)]
    return list(values)


def scale(value, lo, hi, top):
    """lo..hi -> 1..top, the middle when everything is the same."""
    return (top + 1) // 2 if hi <= lo else 1 + round((value - lo) / (hi - lo) * (top - 1))


def utc_hour(t: datetime) -> datetime:
    return t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def timeline(now: datetime, today: list[float], tomorrow: list[float], solar: dict[datetime, float],
             weather: dict[datetime, str] | None = None, cols: int = W,
             back: int = BACK_HOURS) -> list[tuple[float | None, float | None, str | None]]:
    """(price, solar, weather condition) for `cols` hours starting `back` hours before now. None where unknown.

    today/tomorrow start at local midnight. solar is keyed by time; values in the same hour are averaged.
    weather is keyed by utc_hour().
    """
    hour = now.replace(minute=0, second=0, microsecond=0)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    prices = hourly(today) + ([None] * (24 - len(hourly(today))) + hourly(tomorrow) if tomorrow else [])
    sums: dict[datetime, list[float]] = {}
    for t, watts in solar.items():
        sums.setdefault(utc_hour(t), []).append(watts)
    slots = []
    for i in range(cols):
        t = hour + timedelta(hours=i - back)
        idx = round((t.replace(tzinfo=None) - midnight.replace(tzinfo=None)).total_seconds() / 3600)
        price = prices[idx] if 0 <= idx < len(prices) else None
        s = sums.get(utc_hour(t))
        slots.append((price, sum(s) / len(s) if s else None, (weather or {}).get(utc_hour(t))))
    return slots


def current_price(now: datetime, today: list[float]) -> float | None:
    """The price in force right now; today's list may be hourly or finer."""
    if not today:
        return None
    seconds = now.hour * 3600 + now.minute * 60 + now.second
    return today[min(len(today) - 1, seconds * len(today) // 86400)]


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
    if view == "energy_now":
        return render_now(today[9], today[9:17], 0.55, icon_hex, 5, 15, font)
    weather = {utc_hour(now.replace(hour=h, minute=0)): "rainy" for h in (15, 16, 17)}
    return render_ahead(timeline(now, today, [p * 0.7 for p in today], solar, weather), 5, 15)
