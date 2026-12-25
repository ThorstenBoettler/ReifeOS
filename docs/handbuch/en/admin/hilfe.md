# Troubleshooting

## ReifeOS cannot be reached

One after the other:

1. **Is the Pi lit up?** After switching it on, wait a few minutes.
2. **Same network?** Phone or computer must be in the same WLAN as the Pi, not in the guest
   WLAN.
3. **Is the address complete?** `http://reifeos.local:8080`, with `http` (no s) and `:8080` at
   the end.
4. **Use the numbers instead of `.local`.** The IP address is in the router and on the
   [display](../nutzer/display.md) under “Mehr” (more).
5. **Hotspot?** If the Pi does not find its WLAN, it opens the emergency hotspot after ten
   minutes, if there is one. Before the first setup it is called “ReifeOS-Einrichtung” and comes
   after 90 seconds. Connect to it and open `http://10.42.0.1`.
6. **Power off and on again.** A running curing program goes on afterwards.
7. **Monitor and keyboard:** connect them to the Pi and [look into the log](#the-log) as
   described below.

The cabinet is still being controlled when the WLAN is gone.

## Forgotten password

Another admin gives you a new one under “Users”. If there is none, you can do it on the Pi, with
SSH or with a monitor and keyboard:

```sh
sudo -u reifeos reifeos password
```

If there are several users, add the name, for example `sudo -u reifeos reifeos password Anna`.
The command asks for the new password twice. Settings and data stay.

## Safe state

“All off (safe state)” means: the climate sensor has not answered three times in a row, or no
measurements come in at all any more. Without measurements ReifeOS cannot control anything. So
it rather switches everything off than goes on cooling or heating blindly.

- When measurements come in again, it goes on by itself.
- If it keeps happening, check the cable and plugs of the sensor, and try a short cable.
- After replacing it with another type, change the sensor under
  [Hardware](hardware.md#installed-components).
- If meat is hanging in the cabinet, keep it cool some other way meanwhile.

## Common questions

| What you see | What it usually is |
| --- | --- |
| All devices off, “Stopped” | Someone has stopped the control. “Start” it in the overview or on the display. |
| All devices off, “No settings” | The control is not [set up](../nutzer/regelung.md#setting-up-for-the-first-time) yet. |
| Yellow notice “Demo mode” | The [demo mode](hardware.md#demo-mode) is on, the real cabinet is off. |
| Cooling does not start although it is too warm | Wait a minute, the compressor is having a break. Otherwise look at the [switching points](../nutzer/regelung.md#switching-points): it only starts above the setpoint. |
| Temperature goes up and down every few hours | That is [defrosting](../nutzer/regelung.md#defrosting). It is normal. |
| Setpoints have changed by themselves | A curing program has begun its next phase. “Events” shows when. |
| Humidity stays too low | The water tank of the humidifier is empty, or the mode is “Cooling” |
| Humidity stays too high | A mode without dehumidifying, or the air outside is more humid than in the cabinet. Then only a dehumidifier helps. |
| Outside sensor fails again and again | Battery of the MiThermometer, or too far away. [More about it](hardware.md#mithermometer-as-outside-sensor) |
| Meat probe shows nothing | No type chosen or not plugged in, see [Hardware](hardware.md#meat-probes) |
| Scale shows nonsense | [Calibrate it](waagen-kalibrieren.md) |
| “No connection” only at the https address | [“Websockets Support”](fernzugriff.md#nginx-proxy-manager) is missing in the proxy |
| Display stays dark | Tap it. Otherwise check the cable and look under [Hardware](hardware.md#display) whether it is connected. |

## The log

“Events” > “Log” shows what ReifeOS writes down. “Warnings and errors only” hides the rest, “As
file” saves it. If you can no longer get into the interface, use the Pi:

```sh
systemctl status reifeos                 # is the service running?
journalctl -u reifeos -n 100             # the last 100 lines
journalctl -u reifeos -p warning         # warnings and errors only
```

## Reporting a bug

On [GitHub under “Issues”](https://github.com/ThorstenBoettler/ReifeOS/issues), in German or
English. This helps with finding it:

- the version (at the bottom left of the interface),
- what you did, what you expected and what happened instead,
- the time and the log as a file.

Please look through the log before you upload it: it can contain names of users and WLANs and
addresses from your network. Issues are public.
