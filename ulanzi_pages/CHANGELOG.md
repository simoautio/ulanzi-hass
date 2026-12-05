# Changelog

## 0.6.1

- Electricity prices are found automatically; there is no sensor to pick.
  Works with any sensor that carries a price list (Nord Pool from HACS, ENTSO-e,
  Energi Data Service and others) and with Home Assistant's built-in Nord Pool integration.
- Prices are shown in cents per kWh whatever unit the sensor uses. Tax can be added on the Electricity tab.
- 15-minute prices: the price now is the current quarter; the bars are hourly averages.

## 0.6.0

- New web UI: tabs, a picture gallery for adding pages, and an editor with sensor pickers,
  colour swatches and plain choices. Templates are only needed for the Advanced page type.
- Electricity setup in four steps with an "Is it working?" checklist.
- Clock settings, status lights and messages have their own tabs.

## 0.5.2

- Messages can be dismissed by name.
- Status lights can breathe as well as blink.

## 0.5.1

- Electricity price ahead: rain, snow and thunder marks from the hourly weather forecast.

## 0.5.0

- Two electricity pages: price now, and price ahead with solar forecast and weather.

## 0.4.0

- Scroll modes, text alignment, uppercase, bar charts and buzzer volume.

## 0.3.0

- Clock faces, transitions, weather overlays, animated backgrounds and night mode.

## 0.2.0

- Live preview, built-in icon library, text effects, history graphs and status lights.

## 0.1.0

- First version: pages from Home Assistant templates, shown on the clock.
