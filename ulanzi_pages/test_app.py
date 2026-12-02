import asyncio
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from app import MAX_PAGES, SEP, Hub, bars_to_graph, clean_config, graph_heights, icon_frames, parse_bar, parse_numbers
from icons import BUILTIN


def image_bytes(frames, fmt="PNG", **kw):
    buf = io.BytesIO()
    frames[0].save(buf, fmt, save_all=len(frames) > 1, append_images=frames[1:], **kw)
    return buf.getvalue()


def test_icon_frames():
    img = Image.new("RGBA", (8, 8), (0, 0, 0, 0))  # transparent -> black
    img.putpixel((0, 0), (255, 0, 0, 255))
    img.putpixel((7, 7), (0, 0, 255, 255))
    h, ms = icon_frames(image_bytes([img]))
    assert len(h) == 384 and ms == 0
    assert h.startswith("ff0000") and h.endswith("0000ff") and h[6:12] == "000000"
    assert len(icon_frames(image_bytes([Image.new("RGB", (40, 40), "white")]))[0]) == 384  # scaled down

    gif = image_bytes([Image.new("RGB", (8, 8), c) for c in ("red", "lime", "blue")], "GIF", duration=200, loop=0)
    h, ms = icon_frames(gif)
    assert len(h) == 3 * 384 and ms == 200
    assert h[:6] == "ff0000" and h[384:390] == "00ff00" and h[768:774] == "0000ff"


def test_builtin_icons():
    assert len(BUILTIN) > 30 and all(len(h) == 384 for h in BUILTIN.values())


def test_graph_heights():
    assert graph_heights([], 0, 100, 4) == ""
    assert graph_heights([(10, 5), (60, 5)], 0, 100, 4) == "4444"  # flat line sits in the middle
    assert graph_heights([(60, 0), (90, 10)], 0, 100, 4) == "0018"  # no data yet, then low, then high
    assert graph_heights([(0, 0), (99, 7), (100, 7), (999, 7)], 0, 100, 4) == "1118"  # quiet sensor holds its value


def test_bars_to_graph():
    assert parse_numbers("[1.5, -2, 'x', 3]") == [1.5, -2.0, 3.0]
    assert bars_to_graph([], 32) == ""
    assert bars_to_graph([0, 10], 5) == "11088"            # two bars, 2 px wide, 1 px gap
    assert bars_to_graph([5, 5, 5], 5) == "40404"          # flat: middle height
    g = bars_to_graph(list(range(24)), 32)                 # too many for 32 columns: the last 16
    assert len(g) == 31 and g[0] == "1" and g[-1] == "8" and g[1] == "0"
    upper = clean_config({"pages": [{"uppercase": True, "bars": "{{ x }}"}]})["pages"][0]
    assert upper["uppercase"] and upper["scroll"] == "" and upper["align"] == "c"


def test_parse_bar():
    assert [parse_bar(s) for s in ("42.4", "150", "-3", "", "soon")] == [42, 100, 0, -1, -1]


def test_clean_config():
    cfg = clean_config({"pages": [{"template": "{{ 1 }}", "icon": " b:sun ", "color": "#FF8800", "seconds": "9999"}]})
    (p,) = cfg["pages"]
    assert p["icon"] == "b:sun" and p["color"] == "#ff8800" and p["seconds"] == 600 and p["id"] and p["enabled"]
    assert len(cfg["indicators"]) == 3
    assert clean_config({"pages": [{"icon": "{{ 'b:sun' }}"}]})["pages"][0]["icon"] == "{{ 'b:sun' }}"
    for bad in (
        ["not an object"],
        {"pages": [{"icon": "../etc"}]},
        {"pages": [{"color": "red"}]},
        {"pages": [{"seconds": "soon"}]},
        {"pages": [{"effect": "explode"}]},
        {"pages": [{"overlay": "lava"}]},
        {"pages": [{"fx": "lava"}]},
        {"pages": [{"scroll": "sideways"}]},
        {"pages": [{"align": "x"}]},
        {"pages": [{"background": "blue"}]},
        {"pages": [{"graph_entity": "sensor.x; drop"}]},
        {"pages": [{"id": "a"}, {"id": "a"}]},
        {"pages": [{}] * (MAX_PAGES + 1)},
        {"indicators": [{"color": "red"}]},
    ):
        with pytest.raises(ValueError):
            clean_config(bad)


