import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import energy
from app import SEP, Hub
from energy import GREEN, RED, CYAN, SUN, WHITE, W
from icons import BUILTIN
from test_app import FakeWS

FONT = json.loads(Path(__file__).with_name("font.json").read_text())
HELSINKI = ZoneInfo("Europe/Helsinki")


def test_price_color():
    assert energy.price_color(5, 5, 15) == GREEN and energy.price_color(1, 5, 15) == GREEN
    assert energy.price_color(15, 5, 15) == RED and energy.price_color(99, 5, 15) == RED
    assert energy.price_color(10, 5, 15) == energy.YELLOW
    assert energy.price_color(-0.1, 5, 15) == CYAN


def test_series_and_current_price():
    now = datetime(2026, 12, 2, 9, 40, tzinfo=HELSINKI)
    midnight = now.replace(hour=0, minute=0)
    quarters = energy.from_lists(midnight, [i / 4 for i in range(96)])  # 15-minute prices
    assert energy.current_price(now, quarters) == 9.5  # the quarter that is running
    assert energy.hourly(quarters)[energy.utc_hour(now)] == 9.375
    assert energy.current_price(now, energy.from_lists(midnight, list(range(24)))) == 9
    assert energy.current_price(now, []) is None
    assert energy.current_price(now, energy.from_lists(midnight, list(range(5)))) is None  # list ended hours ago
    assert energy.from_lists(midnight, [1.0] * 24, [None] * 24)[-1][0] == midnight.replace(hour=23)  # tomorrow not out


def test_finds_the_price_sensor():
    now = datetime(2026, 12, 2, 9, 40, tzinfo=HELSINKI)
    midnight = now.replace(hour=0, minute=0)
    hours = [midnight + timedelta(hours=h) for h in range(24)]
    state = lambda i, unit="", **a: {"entity_id": i, "state": "1", "attributes": {"unit_of_measurement": unit, **a}}
    nordpool = state("sensor.nordpool_kwh_fi_eur", "EUR/kWh", today=[0.01 * h for h in range(24)], tomorrow=[None] * 24,
                     raw_today=[{"start": t.isoformat(), "end": "x", "value": 0.01 * h} for h, t in enumerate(hours)],
                     raw_tomorrow=[{"start": (t + timedelta(days=1)).isoformat(), "value": None} for t in hours])
    entsoe = state("sensor.average_electricity_price", "c/kWh",
                   prices=[{"time": t.strftime("%Y-%m-%d %H:%M:%S%z"), "price": 3.0} for t in hours[:20]])
    others = [state("sensor.outdoor", "°C", history=[{"time": t.isoformat(), "value": 5} for t in hours]),
              state("weather.home", forecast=[{"datetime": t.isoformat(), "temperature": 5} for t in hours]),
              state("sensor.price_now", "EUR/kWh")]
    found, series = energy.best_prices(others + [entsoe, nordpool], now)
    assert found is nordpool and len(series) == 24 and energy.current_price(now, series) == pytest.approx(9.0)  # in cents
    found, series = energy.best_prices(others + [entsoe], now)
    assert found is entsoe and energy.current_price(now, series) == 3.0
    assert energy.best_prices(others, now) is None
    bare = state("sensor.spot", "SEK/MWh", today=[500.0] * 24)  # no times: the list starts at midnight
    assert energy.current_price(now, energy.best_prices([bare], now)[1]) == 50.0  # öre/kWh
    assert [energy.unit_factor(u) for u in ("EUR/kWh", "c/kWh", "snt/kWh", "€/MWh", "öre/kWh", "")] == [100, 1, 1, 0.1, 1, 1]


def test_timeline_lines_up_hours():
    now = datetime(2026, 12, 2, 9, 40, tzinfo=HELSINKI)  # UTC+2
    midnight = now.replace(hour=0, minute=0)
    today, tomorrow = [float(h) for h in range(24)], [100.0 + h for h in range(24)]
    solar = {datetime(2026, 12, 2, 7, 0, tzinfo=timezone.utc): 500.0,   # = 09:00 in Helsinki
             datetime(2026, 12, 2, 7, 30, tzinfo=timezone.utc): 700.0}
    slots = energy.timeline(now, energy.hourly(energy.from_lists(midnight, today, tomorrow)), solar)
    assert len(slots) == W
    assert [p for p, _, _ in slots[:4]] == [7, 8, 9, 10]      # starts two hours back; slot 2 is the current hour
    assert slots[2][1] == 600 and slots[3][1] is None       # the two half-hour values of 09:00, averaged
    assert slots[16][0] == 23 and slots[17][0] == 100       # midnight: tomorrow's list takes over
    assert energy.timeline(now, energy.hourly(energy.from_lists(midnight, today, [])), {})[17] == (None, None, None)


