# Hardware

Die Seite „Hardware“ sagt ReifeOS, was im Schrank eingebaut ist, und stellt die Fühler ein.

## Anschlüsse

Die Belegung ist dieselbe wie bei Pi-Ager, eine Pi-Ager-Platine passt also ohne Änderung. Die
Zahlen in der Spalte „Pin“ sind die Nummern der Stiftleiste am Pi. Immer bei ausgeschaltetem Pi
anschließen.

**Relais** (Eingänge des Relaismoduls)

| Gerät | GPIO | Pin |
| --- | ---: | ---: |
| Heizung | 3 | 5 |
| Kühlung | 4 | 7 |
| Befeuchter | 18 | 12 |
| Abluft | 23 | 16 |
| Umluft | 24 | 18 |
| UV-Licht | 25 | 22 |
| Licht | 8 | 24 |
| Entfeuchter | 7 | 26 |

**Fühler und Bedienung**

| Teil | Anschluss am Pi |
| --- | --- |
| Klimasensor und Außensensor (I2C) | SDA an Pin 11 (GPIO 17), SCL an Pin 13 (GPIO 27), 3,3 V an Pin 1, Masse an Pin 9 |
| Fleischfühler, über einen Wandler MCP3204 | CLK an Pin 40, DOUT an Pin 35, DIN an Pin 38, CS an Pin 36, 3,3 V an Pin 17, Masse an Pin 39 |
| Waage 1, über einen HX711 | DT an Pin 29, SCK an Pin 31, 3,3 V, Masse |
| Waage 2, über einen HX711 | DT an Pin 19, SCK an Pin 21, 3,3 V, Masse |
| Nextion-Display | RX (gelb) an Pin 8, TX (blau) an Pin 10, 5 V an Pin 2, Masse an Pin 6 |
| Türschalter | Pin 15 und Masse, zum Beispiel Pin 14 |
| Summer | Pin 33 und Masse |
| USV, Batterie schwach | Pin 23, meldet mit Masse |
| Netzwächter, Strom weg | Pin 37, meldet mit Masse |
| Webcam | USB |

Den HX711 an 3,3 V anschließen, nicht an 5 V. Sonst liegen am Eingang des Pi 5 V an, und das
verträgt er nicht.

