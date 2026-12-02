# Ulanzi Pages

## Before you start

The clock must run the firmware from the `firmware/` folder of this repository and be
added to Home Assistant as an ESPHome device. See the repository README for flashing.
Firmware and add-on are updated together: after updating the add-on, also update the
clock (`esphome run firmware/ulanzi.yaml`).

## Configuration

| Option | Default | Meaning |
|---|---|---|
| `device` | `ulanzi` | The clock's ESPHome name (`name:` in `firmware/ulanzi.yaml`), with `-` written as `_`. |

## Pages

Open **Ulanzi** in the sidebar. Each page has a picture that shows what it looks like on
the clock, with the same font, scrolling and effects.

Add a page with one of the buttons under **Add a page**:

| Button | What you get |
|---|---|
| Entity value | Pick an entity; shows its state with unit |
| Plain text | Fixed text |
| Date | Today's date |
| Weather | Temperature and a weather icon that follows the conditions |
| Progress bar | Text with a bar on the bottom row |
| History graph | Bar graph of an entity's last hours |
| Shown only when… | A page that appears only while a condition is true |
| Rainbow text | Text in moving rainbow colours |
| Two colours | Single words in their own colour |
| Gradient text | Text fading from one colour to another |
| Snowy | A value with falling snow behind it |
| Matrix background | Text on an animated background |
| Drawing | Shapes and text placed by coordinates |

Then press **Save and send to clock**.

Each page has:

