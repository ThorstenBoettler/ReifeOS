# Display at the cabinet

With a Nextion display you can operate the cabinet without getting your phone. The display knows
no users: whoever stands in front of it may do everything it offers. Its texts are in German
only, so their meaning is given here.

![The pages of the display: Start, Werte, Regelung, Mehr, light on, warning](../../bilder/display.webp)

| Page | What it shows |
| --- | --- |
| **Start** (home) | Temperature and humidity in large numbers, the setpoints, the running program with day and progress, and the devices below. A light background means switched on. |
| **Werte** (values) | Scales, meat probes, room and absolute humidity. “Weitere Werte” (more values) turns the page. |
| **Regelung** (control) | Change setpoints and mode, confirm with “Speichern” (save). Also “Anhalten” (stop) and “Starten” (start). |
| **Mehr** (more) | Address of the interface as a QR code, WLAN, version and when the display goes dark |

- **Licht** (light) is on every page. It stays on for ten minutes, a second press turns it off
  earlier.
- **While a curing program is running,** setpoints and mode cannot be changed on the display.
  Use the browser for that.
- **Dark:** after one minute without a touch the display goes dark. The first touch only lights
  it up and does nothing else. To change the time, press “Dunkel nach …” (dark after) under
  “Mehr”.
- **Red page:** something is wrong, for example the climate sensor does not answer or it is too
  warm. “Verstanden” (got it) closes it. A red line stays on the start page until it is over.

If the display looks different from the picture, it has the firmware of Pi-Ager. That works just
as well. An admin can change it under [Hardware](../admin/hardware.md#display).
