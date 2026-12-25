# Control

The page “Control” holds everything by which ReifeOS runs the cabinet. For everyday use [“Change
setpoints” in the overview](uebersicht.md#changing-the-setpoints) is enough. This is about the
details. Viewers do not see this page.

<img src="../bilder/regelung.webp" alt="The page “Control” with a change that is not saved yet" width="640">

What is changed but not saved yet appears in a bar at the bottom. “Save” makes it take effect at
once, without a restart. “Discard” brings the old values back. Every field that needs an
explanation has one below it.

## Setting up for the first time

On a freshly installed Pi all devices are off until the control is set up. Every section has the
button “Set up with defaults” for this. These are the values of a new Pi-Ager: automatic with
humidifying and dehumidifying, 20 °C, 80 %.

Please go through them before any meat goes into the cabinet:

- **UV light and circulation** run all the time by default.
- **The limits** are 0 °C and 35 °C. That is far away from any curing. Better set them a few
  degrees below and above your own setpoint.

## Mode and setpoints

| Mode | Cool | Heat | Humidify | Dehumidify |
| --- | :---: | :---: | :---: | :---: |
| Cooling | yes | no | no | no |
| Cooling with humidifying | yes | no | yes | no |
| Heating with humidifying | no | yes | yes | no |
| Automatic with humidifying | yes | yes | yes | no |
| Automatic with humidifying and dehumidifying | yes | yes | yes | yes |

The temperature setpoint goes from -11 to 70 °C, the humidity setpoint from 0 to 95 %. In the
mode “Cooling” the humidity is only shown, not controlled.

If a curing program is running, it sets the mode, the setpoints and the times of circulation and
exhaust by its own plan again at the next phase change. When saving you can also put the change
into the running phase.

## Circulation and exhaust

Both fans run in turns: on for a while, then a pause. Pause 0 means always on, running time 0
means off.

Apart from that, the circulation always runs while the cabinet cools, heats or humidifies. The
exhaust also starts when the cabinet has to dehumidify.

## Switching points

A device does not switch exactly at the setpoint, but some way above and below it. Otherwise it
would go on and off all the time. This distance is called hysteresis.

An example with the defaults: setpoint 16 °C, primary hysteresis 1.6 °C, cooling offset 0.5 °C.
Cooling goes on at 17.3 °C and off again at 15.7 °C. So one half of the hysteresis lies above
and one half below, and the offset moves both points.

- **Primary hysteresis:** for the cooler, in “Heating with humidifying” for the heater.
- **Secondary hysteresis:** for the heater in the two automatic modes. If it is colder outside
  than the setpoint, cooler and heater swap roles. This needs an outside sensor.
- **Humidifier hysteresis and dehumidifier hysteresis:** the same for the humidity.
- **Offsets by setpoint:** every cabinet goes on cooling and heating for a while after switching
  off. The tables even this out for each temperature setpoint. They also hold how long the
  humidifier waits after cooling and how long the dehumidifier keeps running.

If the temperature swings too far, make the primary hysteresis smaller. If the compressor then
switches too often, make it larger again. Change only one value at a time and watch in the
[history](verlauf.md) for a day what happens.

## Dehumidifying and outside air

- **Dehumidify with:** exhaust only, exhaust and dehumidifier, or dehumidifier only.
- **Check the outside air before venting:** the exhaust only runs if the air outside is drier
  than in the cabinet. What counts is how much water is really in the air, in grams per cubic
  metre. This needs an outside sensor.

## Cooling

The “Cooler switch-on delay” keeps the compressor off for a while after it has switched off,
usually one minute. This protects it, please do not set it to 0.

**Compressor check** needs a current sensor on its supply line. ReifeOS then reports when the
compressor should run but draws no current, and also when it runs although it should be off.

## Defrosting

Below about 8 °C ice forms on the evaporator. That is why ReifeOS defrosts at regular intervals:
cooling off, heating on, until the cabinet is a few degrees warmer than the setpoint. The
default is every 6 hours, up to 4 °C above the setpoint, and only with setpoints below 8 °C.

In the history you see this as regular spikes. That is normal.

## Light and UV light

Both have three modes: “Off”, “Alternating” (on for a while, then a pause) and “Daily from a
time” for a set duration. “UV light enabled” switches the UV light off for a while without
changing its times. If you like, the circulation runs along while it is on.

UV light harms eyes and skin. A door contact can switch it off when the door opens, see [Door
switch](../admin/hardware.md#door-switch).

## Monitoring

| Setting | Effect |
| --- | --- |
| Low and high temperature limit | Below or above there is an alarm. What counts is the mean of the last 40 minutes, so that an open door sets off no alarm. |
| Hysteresis of the limits | How far the temperature must be back before a new alarm can come |
| Monitor the humidifier | Warns if the humidity stays too low although the cabinet humidifies. Usually the water tank is empty. |
| Shut the Raspberry Pi down when the battery is almost empty | Only with a UPS that reports this |

An alarm is always listed under [Events](ereignisse.md). For it to reach your phone too, an
admin has to set up the [notifications](../admin/benachrichtigungen.md).