- **Text**: plain text or a Home Assistant template. Picking an entity fills one in.
- **Icon**: click the icon button for the built-in icons, or enter a number from the
  [LaMetric icon gallery](https://developer.lametric.com/icons). Animated LaMetric icons
  animate on the clock (up to 24 frames).
- **Colour**, **Effect** (rainbow, blink, fade) and **Seconds**.
- **On**: untick to keep a page without showing it.

Colour single words by writing `[#ff0000]` before them and `[#]` after:
`In [#2ee66b]12 W[#] Out [#ff2a2a]340 W`.

Under **More**:

- **Overlay**: snow, rain, drizzle, storm, thunder or frost behind the text.
- **Animated background**: plasma, colour waves, checkerboard, matrix, stars, ripple or radar.
- **Gradient to** and **Background**: tick to switch on, then pick the colour.
- **Long text**: scrolls through once (it starts readable, rests a second, then moves),
  loops round, or bounces back and forth. **Short text**: left, centred or right. **UPPERCASE**.
- **Bar chart from numbers**: a template giving up to 16 numbers, such as hourly prices.
  Shown as wide bars instead of the text; lowest is 1 pixel, highest 8.
- **Text pushes icon out**: long text pushes the icon off the edge instead of sliding under it.
- **Progress bar**: a template that gives 0 to 100.
- **Graph**: an entity and how many hours back, as bars or a line. The graph replaces the
  text and is refreshed every 5 minutes. Lowest value is 1 pixel high, highest is 8.
- **Drawing**: commands separated by `;`, drawn behind the text. May be a template.
  `p,x,y,colour` pixel · `l,x0,y0,x1,y1,colour` line · `r,x,y,w,h,colour` rectangle ·
  `f,x,y,w,h,colour` filled rectangle · `c,x,y,radius,colour` circle ·
  `d,x,y,radius,colour` filled circle · `t,x,y,text,colour` text. x runs 0 to 31 from the
  left, y 0 to 7 from the top.
- **Icon from a template**: must give `b:name` (a built-in icon) or a LaMetric number.
- **Colour from a template**: must give `#rrggbb`.

Good to know:

- Up to 16 pages, shown in the order listed.
- Text that does not fit scrolls once, however long that takes; **Seconds** applies to text that fits.
- A page whose text comes out empty is skipped.

## Energy pages

Two ready-made pages for electricity price and solar power. Add them with **⚡ Energy now**
and **⚡ Energy ahead**, then fill in **Energy data** once.

**Energy now** shows, left to right: a weather icon, the price right now as a number in
its level colour, and the next 8 hours as small bars. The bottom row is a yellow bar for
current solar output, full at the peak you set.

**Energy ahead** shows 32 hours, starting 2 hours ago, one column per hour:

- Price bars, lowest 1 pixel and highest 7, each in its level colour.
- Hours already gone are dim; the current hour has a white cap.
- The top row is a weather strip: yellow where solar production is forecast (brighter is
  more), blue for rain, pale for snow, purple for thunder. Rain, snow and thunder come from
  the weather entity's hourly forecast.
- Columns stay empty where prices are not published yet.

Level colours: green at or below your "cheap" price, yellow halfway, red at or above your
"expensive" price, cyan when the price is negative.

**Energy data**

| Field | What to enter |
|---|---|
| Prices today | A template that gives a plain list of numbers from midnight, hourly or every 15 minutes |
| Prices tomorrow | The same for tomorrow; may give an empty list until they are published |
| Multiply prices by | For example 100 to turn EUR/kWh into c/kWh |
| Green at or below / Red at or above | In the unit after multiplying |
| Solar output now | A template or entity that gives watts |
| Peak W | The output that fills the solar bar |
| Weather entity | For the icon, for example `weather.home` |
| Solar forecast from the Energy dashboard | Uses the forecast set up under Settings > Dashboards > Energy |

Price template examples:

```jinja
{{ state_attr('sensor.nordpool_kwh_fi_eur_3_10_0255', 'today') }}
{{ state_attr('sensor.my_prices', 'today') | map(attribute='value') | list }}
```

The line under the fields shows what was read from Home Assistant, so you can see at once
whether a template gives numbers. The pictures refresh when the data changes and at least
every 5 minutes.

## Clock settings

These are entities on the clock itself. The add-on shows them for convenience; they are
also on the device page in Home Assistant, so automations can change them.

- **Display**: on/off, brightness, automatic brightness, scroll speed, buzzer volume.
- **Clock**: face (Time, Calendar, Calendar rings, Big, Binary), format, blinking colon, weekday bar, week start.
- **Own pages**: date, temperature, humidity and battery pages that work without Home Assistant.
- **Look**: the change between pages (14 kinds or random), an overlay on every page, and
  warning dots: red at the top left when Wi-Fi is lost, yellow at the bottom left when
  Home Assistant is.
- **Night**: between two times the clock dims to its own brightness, optionally showing only the clock.
- **Now**: previous/next page, mood light (the whole panel in one colour), restart.

Buttons on the clock: left/right step through pages. Middle dismisses a message, or
holds the current page if there is none; press it twice to switch the display off or on.

## Status lights

Three small lights on the right edge of the clock, on top of every page. Give each a
template; the light is on while the template gives something other than empty, `off`,
`false`, `0`, `unknown` or `unavailable`.

## Messages

**Send a message** in the add-on shows a message right away. Automations use the clock's
own action:

```yaml
action: esphome.ulanzi_notify
data:
  message: "Laundry [#2ee66b]done"
  icon: "b:washer"
  color: "#ffffff"
  seconds: 10
  effect: rainbow        # or blink, fade
  overlay: snow          # or rain, drizzle, storm, thunder, frost
  hold: true             # stays until dismissed
  stack: false           # replace the message showing instead of waiting behind it
  wakeup: true           # show even while the display is off
  melody: "ding:d=8,o=6,b=180:c,e,g"
```

Only `message` is required. Messages queue up (8 at most) and show one after another.
`icon` is any built-in icon (`b:bell`, `b:mail`, `b:warning`, …) or the number of an icon
used on one of your pages.

Other actions on the clock:

| Action | Does |
|---|---|
| `esphome.ulanzi_dismiss` | Removes the message showing; with `name`, the messages sent with that `name` |
| `esphome.ulanzi_dismiss_all` | Removes all messages |
| `esphome.ulanzi_indicator` | Sets a status light: `index` 1 to 3, `color`, `blink`, `fade` |
| `esphome.ulanzi_moodlight` | Whole panel in `color`; empty ends it |
| `esphome.ulanzi_show` | Jumps to a page: `id` is `clock`, `date`, `temperature`, `humidity`, `battery` or a page id |

## If nothing shows on the clock

- The pill at the top should say "connected to Home Assistant".
- Check that the `device` option matches the clock's name: the action
  `esphome.<device>_set_page` must exist under Developer tools > Actions.
- If pages show but bars, graphs or effects do not, the clock has older firmware. Update it.
- After a power cut the clock asks for its pages again by itself; this takes up to 30 seconds.
- Look at this add-on's Log tab.