Die üblichen Relaismodule schalten ein, wenn der Pi 0 V ausgibt. Für ein Modul, das bei 3,3 V
einschaltet, siehe [Einstellungen in der Datei](#einstellungen-in-der-datei).

## Verbaute Komponenten

![Die Liste der verbauten Komponenten](../bilder/hardware.webp)

„Ändern“ öffnet die Liste zum Bearbeiten:

<img src="../bilder/hardware-aendern.webp" alt="Verbaute Komponenten ändern" width="480">

| Feld | Was hineingehört |
| --- | --- |
| Klimasensor | Der Sensor im Schrank: SHT3x, SHT4x, SHT85, AHT1x, AHT2x oder AHT30. Die Adresse ist fast immer die übliche. |
| Außensensor | Ein zweiter Sensor außerhalb. Entweder ein weiterer am selben Anschluss mit anderer Adresse oder ein [MiThermometer über Bluetooth](#mithermometer-als-außensensor). |
| Fleischfühler | Wie viele, gezählt ab Eingang 1 |
| Waagen | Keine, eine oder zwei |
| Stromsensor am Kompressor | Belegt Eingang 4 der Fleischfühler |
| Nextion-Display, Webcam | Ein, wenn vorhanden |

„Speichern und neu starten“ startet ReifeOS neu. Das dauert etwa eine halbe Minute, so lange ist
die Regelung aus. Startet ReifeOS mit den neuen Komponenten nicht, gelten die alten wieder, und
die Seite sagt, woran es lag.

## Feuchte-Korrektur

Zeigt ein Sensor dauerhaft zu viel oder zu wenig Feuchte an, gleicht ein fester Wert das aus.
Den Unterschied findet man mit einem geprüften Hygrometer oder mit Kochsalz: Ein Schälchen
feuchtes Salz stellt in einer dichten Dose nach einigen Stunden rund 75 % ein.

## MiThermometer als Außensensor

Das Xiaomi MiThermometer 2 (LYWSD03MMC) funkt seine Werte über Bluetooth. Es braucht dafür die
freie Firmware „ATC_MiThermometer“ von pvvx mit dem Sendeformat **Custom**, genau wie für
Pi-Ager. Eingetragen wird sein Name (`ATC_` und sechs Zeichen) oder seine Bluetooth-Adresse.

Unter „Außensensor über Bluetooth“ steht, nach wie vielen Minuten Funkstille ReifeOS den Ausfall
meldet. Ist der Empfang schlecht und kommen ständig Meldungen, hilft ein größerer Wert. Geregelt
wird mit alten Werten trotzdem höchstens zwei Minuten.

## Fleischfühler

Je Eingang den Typ des Fühlers wählen, zum Beispiel Fantast, Inkbird, iGrill2 oder ThermoWorks.
Jeder Typ hat eine eigene Kennlinie. Mit dem falschen Typ zeigt der Fühler einen falschen Wert
an, der richtig aussehen kann. Neben dem Eingang steht, was er gerade misst. Zur Probe den
Fühler in die Hand nehmen: Der Wert muss langsam auf über 30 °C steigen.

## Stromsensor am Kompressor

Ein Stromwandler (LEM HO 6-P) in der Zuleitung des Kompressors zeigt ReifeOS, ob er wirklich
läuft. Hier wählt man den Typ. Ab welchem Strom er als laufend gilt, steht unter
[Regelung](../nutzer/regelung.md#kühlung).

## Türschalter

<img src="../bilder/schalter.webp" alt="Was der Schalter mit Licht und UV-Licht macht" width="620">

Ein Kontakt an der Tür kann das Licht einschalten und das UV-Licht ausschalten, solange die Tür
offen ist. Je nach Kontakt ist er bei offener Tür offen oder geschlossen. Oben rechts steht, was
er gerade meldet: Tür öffnen, nachsehen und danach auswählen.

## Display

<img src="../bilder/display-firmware.webp" alt="Zustand und Firmware des Displays" width="620">

Was ein Nextion-Display anzeigt, hängt von der Firmware darin ab. Ein neues Display braucht sie
zuerst. ReifeOS erkennt das Modell und bietet an, was dazu passt:

- **ReifeOS:** die [eigenen Seiten](../nutzer/display.md) mit großen Zahlen. Für Modelle mit K
  oder T im Namen, zum Beispiel NX3224K028 und NX3224T028.
- **Classic Pi-Ager:** die Seiten von Pi-Ager. Für Modelle mit F im Namen gibt es nur diese.

„Aufs Display spielen“ dauert einige Minuten. Das Display bleibt so lange dunkel, die Regelung
läuft weiter. Bitte den Strom dabei nicht abschalten. Zurück zur anderen Firmware geht es
jederzeit auf demselben Weg.

Meldet die Seite nach einem Update, dass die Firmware aus einer anderen Version ist, einmal neu
aufspielen.

## Demo-Modus

Der Demo-Modus zeigt einen simulierten Schrank, zum Ausprobieren und Vorführen. Er bekommt eine
Kopie der Einstellungen, Programme und Benutzer. Beim Ausschalten wird alles daraus gelöscht,
und es geht mit dem Stand von vorher weiter.

![Ein gelber Hinweis auf jeder Seite sagt, dass der Demo-Modus läuft](../bilder/demo.webp)

**So lange ist der echte Schrank aus:** Er wird weder geregelt noch überwacht, und es kommen
keine Nachrichten. Hängt etwas darin, den Demo-Modus nicht einschalten.

## Einstellungen in der Datei

Ein paar seltene Einstellungen stehen nur in der Datei `/etc/reifeos/reifeos.toml` auf dem Pi,
zum Beispiel `relays_active_low = false` für ein Relaismodul, das bei 3,3 V einschaltet, oder
die Bildgröße der Webcam. Jede Zeile ist in der Datei erklärt. Nach einer Änderung:

```sh
sudo systemctl restart reifeos
```

Bei einem Relaismodul für 3,3 V muss zusätzlich in `/boot/firmware/config.txt` in der Zeile, die
mit `gpio=3,4,7` beginnt, `op,dh` durch `op,dl` ersetzt werden. Sonst sind beim Einschalten des
Pi kurz alle Geräte an.
