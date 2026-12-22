# Notification light

Home Assistant integration that shares one light between everything that wants to signal with it, by priority and with a
queue.

[![GitHub Release][releases-shield]][releases] [![GitHub Release Date][release-date-shield]][releases] [![Downloads][downloads-shield]][releases] [![Marketplace][marketplace-shield]][marketplace] [![License][license-shield]](LICENSE)

<img src="https://raw.githubusercontent.com/jesmak/notification_light/main/docs/images/dashboard-light.png#gh-light-mode-only" width="1000" alt="A dashboard with a desk's LED ring pulsing blue for a goal, its quiet hours and the desk's display, beside a list of the ongoing events, unread mail and an open front door, and of the doorbell that waits for its turn">
<img src="https://raw.githubusercontent.com/jesmak/notification_light/main/docs/images/dashboard-dark.png#gh-dark-mode-only" width="1000" alt="A dashboard with a desk's LED ring pulsing blue for a goal, its quiet hours and the desk's display, beside a list of the ongoing events, unread mail and an open front door, and of the doorbell that waits for its turn">

The data in the pictures is made up. The list is [an example below](#a-list-of-what-is-going-on).

## What is it?

An LED ring on the desk or a lamp in the hall is a good way to show that something has happened, until two automations
want it at once. Then the last one wins, and when it is done the light goes back to whatever it happened to show before.

With this integration the automations don't control the light. They say what has happened and how important it is, and
the integration decides what shows. There are two kinds of events.

- **An ongoing event** shows for as long as it lasts, such as unread mail or a door left open. When there are several,
  the most important one shows, and the next one takes its place when it is cancelled.
- **A one-off event** shows for a few seconds and is gone, such as a goal or a doorbell. One-offs wait for their turn,
  and the light then goes back to the ongoing event, or off.

The integration uses the effects the light itself has, such as a pulse in an ESPHome light, and never blinks a light
command by command over the network.

## Installation

### With the Marketplace

1. Open Settings › Marketplace, choose Add from link and paste `https://github.com/jesmak/notification_light`
2. Open Notification light in the Marketplace and choose Install
3. Restart Home Assistant
4. Add the integration in Settings › Devices & services, and choose the light

### Manual

1. Download the source code from the latest release
2. Copy the `custom_components/notification_light` folder to your Home Assistant installation's
   `config/custom_components` folder
3. Restart Home Assistant
4. Add the integration in Settings › Devices & services, and choose the light

## Settings

Each light is an entry of its own. The same settings are behind **Configure** afterwards.

| Name               | Type   | Description                                                                                       | Default  |
| ------------------ | ------ | ------------------------------------------------------------------------------------------------- | -------- |
| Light              | entity | The light that shows the events                                                                   | required |
| Quiet hours        | entity | A schedule, a toggle or a binary sensor. While it is on, only events with critical priority show  |          |
| Show only while on | entity | A schedule, a toggle or a binary sensor. While it is off, only events with critical priority show |          |
| Default colour     | colour | The colour of an event that doesn't give one                                                      | white    |
| Default effect     | string | The effect of an event that doesn't give one, by its name. Without one the light is steady        |          |

The light belongs to the integration. It is turned off when there is nothing to show, also when Home Assistant starts.
A change made to it by something else stays until the next event.

## Sensors

One sensor per light, which is also what the actions are aimed at.

| State or attribute | What it holds                                                    |
| ------------------ | ---------------------------------------------------------------- |
| State              | The ID of the event that shows, or `idle`                        |
| `priority`         | The priority of the event that shows                             |
| `ongoing`          | The ongoing events, each with its `event_id` and `priority`      |
| `queue`            | The one-offs that wait, the next one first, with the same fields |
| `quiet`            | Whether [it is quiet](#when-it-is-quiet)                         |

## Actions

### `notification_light.start`

Starts an ongoing event, or updates the one that has the same ID. Ongoing events survive a restart of Home Assistant.

| Name             | Type   | Description                                              | Default                       |
| ---------------- | ------ | -------------------------------------------------------- | ----------------------------- |
| `event_id`       | string | Names the event, so that it can be updated and cancelled | required                      |
| `rgb_color`      | list   | The colour                                               | the default in the [settings] |
| `brightness_pct` | number | The brightness, 1 to 100                                 | 100                           |
| `effect`         | string | One of the light's own effects, by its name              | the default in the [settings] |
| `priority`       | string | `low`, `normal`, `high` or `critical`                    | `normal`                      |

Of equally important events, the one that was started last shows. Updating an event doesn't change its place. When the
settings have a default effect, the light's own name for no effect, such as `None` or WLED's `Solid`, makes an
event steady.

### `notification_light.play`

Plays a one-off event. It takes the same fields as `start`, and these differ.

| Name       | Type   | Description                                                                                      | Default |
| ---------- | ------ | ------------------------------------------------------------------------------------------------ | ------- |
| `event_id` | string | Needed only for cancelling the event, or for replacing one with the same ID while it still waits |         |
| `duration` | number | How long the event shows, in seconds, 1 to 3600                                                  | 3       |

An event that is playing is never interrupted, not even by a more important one, which goes to the front of the queue.
Of equal events the oldest plays first. When two that look the same follow each other, the light goes dark for half a
second between them.

### `notification_light.cancel`

Removes the event with the given `event_id`, whether it is ongoing, waiting or playing. When there is none, nothing
happens, so an automation can always cancel.

### `notification_light.clear`

Removes every event and turns the light off.

### When it is quiet

The light is quiet during the quiet hours, and while the entity in **Show only while on** is off. That can be a sensor
that tells whether the room's display is on, for example, so that the light doesn't blink in an empty room.

While it is quiet, ongoing events are hidden, and they show again afterwards if they still last. One-offs are dropped,
as they would be old news by then. Critical events of both kinds show as always.

When Home Assistant starts, it is quiet until both entities have a state. If one becomes unavailable later, its last
known state stays in force.

## Examples

### A slow green pulse while there is unread mail

```yaml
triggers:
    - trigger: state
      entity_id: sensor.unread_mail
      to:
actions:
    - if:
          - condition: numeric_state
            entity_id: sensor.unread_mail
            above: 0
      then:
          - action: notification_light.start
            target:
                entity_id: sensor.desk_ring_showing
            data:
                event_id: unread_mail
                rgb_color: [0, 255, 0]
                effect: Pulse
                priority: low
      else:
          - action: notification_light.cancel
            target:
                entity_id: sensor.desk_ring_showing
            data:
                event_id: unread_mail
```

### A red flash for a water leak, at night too

```yaml
triggers:
    - trigger: state
      entity_id: binary_sensor.kitchen_leak
      to: "on"
actions:
    - action: notification_light.play
      target:
          entity_id: sensor.desk_ring_showing
      data:
          rgb_color: [255, 0, 0]
          effect: Fast pulse
          priority: critical
          duration: 10
```

### A list of what is going on

A Markdown card for a dashboard.

```yaml
type: markdown
content: |
    {% set ring = 'sensor.desk_ring_showing' %}
    **Ongoing**
    {% for event in state_attr(ring, 'ongoing') or [] %}
    - {{ event.event_id | replace('_', ' ') | capitalize }} · {{ event.priority }}
    {%- else %}
    Nothing
    {%- endfor %}

    **Waiting**
    {% for event in state_attr(ring, 'queue') or [] %}
    - {{ event.event_id | replace('_', ' ') | capitalize }} · {{ event.priority }}
    {%- else %}
    Nothing
    {%- endfor %}
```

## Translating

The texts are in `custom_components/notification_light/translations/`, a file per language. To add a language, copy
`en.json`, name it by the language's code and translate the values. A translation needs every key that `en.json` has.

| Language | State      |
| -------- | ---------- |
| English  | Up to date |
| Finnish  | Up to date |

## Development

Requires Python 3.14.

```
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
.venv/bin/ruff check .
```

| Path                           | What it contains                                             |
| ------------------------------ | ------------------------------------------------------------ |
| `__init__.py`                  | Setup                                                        |
| `config_flow.py`               | Adding a light, and its settings                             |
| `events.py`                    | Which event shows, by priority, queue and whether it's quiet |
| `controller.py`                | Telling the light, timing the one-offs and storing the rest  |
| `sensor.py`                    | The sensor, and what the actions do                          |
| `services.py`                  | The actions' fields                                          |
| `translations/<language>.json` | Home Assistant UI texts                                      |

## Contributing

Pull requests are welcome. Open them against the `dev` branch, where the work for the next release is collected.
`main` holds the latest release and moves only when a new one is made, so this README always describes the released
version.

## Support

Hey dude! Help me out for a couple of :beers: or a :coffee:!

<a href="https://www.buymeacoffee.com/jesmak"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-black.png" height="40" alt="Buy me a coffee"></a>

## License

MIT, see [LICENSE](LICENSE).

[settings]: #settings
[releases-shield]: https://img.shields.io/github/release/jesmak/notification_light.svg?style=for-the-badge
[release-date-shield]: https://img.shields.io/github/release-date/jesmak/notification_light?style=for-the-badge
[releases]: https://github.com/jesmak/notification_light/releases
[downloads-shield]: https://img.shields.io/github/downloads/jesmak/notification_light/total.svg?style=for-the-badge
[marketplace-shield]: https://img.shields.io/badge/Marketplace-Custom-orange.svg?style=for-the-badge
[marketplace]: https://my.home-assistant.io/redirect/marketplace_repository/?owner=jesmak&repository=notification_light&category=integration
[license-shield]: https://img.shields.io/github/license/jesmak/notification_light.svg?style=for-the-badge
