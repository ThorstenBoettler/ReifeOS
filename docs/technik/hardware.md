# Hardware

[Technische Dokumentation](README.md) › Hardware

ReifeOS benutzt dieselben Teile und dieselben Anschlüsse wie Pi-Ager. Ein vorhandener Schrank läuft
ohne Umverdrahten. Was eingebaut ist, steht in der [Konfiguration](betrieb.md#konfiguration) unter
`[hardware]` und lässt sich im Browser unter „Hardware“ ändern.

## Anschlussbelegung

![Stiftleiste des Raspberry Pi mit allen 40 Pins: Relais, Klimasensor, Waagen, MCP3204, Display, Schalter, USV, Netzwächter und Summer](bilder/anschlussbelegung.svg)

GPIO ist die Nummer im Prozessor, Pin die Stelle auf der Stiftleiste.

### Relais

| Relais | GPIO | Pin |
| --- | ---: | ---: |
| Heizung | 3 | 5 |
| Kühlung | 4 | 7 |
| Befeuchter | 18 | 12 |
| Abluft | 23 | 16 |
| Umluft | 24 | 18 |
| UV-Licht | 25 | 22 |
| Licht | 8 | 24 |
| Entfeuchter | 7 | 26 |

Die üblichen Relaismodule schalten bei 0 V ein. Ein Modul, das bei 3,3 V einschaltet, braucht
`relays_active_low = false`.

### Eingänge und Summer

| Anschluss | GPIO | Pin | Signal |
| --- | ---: | ---: | --- |
| Schalter, meist ein Türkontakt | 22 | 15 | 0 V heißt geschlossen |
| USV: Akku schwach | 11 | 23 | 0 V heißt schwach |
| Netzwächter: Strom weg | 26 | 37 | 0 V heißt Stromausfall |
| Summer | 13 | 33 | 3,3 V heißt an |

Die Eingänge haben den internen Widerstand des Pi nach 3,3 V. Ein Eingang ohne Kabel gilt deshalb als
offen beziehungsweise in Ordnung.

### Sensoren, Waagen und Display

| Teil | Leitung | GPIO | Pin |
| --- | --- | ---: | ---: |
| Klimasensor (I2C-Bus 3) | SDA | 17 | 11 |
| | SCL | 27 | 13 |
| Wandler MCP3204 (SPI-Bus 1) | CS | 16 | 36 |
| | DOUT (MISO) | 19 | 35 |
| | DIN (MOSI) | 20 | 38 |
| | CLK (SCLK) | 21 | 40 |
| Waage 1 (HX711) | DT | 5 | 29 |
| | SCK | 6 | 31 |
| Waage 2 (HX711) | DT | 10 | 19 |
| | SCK | 9 | 21 |
| Nextion-Display (UART) | RX des Displays | 14 | 8 |
| | TX des Displays | 15 | 10 |

> **3,3 V oder 5 V?** Klimasensor, MCP3204 und die HX711-Module gehören an 3,3 V. An 5 V kämen auf den
> Datenleitungen 5 V am Pi an, und das verträgt er nicht. Display und Relaismodul bekommen 5 V.

### Einstellungen in `config.txt`

Das [SD-Karten-Image](../../image/README.md) bringt sie mit. Wer Raspberry Pi OS selbst einrichtet,
ergänzt in `/boot/firmware/config.txt`:

```ini
[all]
dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27
dtoverlay=spi1-1cs,cs0_pin=16
enable_uart=1
dtoverlay=miniuart-bt
gpio=3,4,7,8,18,23,24,25=op,dh
```

- Die letzte Zeile hält alle Relais aus, bis der Dienst läuft. Bei einem Modul, das bei 3,3 V
  einschaltet, muss sie `op,dl` heißen.
- `dtparam=i2c_arm=on` und `dtparam=spi=on` dürfen **nicht** gesetzt sein. Sie würden GPIO 3 (Heizung)
  sowie GPIO 7 bis 11 (Relais, Waage 2, USV) belegen.

## Teile

### Klimasensoren

Ein Sensor misst im Schrank, ein zweiter auf Wunsch davor.

| Typ | `sensor_type` | Adresse |
| --- | --- | --- |
| Sensirion SHT3x | `sht3x` | 0x44 oder 0x45 |
| Sensirion SHT85 | `sht85` | 0x44 |
| Sensirion SHT4x | `sht4x` | 0x44, 0x45 oder 0x46 |
| ASAIR AHT1x | `aht1x` | 0x38 oder 0x39 |
| ASAIR AHT2x | `aht2x` | 0x38 |
| ASAIR AHT30 | `aht30` | 0x38 |

Der zweite Sensor kann auch ein **MiThermometer** über Bluetooth sein. Es braucht die Firmware von pvvx
mit dem Format „Custom“ und sendet von selbst, ReifeOS hört nur zu. Bleiben die Werte aus, meldet
ReifeOS das nach zwei Minuten (einstellbar).

Zu jedem Sensor lässt sich ein Feuchte-Offset speichern. Der Kern rechnet ihn auf jede Messung auf.

### Fleischfühler und Stromsensor

Bis zu vier Fühler (NTC) hängen am Wandler MCP3204 mit 12 Bit. Jeder bildet mit 47 kΩ einen
Spannungsteiler: der Widerstand von 3,3 V zum Kanal, der Fühler vom Kanal nach Masse. Aus dem
Widerstand rechnet ReifeOS mit drei Koeffizienten die Temperatur aus (Steinhart-Hart). 19 Typen sind
hinterlegt, `reifeos probes types` zeigt sie. An Kanal 4 kann statt eines Fühlers ein Stromwandler
LEM HO 6-P für die [Stromprüfung](regelung.md#stromprüfung-des-kompressors) hängen.

### Waagen

Bis zu zwei Wägezellen, jede mit einem HX711. Das Gewicht ist `Rohwert / Referenzwert − Nullpunkt`,
gefiltert über die letzten 20 Lesungen. Referenzwert und Nullpunkt entstehen beim Kalibrieren und
stehen in der [Datenbank](datenbank.md#calibrations). Tarieren und Kalibrieren geht im laufenden
Betrieb.

### Display

Ein Nextion-Touch-Display NX3224 an der seriellen Schnittstelle. Bei den Modellen mit K und T zeichnet
ReifeOS eigene Seiten, die F-Modelle zeigen die von Pi-Ager. Die passende Firmware spielt man im
Browser unter „Hardware“ auf. Mehr dazu im Kapitel
[Oberfläche](oberflaeche.md#display-am-schrank).

### Webcam

Eine USB-Webcam, die JPEG-Bilder liefert. ReifeOS öffnet sie nur für das einzelne Bild, über die
Kamera-Schnittstelle von Linux (V4L2). Für eine Timelapse nimmt es in festen Abständen ein Bild auf
und schaltet dafür kurz das Licht an.

## Schnittstellen im Code

[`hardware/interfaces.py`](../../backend/src/reifeos/hardware/interfaces.py) beschreibt, was der Kern
von der Hardware braucht: Klimasensor, Relais, Eingänge, Summer, Fühler, Stromsensor, Waagen, Display
und Webcam. Der Rest des Dienstes kennt nur diese Beschreibung.
[`factory.py`](../../backend/src/reifeos/hardware/factory.py) setzt nach der Konfiguration die
passenden Teile ein.

| Teil | Treiber | Zugriff |
| --- | --- | --- |
| Relais, Eingänge, Summer | `gpio.py` | libgpiod |
| Klimasensoren | `climate.py`, `i2c.py` | `/dev/i2c-3` |
| Fühler, Stromsensor | `mcp3204.py`, `spi.py` | `/dev/spidev1.0` |
| Waagen | `hx711.py` | libgpiod |
| Display | `nextion.py`, `serial.py` | `/dev/serial0` |
| MiThermometer | `mithermometer.py` | BlueZ über D-Bus |
| Webcam | `webcam.py`, `v4l2.py` | `/dev/video*` |

## Simulator

Mit `backend = "simulator"` läuft der ganze Dienst ohne Schrank, am PC oder auf dem Pi. Der simulierte
Schrank reagiert auf die Relais: Die Kühlung kühlt, der Befeuchter befeuchtet, das Fleisch verliert
Gewicht. Mit `speed` läuft die Zeit schneller. `reifeos simulate` löst im laufenden Betrieb Fehler aus,
etwa einen Stromausfall oder einen Befeuchter ohne Wirkung.

Einzelne echte Teile lassen sich dazunehmen: Relais (`gpio_relays`), Display (`real_display`),
MiThermometer (`real_mithermometer`) und Webcam (`real_camera`).

Der **Demo-Modus** (`demo = true`, im Browser unter „Hardware“) ist der Simulator zum Vorführen auf
einem fertig eingerichteten Pi. Er arbeitet mit einer eigenen Kopie der Daten. Der echte Schrank wird
so lange nicht geregelt, seine Relais sind aus.
