# Ulanzi TC001 for Home Assistant

Firmware and a Home Assistant add-on for the Ulanzi TC001 pixel clock.
Set up what the clock shows from a page in Home Assistant: pick an entity or write a
template, choose an icon and a colour. The clock rotates through the pages and they
update themselves.

- `firmware/`: ESPHome firmware. The clock keeps the page list, rotates, scrolls long
  text and shows the time. It keeps running if Home Assistant is down.
- `ulanzi_pages/`: the add-on. A web page for editing the pages; it renders the
  templates in Home Assistant and sends the text to the clock.

## 1. Flash the clock

```sh
python3 -m venv .venv && .venv/bin/pip install esphome
cp firmware/secrets.yaml.example firmware/secrets.yaml   # then fill it in
.venv/bin/esphome run firmware/ulanzi.yaml --device /dev/cu.usbserial-110
```

This replaces whatever firmware is on the clock. Later updates go over Wi-Fi: the same
command without `--device`.

Home Assistant then finds the clock under Settings > Devices & services (ESPHome).
It asks for the `api_key` from `secrets.yaml`.

## 2. Install the add-on

Settings > Add-ons > Add-on store > ⋮ > Repositories, add this repository's URL, then
install **Ulanzi Pages** and start it. It appears in the sidebar as **Ulanzi**.

If you changed `name:` in `firmware/ulanzi.yaml`, set the same name as `device` in the
add-on's configuration.

## 3. Messages from automations

Use the action `esphome.ulanzi_notify`:

```yaml
action: esphome.ulanzi_notify
data:
  message: Laundry done
  color: "#00ff88"      # optional
  seconds: 10           # optional
  icon: "2355"          # optional, an icon number used on one of the pages
  melody: "two:d=4,o=6,b=200:c,e"   # optional RTTTL tune
```

## On the clock

Left and right buttons step through the pages, the middle button dismisses a message.
The clock also gives Home Assistant: brightness, auto brightness, show clock, temperature,
humidity, light level, battery and the three buttons.

Tuning (max brightness, scroll speed, temperature offset, clock format) is at the top of
`firmware/ulanzi.yaml`.

## Development

```sh
.venv/bin/pip install aiohttp pillow pytest
cd ulanzi_pages && ../.venv/bin/python -m pytest
# run the add-on on your own machine against Home Assistant, then open http://127.0.0.1:8099
HA_URL=http://homeassistant.local:8123 HA_TOKEN=<long-lived token> DATA_DIR=/tmp/ulanzi ../.venv/bin/python app.py
```

Font: MatrixChunky6 from [trip5/Matrix-Fonts](https://github.com/trip5/Matrix-Fonts), MIT licence.
