# Hardware

The page “Hardware” tells ReifeOS what is installed in the cabinet, and sets up the probes.

## Connections

The pins are the same as with Pi-Ager, so a Pi-Ager board fits without any change. The numbers
in the column “Pin” are those of the pin header on the Pi. Always connect things while the Pi is
switched off.

**Relays** (inputs of the relay board)

| Device | GPIO | Pin |
| --- | ---: | ---: |
| Heating | 3 | 5 |
| Cooling | 4 | 7 |
| Humidifier | 18 | 12 |
| Exhaust | 23 | 16 |
| Circulation | 24 | 18 |
| UV light | 25 | 22 |
| Light | 8 | 24 |
| Dehumidifier | 7 | 26 |

**Sensors and controls**

| Part | Connection on the Pi |
| --- | --- |
| Climate sensor and outside sensor (I2C) | SDA to pin 11 (GPIO 17), SCL to pin 13 (GPIO 27), 3.3 V to pin 1, ground to pin 9 |
| Meat probes, through an MCP3204 converter | CLK to pin 40, DOUT to pin 35, DIN to pin 38, CS to pin 36, 3.3 V to pin 17, ground to pin 39 |
| Scale 1, through an HX711 | DT to pin 29, SCK to pin 31, 3.3 V, ground |
| Scale 2, through an HX711 | DT to pin 19, SCK to pin 21, 3.3 V, ground |
| Nextion display | RX (yellow) to pin 8, TX (blue) to pin 10, 5 V to pin 2, ground to pin 6 |
| Door switch | Pin 15 and ground, for example pin 14 |
| Buzzer | Pin 33 and ground |
| UPS, battery low | Pin 23, reports by connecting to ground |
| Mains monitor, power out | Pin 37, reports by connecting to ground |
| Webcam | USB |

Connect the HX711 to 3.3 V, not to 5 V. Otherwise there are 5 V at the input of the Pi, and it
cannot take that.

The usual relay boards switch on when the Pi puts out 0 V. For a board that switches on at 3.3
V, see [Settings in the file](#settings-in-the-file).

## Installed components

![The list of installed components](../bilder/hardware.webp)

“Change” opens the list for editing:

<img src="../bilder/hardware-aendern.webp" alt="Changing the installed components" width="480">

| Field | What goes in |
| --- | --- |
| Climate sensor | The sensor in the cabinet: SHT3x, SHT4x, SHT85, AHT1x, AHT2x or AHT30. The address is nearly always the usual one. |
| Outside sensor | A second sensor outside. Either another one on the same connection with a different address, or a [MiThermometer over Bluetooth](#mithermometer-as-outside-sensor). |
| Meat probes | How many, counted from input 1 |
| Scales | None, one or two |
| Current sensor on the compressor | Takes up input 4 of the meat probes |
| Nextion display, webcam | On, if there is one |

“Save and restart” restarts ReifeOS. This takes about half a minute, and the control is off
meanwhile. If ReifeOS does not start with the new components, the old ones apply again, and the
page says what the reason was.

## Humidity correction

If a sensor always shows too much or too little humidity, a fixed value evens it out. You find
the difference with a tested hygrometer or with table salt: in a tight box, a small bowl of damp
salt brings the air to about 75 % after a few hours.

## MiThermometer as outside sensor

The Xiaomi MiThermometer 2 (LYWSD03MMC) sends its values over Bluetooth. For this it needs the
free firmware “ATC_MiThermometer” by pvvx with the advertising format **Custom**, just as for
Pi-Ager. Enter its name (`ATC_` and six characters) or its Bluetooth address.

“Outside sensor over Bluetooth” sets after how many minutes of silence ReifeOS reports a
failure. If the reception is poor and messages keep coming, a larger value helps. In any case
the control uses old values for two minutes at most.

## Meat probes

Choose the type of the probe for each input, for example Fantast, Inkbird, iGrill2 or
ThermoWorks. Every type has a curve of its own. With the wrong type the probe shows a wrong
value that may still look right. Next to the input you see what it measures now. To check it,
hold the probe in your hand: the value must slowly rise above 30 °C.

## Current sensor on the compressor

A current transducer (LEM HO 6-P) on the supply line of the compressor shows ReifeOS whether it
is really running. Choose the type here. From which current on it counts as running is set under
[Control](../nutzer/regelung.md#cooling).

## Door switch

<img src="../bilder/schalter.webp" alt="What the switch does with light and UV light" width="620">

A contact at the door can switch the light on and the UV light off while the door is open.
Depending on the contact, it is open or closed when the door is open. The top right shows what
it reports now: open the door, look, and then choose.

## Display

<img src="../bilder/display-firmware.webp" alt="State and firmware of the display" width="620">

What a Nextion display shows depends on the firmware in it. A new display needs it first.
ReifeOS recognises the model and offers what fits:

- **ReifeOS:** its [own pages](../nutzer/display.md) with large numbers. For models with K or T
  in their name, for example NX3224K028 and NX3224T028.
- **Classic Pi-Ager:** the pages of Pi-Ager. For models with F in their name there are only
  these.

“Put on the display” takes a few minutes. The display stays dark meanwhile, and the control
keeps running. Please do not switch the power off during this. You can go back to the other
firmware the same way at any time.

If the page says after an update that the firmware is from another version, put it on once more.

## Demo mode

The demo mode shows a simulated cabinet, for trying things out and for showing ReifeOS to
others. It gets a copy of the settings, programs and users. When you switch it off, all of that
is deleted, and everything goes on as it was before.

![A yellow notice on every page says that the demo mode is on](../bilder/demo.webp)

**Meanwhile the real cabinet is off:** it is neither controlled nor watched, and no messages
come. If something is hanging in it, do not switch on the demo mode.

## Settings in the file

A few rare settings are only in the file `/etc/reifeos/reifeos.toml` on the Pi, for example
`relays_active_low = false` for a relay board that switches on at 3.3 V, or the picture size of
the webcam. The file explains every line (in German). After a change:

```sh
sudo systemctl restart reifeos
```

For a relay board with 3.3 V you also have to replace `op,dh` by `op,dl` in
`/boot/firmware/config.txt`, in the line that begins with `gpio=3,4,7`. Otherwise all devices
are on for a moment when the Pi is switched on.
