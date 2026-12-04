# Ulanzi Pages

Choose what your Ulanzi TC001 clock shows, without writing any code.

## Before you start

The clock must run the firmware from the `firmware/` folder of this repository and be
added to Home Assistant as an ESPHome device (see the repository README). When you update
this add-on, update the clock's firmware too.

The only option, `device`, is the clock's ESPHome name. Leave it as `ulanzi` unless you
renamed the clock.

## Pages

Open **Ulanzi** in the sidebar. The **Pages** tab lists what the clock shows, in order,
with a picture of each as it looks right now.

Press **＋ Add something to show** and pick one:

| Choice | What it is |
|---|---|
| A sensor value | Anything from Home Assistant: pick the sensor by name |
| Text | Your own words |
| Date | Today's date or weekday, in a format you pick |
| Weather | Temperature with an icon that follows the weather |
| Progress bar | A value from 0 to 100 as a bar |
| History graph | How a sensor changed over the last hours or days |
| Electricity price now / ahead | See "Electricity" below |
| Advanced | Your own Home Assistant templates, bar charts and drawings |

In the editor you see the page as you build it. You can choose:

- **How it looks**: icon, colour, text style (rainbow, blink, breathe), and under "More
  ways to dress it up" weather effects, moving backgrounds, a second colour, and how long
  text moves.
- **When to show it**: always, or only when something is true, for example only when the
  washing machine is on.
- **Change colour**: for example turn red when the temperature is above 25.
- **How long** it stays on screen.

Changes are saved and sent to the clock when you press **Save** or **Add to the clock**.
The switch on each row keeps a page without showing it; the arrows change the order.

The clock holds 16 pages. A page with nothing to show is skipped.

## Electricity

The **Electricity** tab sets up two ready-made pages:

- **Electricity price now**: a weather icon, the price right now in green, yellow or red,
  the next 8 hours as small bars, and a yellow line for what your solar panels give.
- **Electricity price ahead**: one bar per hour from two hours ago into tomorrow. Green is
  cheap, red is expensive, the white tip is now. The top row is yellow when sun is
  expected, blue for rain, pale for snow and purple for thunder.

Your prices are found automatically; step 1 shows which sensor was found and the price
right now. Then set what counts as cheap and expensive, and optionally pick your solar
power sensor and your weather. **Is it working?** at the bottom shows what Home Assistant
gave, with a tick for each part.

Prices are found on any sensor that carries a list of prices (the Nord Pool integration
from HACS, ENTSO-e, Energi Data Service and others), and from Home Assistant's built-in
Nord Pool integration. They are shown in cents (or öre) per kWh whatever unit the sensor
uses. Under "Wrong sensor, or the price lacks tax?" you can pick another sensor or add
tax; the built-in Nord Pool integration gives prices without tax. If nothing is found,
tick "I want to write the price templates myself" and enter templates that give a plain
list of numbers starting at midnight, hourly or every 15 minutes.

The solar forecast comes from Home Assistant's Energy dashboard, if one is set up there.

## Clock settings

Everything about the clock itself: brightness, the clock face (time, two calendar styles,
big digits, binary), the built-in date, temperature, humidity and battery pages, how pages
change, scrolling speed, night dimming and volume. These change the clock straight away.
They are also entities on the clock's device page, so automations can change them.

Buttons on the clock: left and right step through pages. The middle button dismisses a
message, or holds the current page if there is none; press it twice to switch the display
off or on.

## Status lights

Three small lights on the right edge, on top of every page. For each, choose when it
lights up (for example "front door is on"), its colour, and steady, blinking or breathing.

## Messages

A message jumps in front of the pages. Build one on the **Messages** tab and press **Send
to the clock now** to try it. Below it you get the text to paste into an automation's
action (in "Edit in YAML") so Home Assistant sends it by itself.

Messages wait in line (8 at most) and show one after another. More actions on the clock:

| Action | Does |
|---|---|
| `esphome.ulanzi_notify` | Shows a message. Only `message` is needed. Also `icon`, `color`, `seconds`, `effect`, `overlay`, `melody`, `hold`, `stack`, `wakeup`, `name` |
| `esphome.ulanzi_dismiss` | Removes the message showing; with `name`, the messages sent with that name |
| `esphome.ulanzi_dismiss_all` | Removes all messages |
| `esphome.ulanzi_indicator` | Sets a status light: `index` 1 to 3, `color`, `blink`, `fade` |
| `esphome.ulanzi_moodlight` | The whole display in one `color`; empty ends it |
| `esphome.ulanzi_show` | Jumps to `clock`, `date`, `temperature`, `humidity`, `battery` or a page |

In a message, `[#ff0000]` before a word and `[#]` after it colours that word.

## Advanced pages

For people who know Home Assistant templates. Every box takes plain text or a template.

- **Text**: colour words with `[#ff0000]red[#]`.
- **Progress bar**: gives 0 to 100.
- **Graph**: an entity and hours of history; **Bar chart**: up to 16 numbers.
- **Drawing**, commands separated by `;` with x 0 to 31 from the left and y 0 to 7 from the top:
  `p,x,y,colour` pixel · `l,x0,y0,x1,y1,colour` line · `r,x,y,w,h,colour` rectangle ·
  `f,x,y,w,h,colour` filled rectangle · `c,x,y,radius,colour` circle ·
  `d,x,y,radius,colour` filled circle · `t,x,y,text,colour` text.
- **Icon from a template** gives `b:name` or a LaMetric number; **Colour from a template** gives `#rrggbb`.

## If nothing shows on the clock

- The top of the page should say "Connected to Home Assistant".
- On the Clock settings tab, "The clock was not found" means Home Assistant cannot reach
  the clock: check power, Wi-Fi and the ESPHome integration.
- If pages show but newer features do not, the clock has older firmware. Update it.
- After a power cut the clock asks for its pages again by itself within half a minute.
- Look at this add-on's Log tab.
