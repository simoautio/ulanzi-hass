# Ulanzi Pages

## Before you start

The clock must run the firmware from the `firmware/` folder of this repository and be
added to Home Assistant as an ESPHome device. See the repository README for flashing.

## Configuration

| Option | Default | Meaning |
|---|---|---|
| `device` | `ulanzi` | The clock's ESPHome name (`name:` in `firmware/ulanzi.yaml`), with `-` written as `_`. |

## Setting up pages

Open **Ulanzi** in the sidebar.

1. Press **Add page**.
2. Pick an entity in the first box. It fills in a template that shows the entity's state
   with its unit. You can also write any Home Assistant template yourself.
3. Optionally set an icon number, a colour and how many seconds the page stays.
4. Press **Save and send to clock**.

Under each page, **Now:** shows what the template currently gives. An error in the
template is shown there in red.

Good to know:

- Up to 16 pages. They show in the order listed; use ↑ and ↓ to reorder.
- Text that does not fit scrolls once, however long that takes; **Seconds** applies to text that fits.
- A page whose text comes out empty is skipped. That makes conditional pages easy:
  `{{ 'Laundry done' if is_state('sensor.washer', 'done') }}`
- Icons are numbers from the [LaMetric icon gallery](https://developer.lametric.com/icons).
  Animated icons show their first frame.
- **Show now** jumps the clock to that page.
- The clock's own time page is switched with the **Show clock** switch on the device.

## Messages from automations

One-off messages do not go through this add-on. Use the clock's own action:

```yaml
action: esphome.ulanzi_notify
data:
  message: Laundry done
  color: "#00ff88"
  seconds: 10
```

Only `message` is required. `icon` takes the number of an icon that is used on one of
your pages, and `melody` an RTTTL tune.

## If nothing shows on the clock

- The top line of the page should say "connected to Home Assistant".
- Check that the `device` option matches the clock's name: the action
  `esphome.<device>_set_page` must exist under Developer tools > Actions.
- After a power cut the clock asks for its pages again by itself; this takes up to 30 seconds.
- Look at this add-on's Log tab.