def test_rendered(tmp_path, monkeypatch):
    monkeypatch.setattr("app.DATA", tmp_path)
    hub = Hub("ulanzi")
    page = clean_config({"pages": [{"icon": "{{ x }}", "color": "#111111", "bar": "{{ y }}"}]})["pages"][0]
    assert hub.rendered(page, SEP.join(["21 °C ", "b:sun", "#FF0000", "55.5"])) == \
        {"text": "21 °C", "icon": "b:sun", "color": "#ff0000", "bar": 56, "draw": "", "bars": ""}
    # junk from templates falls back to something safe
    assert hub.rendered(page, SEP.join(["x", "<script>", "red", "many"])) == \
        {"text": "x", "icon": "", "color": "#111111", "bar": -1, "draw": "", "bars": ""}
    assert hub.rendered(page, SEP.join(["x", "", "", "", "p,1,1,#ff0000;\x00t,0,0,Hei,#fff"]))["draw"] == \
        "p,1,1,#ff0000;t,0,0,Hei,#fff"
    fixed = clean_config({"pages": [{"icon": "2355"}]})["pages"][0]
    assert hub.rendered(fixed, "hello")["icon"] == "2355" and hub.rendered(fixed, "hello")["bar"] == -1


def test_font_export():
    font = json.loads(Path(__file__).with_name("font.json").read_text())
    assert all(ch in font for ch in "0123456789:äöåÄÖÅ°%")
    assert font["1"]["a"] > 0 and font["1"]["rows"]


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send_json(self, msg):
        self.sent.append(msg)

    def calls(self, action):
        return [m["service_data"] for m in self.sent if m.get("service") == f"ulanzi_{action}"]


def test_sync_end_to_end(tmp_path, monkeypatch):
    """Config -> resync -> template results -> the action calls the clock gets."""
    monkeypatch.setattr("app.DATA", tmp_path)
    (tmp_path / "config.json").write_text(json.dumps({
        "pages": [{"id": "a", "template": "{{ t }}", "icon": "{{ i }}", "bar": "{{ b }}", "fx": "plasma", "color2": "#0000ff"},
                  {"id": "off", "template": "x", "enabled": False}],
        "indicators": [{"template": "{{ on }}", "color": "#00ff00", "blink": True}]}))

    async def run():
        hub = Hub("ulanzi")
        hub.ws = ws = FakeWS()
        await hub.resync()
        subs = {m["template"]: m["id"] for m in ws.sent if m["type"] == "render_template"}
        assert len(subs) == 2  # the page and the indicator; the switched-off page is not rendered
        page_sub = next(i for tpl, i in subs.items() if SEP in tpl)
        await hub.on_message({"id": page_sub, "type": "event", "event": {"result": SEP.join(["21°", "b:sun", "", "40", ""])}})
        await hub.on_message({"id": subs["{{ on }}"], "type": "event", "event": {"result": "True"}})
        await hub.on_message({"id": subs["{{ on }}"], "type": "event", "event": {"result": "off"}})
        return hub, ws

    hub, ws = asyncio.run(run())
    assert ws.calls("clear") == [{}]
    last = ws.calls("set_page")[-1]
    assert last["message"] == "21°" and last["icon"] == "b:sun" and last["bar"] == 40
    assert last["options"] == "fx=plasma|grad=#0000ff"
    assert [c["id"] for c in ws.calls("set_page")] == ["a", "a"]
    assert {c["id"] for c in ws.calls("set_icon")} == set(BUILTIN)  # every built-in icon, once
    assert [c["color"] for c in ws.calls("indicator")][-2:] == ["#00ff00", ""]
    assert hub.ind_on == [False, False, False]