def test_render_ahead():
    now = datetime(2026, 12, 2, 9, 40, tzinfo=HELSINKI)
    prices = [2.0] * 9 + [20.0] + [2.0] * 14  # only the current hour is expensive
    solar = {now.replace(hour=12, minute=0): 1000.0}
    weather = {energy.utc_hour(now.replace(hour=14)): "rainy", energy.utc_hour(now.replace(hour=12)): "sunny"}
    pic = energy.render_ahead(energy.timeline(now, energy.hourly(energy.from_lists(now.replace(hour=0, minute=0), prices)), solar, weather), 5, 15)
    col = lambda x: [pic.px[y * W + x] for y in range(8)]
    assert col(2)[1] == WHITE and col(2)[7] == RED          # current hour: full height, white cap
    assert col(3)[7] == GREEN and col(3)[6] == (0, 0, 0)    # cheap hour: one pixel
    assert col(0)[7] == energy.dim(GREEN, energy.PAST_DIM)  # past hour, dimmed
    assert col(5)[0] == SUN and col(4)[0] == (0, 0, 0)      # sun strip at 12:00 only
    assert col(7)[0] == energy.RAIN                         # rain forecast at 14:00 marks the strip
    assert col(20) == [(0, 0, 0)] * 8                       # no data after midnight
    assert len(pic.command()) == len("b,0,0,32,8,") + 32 * 8 * 6


def test_render_now():
    pic = energy.render_now(12.3, [12.3, 4, 20, 8], 0.5, BUILTIN["b:sun"], 5, 15, FONT)
    row7 = pic.px[7 * W:]
    assert row7[9:9 + 12] == [SUN] * 12 and row7[21] == energy.TRACK and row7[0] == (0, 0, 0)  # half of 23 px lit
    text_pixels = {c for c in pic.px[W:6 * W] if c != (0, 0, 0)}
    assert energy.price_color(12.3, 5, 15) in text_pixels
    assert pic.px[5 * W + 26] == RED                        # third trend bar is the 20
    assert energy.format_price(5.25, FONT, 14) == "5.2" and energy.format_price(-12.34, FONT, 14) == "-12"
    assert energy.format_price(None, FONT, 14) == "--"
    energy.render_now(None, [], None, "", 5, 15, FONT)      # nothing known yet: must not fail
    for view in ("energy_now", "energy_ahead"):
        assert energy.sample(view, FONT, BUILTIN["b:partly"]).command().startswith("b,0,0,32,8,")


def test_energy_pages_reach_the_clock(tmp_path, monkeypatch):
    monkeypatch.setattr("app.DATA", tmp_path)
    (tmp_path / "config.json").write_text(json.dumps({
        "pages": [{"id": "now", "kind": "energy_now"}, {"id": "ahead", "kind": "energy_ahead"}],
        "energy": {"prices_today": "{{ p }}", "pv_power": "{{ pv }}", "multiply": 100, "weather": "weather.home"}}))

    async def run():
        hub = Hub("ulanzi")
        hub.ws = ws = FakeWS()
        await hub.resync()
        (sub,) = [m["id"] for m in ws.sent if m["type"] == "render_template"]  # one subscription for both pages
        prices = str([0.05 + h / 1000 for h in range(24)])  # EUR/kWh
        await hub.on_message({"id": sub, "type": "event", "event": {"result": SEP.join([prices, "", "2500 W", "rainy", "False"])}})
        return hub, ws

    hub, ws = asyncio.run(run())
    assert hub.prices[0][1] == 5.0 and hub.energy["pv"] == 2500 and hub.energy["weather"] == "rainy"
    last = {c["id"]: c for c in ws.calls("set_page")}
    assert set(last) == {"now", "ahead"}
    assert all(c["draw"].startswith("b,0,0,32,8,") and len(c["draw"]) == 11 + 1536 for c in last.values())
    assert last["now"]["draw"][11:17] == BUILTIN["b:rain"][:6]  # the weather icon is in the corner
    assert "price now" in hub.state["now"]["text"] and "2500 W" in hub.state["now"]["text"]


def test_prices_found_without_setup(tmp_path, monkeypatch):
    """No price settings at all: the sensor is found, converted to cents, and the built-in Nord Pool is the fallback."""
    monkeypatch.setattr("app.DATA", tmp_path)
    now = datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sensor = {"entity_id": "sensor.nordpool", "state": "0.05",
              "attributes": {"friendly_name": "Nord Pool FI", "unit_of_measurement": "EUR/kWh", "today": [0.05] * 24}}
    spot = [{"start": (midnight + timedelta(hours=h)).isoformat(), "end": "", "price": 80.0} for h in range(24)]

    async def run(states):
        hub = Hub("ulanzi")
        hub.tz = now.tzinfo

        async def ask(**msg):
            if msg["type"] == "get_states":
                return states
            if msg["type"] == "config_entries/get":
                return [{"entry_id": "abc"}]
            if msg.get("service") == "get_prices_for_date" and msg["service_data"]["date"] == now.date().isoformat():
                return {"response": {"FI": spot}}
            raise RuntimeError("no prices for that day")

        hub.ask = ask
        await hub.find_prices()
        return hub.price_source, energy.current_price(now, hub.prices)

    assert asyncio.run(run([sensor])) == ("Nord Pool FI", 5.0)
    assert asyncio.run(run([])) == ("Nord Pool", 8.0)  # 80 EUR/MWh
