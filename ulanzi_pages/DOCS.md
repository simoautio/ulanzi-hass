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

Then press **Save and send to clock**.

Each page has:

- **Text**: plain text or a Home Assistant template. Picking an entity fills one in.
- **Icon**: click the icon button for the built-in icons, or enter a number from the
  [LaMetric icon gallery](https://developer.lametric.com/icons). Animated LaMetric icons
  animate on the clock (up to 24 frames).
- **Colour**, **Effect** (rainbow, blink, fade) and **Seconds**.
- **On**: untick to keep a page without showing it.

Under "Progress bar, graph, changing icon and colour":

- **Progress bar**: a template that gives 0 to 100.
- **Graph**: an entity and how many hours back. The graph replaces the text and is
  refreshed every 5 minutes. Lowest value is 1 pixel high, highest is 8.
- **Icon from a template**: must give `b:name` (a built-in icon) or a LaMetric number.
- **Colour from a template**: must give `#rrggbb`.

Good to know:

- Up to 16 pages, shown in the order listed.
- Text that does not fit scrolls once, however long that takes; **Seconds** applies to text that fits.
- A page whose text comes out empty is skipped.
- The clock's own time page, its weekday bar, the display and the brightness are
  switches and a slider on the device in Home Assistant.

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
  message: Laundry done
  icon: "b:washer"
  color: "#00ff88"
  seconds: 10
  effect: rainbow        # or blink, fade
  hold: true             # stays until the middle button or esphome.ulanzi_dismiss
  melody: "ding:d=8,o=6,b=180:c,e,g"
```

Only `message` is required. `icon` is any built-in icon (`b:bell`, `b:mail`, `b:warning`, …)
or the number of an icon used on one of your pages.

Other actions on the clock: `esphome.ulanzi_dismiss` removes a message, and
`esphome.ulanzi_indicator` (`index` 1 to 3, `color`, `blink`) sets a status light directly.

## If nothing shows on the clock

- The pill at the top should say "connected to Home Assistant".
- Check that the `device` option matches the clock's name: the action
  `esphome.<device>_set_page` must exist under Developer tools > Actions.
- If pages show but bars, graphs or effects do not, the clock has older firmware. Update it.
- After a power cut the clock asks for its pages again by itself; this takes up to 30 seconds.
- Look at this add-on's Log tab.
