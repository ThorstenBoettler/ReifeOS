# Overview

The overview shows the cabinet as it is right now. New values come every ten seconds, you do not
have to reload the page.

![The overview with numbers on its parts](../bilder/uebersicht.webp)

1. **Pages:** from here you go to history, programs and settings.
2. **State:** is the control running, and in which mode?
3. **Change setpoints:** mode, temperature and humidity.
4. **Stop** or **Start** the control.
5. **Temperature and humidity** in the cabinet, with the setpoints below.
6. **Devices:** a dark background means switched on. Cooling, heating, humidifier, dehumidifier,
   circulation, exhaust, light and UV light.
7. **Scales and meat probes** (“Probe 1” to “Probe 4”), if there are any.
8. **Outside sensor:** temperature and humidity outside the cabinet, and whether the air outside
   is drier than inside. Only then does venting help to dehumidify.
9. **Curing program:** day, phase, next change and when it is done.
10. **History** of the last hours or days, as on the page [History](verlauf.md).

## The state

| Shown | Meaning |
| --- | --- |
| Control running | All is well, ReifeOS is in control. |
| Defrosting | Cooling pauses so that the ice on the evaporator melts. This ends by itself. |
| Stopped | Someone has stopped the control. All devices are off. |
| Safe state | The climate sensor no longer answers. All devices are off until it measures again. [What to do then](../admin/hilfe.md#safe-state) |
| No settings | The control is not set up yet, see [Control](regelung.md#setting-up-for-the-first-time). |
| No connection | The browser does not reach the Pi. The cabinet is still being controlled. |

If a sensor fails, the battery of the UPS is low or the power is out, a notice at the top of the
page says so.

## Changing the setpoints

<img src="../bilder/sollwerte.webp" alt="The dialog “Change setpoints”" width="400">

“Change setpoints” opens mode, temperature and humidity. Next to every changed value you see the
old one. “Apply” makes it take effect at once.

If a curing program is running, it sets the values by its own plan again at the next phase
change. The dialog says when that is. If your change should last, switch on “Also save in phase
…”. Then the new value is in the program too.

## Stopping and starting

“Stop” asks once and then switches all devices off. A running curing program stops with it and
goes on from the same point after the start. ReifeOS keeps measuring and recording while
stopped. Light switched on by hand and the door switch keep working.

This is handy for loading or cleaning the cabinet. Do not forget to “Start” afterwards. Even
after a restart of the Pi the control stays stopped until someone starts it.

After the start, cooling waits one minute before it switches on. This protects the compressor.

## On a phone

On a phone the state, the values and “Change setpoints” are at the top, with the history below.
Tiles for devices, scales and probes take the place of the drawing.
