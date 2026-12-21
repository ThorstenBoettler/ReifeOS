# Prüfen am Test-Pi (ab Phase 2)

Jeder Hardware-Schritt aus Phase 2 endet mit einer Prüfung am Test-Pi. Hier steht, was
dafür angeschlossen wird und welche Befehle zu welchem Ergebnis führen sollen. Vorher
immer den aktuellen Stand aufspielen (im Hauptordner des Repositorys am Mac):

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Am Test-Pi hängt nur Niederspannung. Es wird kein Gerät mit 230 V angeschlossen, die
LEDs auf dem Relaismodul zeigen, was geschaltet wird.

## 2.1 Relais und GPIO

### Anschließen

Pi ausschalten, dann das Relaismodul so verbinden wie im Schrank:

| Relais      | GPIO | Pin am Pi |
| ----------- | ---: | --------: |
| Heizung     |    3 |         5 |
| Kühlung     |    4 |         7 |
| Befeuchter  |   18 |        12 |
| Abluft      |   23 |        16 |
| Umluft      |   24 |        18 |
| UV-Licht    |   25 |        22 |
| Licht       |    8 |        24 |
| Entfeuchter |    7 |        26 |

Die Stromversorgung des Moduls wie im Schrank, meist `VCC` an Pin 2 (5 V) und `GND` an
Pin 6. Die Tabelle zeigt auch `reifeos relay list` am Pi. Die üblichen Module schalten
bei 0 V ein, so wie bei Pi-Ager. Ein Modul, das bei 3,3 V einschaltet, braucht in
`/etc/reifeos/reifeos.toml` unter `[hardware]` die Zeile `relays_active_low = false`.

### Startzustand festlegen (einmalig)

Damit kein Relais anzieht, solange der Pi startet, setzt die Firmware die Relais-Pins
wenige Sekunden nach dem Einschalten auf „aus“. Ohne diese Einstellung hängen die Pins
von Befeuchter, Abluft, Umluft und UV-Licht bis zum ersten `reifeos relay` nur an einem
schwachen Pull-down des Pi, und das ist bei einem Modul, das bei 0 V einschaltet, kein
sicherer Zustand. Pi-Ager setzt das nicht. Wer den Test-Pi nach
[Einrichtung](einrichtung.md) vor Schritt 2.1 aufgesetzt hat, ergänzt die Zeile einmal:

```sh
echo 'gpio=3,4,7,8,18,23,24,25=op,dh' | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

`op,dh` heißt Ausgang mit 3,3 V, also aus. Bei `relays_active_low = false` muss es
`op,dl` sein.

### Prüfen

```sh
ssh -t pi@reifeos-test.local

reifeos relay list                 # Belegung, ohne etwas zu schalten
reifeos relay test                 # jedes Relais nacheinander 2 s an
reifeos relay on cooling           # Kühlung an, bis Ctrl+C
reifeos relay on heating uv --for 10
```

Erwartet:

- Beim Einschalten des Pi und während er startet, klickt kein Relais.
- Nach `reifeos relay` bleiben alle Relais aus, auch wenn der Befehl beendet ist.
- `reifeos relay test` lässt jede LED einmal aufleuchten, in der Reihenfolge der Ausgabe,
  und es leuchtet nie mehr als eine.
- Bei `reifeos relay on ...` leuchten genau die genannten Relais, nach Ctrl+C oder nach
  `--for` sind alle aus. Die Ausgabe endet mit „Alle Relais aus.“

**Fertig, wenn:** Jedes Relais lässt sich am Test-Pi gezielt schalten.

Falls ein Relais beim Start kurz anzieht, falsch herum schaltet oder `reifeos relay`
einen Fehler meldet, die Ausgabe in den Thread kopieren.

Ohne Relaismodul lässt sich das an den Pins selbst prüfen: In einer SSH-Sitzung
`reifeos relay on cooling` laufen lassen und in einer zweiten
`pinctrl get 3,4,7,8,18,23,24,25` aufrufen. Bei Modulen, die bei 0 V einschalten, zeigt
ein eingeschaltetes Relais `lo` und ein ausgeschaltetes `hi`.

## 2.2 Klimasensoren

### Anschließen

Der Klimasensor hängt seit der [Einrichtung](einrichtung.md) am I2C-Bus 3 (Pins 1, 9, 11
und 13). `ls /dev/i2c-3` muss die Datei zeigen (die Installation lädt dafür das
Kernelmodul `i2c-dev`), und `i2cdetect -y 3` zeigt den Sensor, ein SHT3x unter `44`.

In `/etc/reifeos/reifeos.toml` steht unter `[hardware]`, welcher Sensor es ist. Ohne
Eintrag gilt ein SHT3x an Adresse 0x44 auf Bus 3, also das, was bei Pi-Ager „SHT3x“ heißt.
Ein anderer Sensor bekommt eine Zeile wie `sensor_type = "sht4x"` (Typen und Adressen
stehen in den Kommentaren der [Vorlage](../backend/deploy/reifeos.toml)).

### Sensor ablesen

```sh
ssh -t pi@reifeos-test.local

reifeos sensor            # einmal ablesen
reifeos sensor --watch    # alle 2 s, Ende mit Ctrl+C
```

Erwartet: Temperatur und Feuchte wie im Raum, z. B. `Innen  SHT3x an 0x44 (I2C-Bus 3):
21,3 °C   48,2 %`. Wer den Sensor bei `--watch` kurz anhaucht, sieht die Feuchte steigen.

### Dienst mit echter Hardware und abgezogener Sensor

Den Dienst auf echte Hardware umstellen: in `/etc/reifeos/reifeos.toml` unter
`[hardware]` die Zeile `backend = "simulator"` in `backend = "raspberry_pi"` ändern.

```sh
sudo nano /etc/reifeos/reifeos.toml      # backend = "raspberry_pi"
sudo systemctl restart reifeos
journalctl -u reifeos -f                 # Log mitlesen, Ende mit Ctrl+C
```

Der Dienst startet und schaltet alle Relais aus. Solange der Sensor liefert, schreibt
er mit `log_level = "INFO"` nichts weiter ins Log.

Dann den Stecker des Sensors abziehen (die Stromversorgung des Pi bleibt an). Nach etwa
30 Sekunden (drei Messungen im Abstand von 10 s) erscheinen:

```text
Reading climate failed: SHT3x an 0x44 (I2C-Bus 3) antwortet nicht. Kabel und Adresse prüfen.
Event sensor_failed: SHT3x an 0x44 (I2C-Bus 3) antwortet nicht. ...
Event safe_state_entered:  {'reasons': ['climate_sensor_failed']}
```

Der Dienst läuft weiter (`systemctl status reifeos` zeigt `active (running)`). Den Sensor
wieder anstecken: Bei der nächsten Messung folgen `Event sensor_recovered` und
`Event safe_state_left`.

Solange der Dienst mit `backend = "raspberry_pi"` läuft, gehören ihm die Relais.
`reifeos relay` geht dann erst nach `sudo systemctl stop reifeos`.

**Fertig, wenn:** Der Test-Pi zeigt plausible Werte, und ein abgezogener Sensor löst einen
Alarm aus statt eines Absturzes.

## 2.3 Regelung von Temperatur und Feuchte

Ob die Regelung richtig schaltet, prüfen die automatischen Tests: In jeder Betriebsart
trifft sie dieselben Entscheidungen wie Pi-Agers Originalcode, und im Simulator hält sie
die Sollwerte. Am Test-Pi geht es darum, dass die eigenen Pi-Ager-Einstellungen ankommen
und der Dienst damit regelt. Dafür läuft der Dienst mit dem Simulator, ein Sensor ist
nicht nötig.

### Einstellungen aus Pi-Ager übernehmen

Die Kopie der Pi-Ager-Datenbank aus [Schritt 0.3](einrichtung.md) auf den Test-Pi
kopieren (am Mac) und dort importieren:

```sh
scp kopie.sqlite3 pi@reifeos-test.local:/tmp/pi-ager.sqlite3
ssh -t pi@reifeos-test.local

sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos climate
```

`reifeos climate` zeigt, womit der Dienst regeln wird. Mit den Einstellungen aus dem
Schrank (Stand der Kopie vom 21.12.2026):

```text
Regelung (Quelle: ReifeOS)
  Betriebsart     0 Kühlen
  Sollwerte       7,0 °C, 75 %
  Kühlung         ein ab 8,0 °C, aus bei 7,0 °C
  Heizung         bleibt aus
  Befeuchter      bleibt aus
  Entfeuchten     bleibt aus
  Umluft          läuft mit Kühlung, Heizung und Befeuchter
  Feuchte-Offset  innen 0,0 %, außen 0,0 %
```

Die Werte müssen zu dem passen, was Pi-Ager auf der Einstellungsseite zeigt.

### Dienst regeln lassen

In `/etc/reifeos/reifeos.toml` unter `[hardware]` muss `backend = "simulator"` stehen
(nach der Prüfung von 2.2 steht dort vielleicht noch `raspberry_pi`). Damit es nicht eine
halbe Stunde dauert, bis der simulierte Schrank von 20 °C auf 7 °C abgekühlt ist, unter
`[simulator]` den Zeitraffer einschalten: `speed = 60`, eine Minute ist dann eine
simulierte Stunde.

```sh
sudo nano /etc/reifeos/reifeos.toml      # backend = "simulator", speed = 60
sudo systemctl start reifeos
journalctl -u reifeos -f                 # Log mitlesen, Ende mit Ctrl+C
```

Erwartet, gleich nach dem Start:

```text
Climate control: mode 0, 7.0 °C, 75 % (settings from ReifeOS)
Relay cooling on (control)
Relay circulation_fan on (control)
```

Nach etwa 40 Sekunden folgen `Relay cooling off (control)` und `Relay circulation_fan
off (control)`, danach schaltet die Kühlung etwa jede halbe Minute wieder ein und aus.
Im Zeitraffer liegen zwischen zwei Messungen zehn simulierte Minuten, deshalb schwingt
die Temperatur dabei weiter als im echten Schrank. Zum Schluss `speed` wieder auf `1.0`
setzen und den Dienst neu starten.

**Fertig, wenn:** Für jede Betriebsart liefert die neue Funktion bei gleichen Eingaben
dieselben Schaltentscheidungen wie das Original (Tests in der CI), und der Simulator hält
die Sollwerte.

## 2.4 Lüftung, Licht und UV

Dass die Timer wie bei Pi-Ager schalten, prüfen die automatischen Tests: Mit laufenden
Timern schaltet jeder Durchlauf alle Relais wie Pi-Agers Originalcode, auch wenn sich
Einstellungen ändern. Am Test-Pi geht es darum, dass die Relais im eingestellten Takt
schalten. Ein Sensor ist dafür nicht nötig: Der Dienst läuft mit dem Simulator und
schaltet die echten Relais am GPIO mit.

### Einstellungen neu übernehmen

Der Import nimmt seit diesem Schritt auch die Timer mit und ob das UV-Licht pausiert ist.
Deshalb die Kopie aus 2.3 noch einmal importieren:

```sh
ssh -t pi@reifeos-test.local
sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos climate
```

Liegt die Kopie nicht mehr unter `/tmp` (nach einem Neustart des Pi ist sie weg), wie in
2.3 noch einmal mit `scp` hinüberkopieren. Mit den Einstellungen aus dem Schrank stehen
jetzt unter den Schaltpunkten auch die Timer:

```text
  Umluft          läuft mit Kühlung, Heizung und Befeuchter; Timer: immer an
  Abluft          Timer: aus
  UV-Licht        pausiert, bleibt aus (Timer: immer an)
  Licht           aus
```

Das muss zu Pi-Ager passen: auf der Einstellungsseite Umluft mit 0 Minuten Pause, Abluft
mit 0 Minuten Laufzeit, auf der Konfigurationsseite UV-Licht und Licht, und auf der
Admin-Seite „UV-Licht manuell aus“.

### Takt einstellen und Relais beobachten

Zum Beobachten kurze Takte setzen: Abluft 30 Sekunden an und 60 Sekunden Pause, Licht
20 Sekunden an und 40 Sekunden aus. Die Werte stehen in Sekunden.

```sh
sudo -u reifeos reifeos settings set timers '{"exhaust": {"on_s": 30, "off_s": 60}, "light": {"mode": 1, "on_s": 20, "off_s": 40}}'
```

In `/etc/reifeos/reifeos.toml` muss `backend = "simulator"` stehen, unter `[simulator]`
`speed = 1.0` (der Takt soll in echten Sekunden laufen) und neu `gpio_relays = true`:

```sh
sudo nano /etc/reifeos/reifeos.toml      # [simulator]: speed = 1.0, gpio_relays = true
sudo systemctl start reifeos
journalctl -u reifeos -f                 # Log mitlesen, Ende mit Ctrl+C
```

Erwartet, gleich nach dem Start:

```text
Relay cooling on (control)
Relay circulation_fan on (control)
Relay exhaust_fan on (control)
Relay light on (control)
```

Danach geht das Licht nach 20 Sekunden aus und nach weiteren 40 wieder an, die Abluft nach
30 Sekunden aus und nach etwa 70 wieder an. Die Timer schauen wie bei Pi-Ager einmal pro
Messrunde (alle 10 Sekunden) auf die Uhr, deshalb dauert die Pause der Abluft eine Runde
länger, der Lauf danach eine Runde kürzer. Kühlung und Umluft bleiben an, weil der
simulierte Schrank in den drei Minuten nicht auf 7 °C kommt.

Am GPIO lässt sich das in einer zweiten SSH-Sitzung auch ohne Relaismodul sehen, Licht
ist GPIO 8, Abluft GPIO 23:

```sh
watch -n 1 pinctrl get 8,23
```

`lo` heißt Relais an (das Modul schaltet bei 0 V), `hi` aus. Mit Relaismodul zeigen es
die LEDs.

### Zurückstellen

Der erneute Import stellt die Timer wieder auf die Werte aus dem Schrank:

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo systemctl start reifeos
```

`gpio_relays = true` kann stehen bleiben, solange kein anderes Programm die Relais
braucht. Für `reifeos relay` den Dienst vorher stoppen.

**Fertig, wenn:** Die Timer-Tests sind grün (CI) und die Relais am Test-Pi schalten im
eingestellten Takt.

## 2.5 Abtauen und Kompressorschutz

Dass Abtauen, Einschaltverzögerung und Stromprüfung wie bei Pi-Ager ablaufen, prüfen die
automatischen Tests: ein ganzer Abtauzyklus und ein ausgefallener Kompressor im
simulierten Schrank, Durchlauf für Durchlauf gegen Pi-Agers Originalcode, samt den
gemeldeten Ereignissen. Am Test-Pi geht es darum, beides im Log zu sehen. Wieder ohne
Sensor, mit dem Simulator im Zeitraffer.

### Einstellungen neu übernehmen

Der Import nimmt seit diesem Schritt auch die Einschaltverzögerung, das Abtauen und die
Stromüberwachung mit. Außerdem stellt er die Test-Takte aus 2.4 zurück:

```sh
ssh -t pi@reifeos-test.local
sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos climate
```

Mit den Einstellungen aus dem Schrank stehen jetzt diese Zeilen da:

```text
  Kühlung         ein ab 8,0 °C, aus bei 7,0 °C, danach mindestens 60 s aus
  ...
  Abtauen         alle 6 h bis 11,0 °C: Kühlung aus, Heizung an, Umluft an
  Stromprüfung    aus
```

Das muss zu Pi-Ager passen: auf der Konfigurationsseite die Verzögerung der Kühlung, auf
der Admin-Seite das Abtauen (Offset 4 °C, Zyklus 6 Stunden, Umluft und Abtauen aktiv)
und die Stromüberwachung (aus, weil im Schrank kein Stromsensor steckt).

### Abtauen im Zeitraffer

Damit das Abtauen nicht erst nach sechs Stunden kommt: Zyklus auf eine Stunde, der
Simulator zehnmal so schnell und eine Messrunde pro Sekunde. Dann ist jede Runde wie
gewohnt 10 simulierte Sekunden lang, und eine Stunde vergeht in sechs Minuten.

```sh
sudo -u reifeos reifeos settings set defrost '{"cycle_hours": 1}'
sudo nano /etc/reifeos/reifeos.toml
#   [hardware]   current_sensor = true
#   [simulator]  speed = 10.0
#   [core]       measure_interval_s = 1.0
sudo systemctl start reifeos
journalctl -u reifeos -f
```

Erwartet:

- Nach etwa 6 Sekunden `Relay cooling on (control)`. Der Kompressor wartet nach dem Start
  die 60 simulierten Sekunden ab, er könnte vor dem Neustart noch gelaufen sein.
- Danach schaltet die Kühlung im Takt, und nach jedem Aus bleibt sie mindestens 6
  Sekunden aus.
- Nach etwa 6 Minuten:

  ```text
  Relay cooling off (control)
  Relay heating on (control)
  Event defrost_started: Abtauen bis 11,0 °C {'temperature': ..., 'until': 11.0}
  ```

- Etwa eine Minute später:

  ```text
  Relay cooling on (control)
  Relay heating off (control)
  Event defrost_stopped: Abtauen beendet bei 11,1 °C {'temperature': ...}
  ```

Mit `gpio_relays = true` aus 2.4 lässt sich das in einer zweiten SSH-Sitzung auch an den
Pins sehen (Heizung GPIO 3, Kühlung GPIO 4, Umluft GPIO 24, `lo` heißt an):

```sh
watch -n 1 pinctrl get 3,4,24
```

### Ausgefallener Kompressor

Jetzt fällt der simulierte Kompressor aus: Das Relais ist an, aber er läuft nicht, es
fließt kein Strom und der Schrank wird warm. Dafür die Stromprüfung einschalten (im
Schrank ist sie aus) und den Fehler in der Konfiguration setzen:

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos settings set compressor_check '{"active": true}'
sudo nano /etc/reifeos/reifeos.toml      # [simulator]: compressor_fault = "no_start"
sudo systemctl start reifeos
journalctl -u reifeos -f
```

Erwartet, etwa 10 Sekunden nach dem Start, als Fehler im Log:

```text
Event compressor_not_running: Kühlung seit drei Durchläufen ein, aber nur 0,00 A: der Kompressor läuft nicht
```

Der Alarm kommt wieder alle 15 simulierten Minuten, also alle anderthalb Minuten. Mit
`compressor_fault = "no_stop"` läuft der Kompressor dagegen weiter, obwohl die Kühlung
aus ist, und es kommt `compressor_not_stopping`.

### Zurückstellen

```sh
sudo systemctl stop reifeos
sudo nano /etc/reifeos/reifeos.toml
#   [hardware]   current_sensor = false
#   [simulator]  speed = 1.0, compressor_fault = "none"
#   [core]       measure_interval_s = 10.0
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo systemctl start reifeos
```

Der Import stellt Abtauzyklus und Stromprüfung wieder auf die Werte aus dem Schrank.

**Fertig, wenn:** Die Tests für Abtauzyklus und Kühlungsausfall sind grün (CI), und am
Test-Pi stehen Abtauen und Kompressor-Alarm wie oben im Log.

## 2.6 Reifeprogramme

Dass die Programme wie bei Pi-Ager ablaufen, prüfen die automatischen Tests: Pi-Agers
Reifetabellen-Thread und ReifeOS lassen dieselben Programme laufen, mit Start am Anfang
und mittendrin, Stopp und Stromausfall, und ein importiertes Programm läuft im
simulierten Schrank im Zeitraffer durch. Am Test-Pi geht es darum, ein Programm aus dem
Schrank zu starten und seine Phasenwechsel im Log zu sehen. Wieder ohne Sensor, mit dem
Simulator im Zeitraffer.

### Programme ansehen

Die Programme sind seit dem Import aus Schritt 1.6 da. Der Import stellt außerdem die
Test-Einstellungen aus 2.5 zurück:

```sh
ssh -t pi@reifeos-test.local
sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos program list
sudo -u reifeos reifeos program show dryaging2
```

Erwartet: die sechs Programme aus dem Schrank, `dryaging2` mit 6 Phasen und 56 Stunden.
Die Phasen müssen zu Pi-Agers Seite „Reifetabellen“ passen; leere Felder fehlen in der
Liste, sie lassen den Wert, wie er gerade ist.

### Ein Programm im Zeitraffer

`dryaging2` ist das kürzeste Programm. Der Simulator läuft hundertmal so schnell, mit
zehn Messrunden pro Sekunde, jede wieder 10 simulierte Sekunden lang. Dann dauert eine
Stunde 36 Sekunden und das ganze Programm gut eine halbe Stunde.

```sh
sudo nano /etc/reifeos/reifeos.toml
#   [simulator]  speed = 100.0
#   [core]       measure_interval_s = 0.1
sudo systemctl start reifeos
sudo -u reifeos reifeos program start dryaging2
journalctl -u reifeos -f | grep "Event program"
```

Erwartet, gleich nach dem Start:

```text
Event program_started: Reifeprogramm „dryaging2“ gestartet: Phase 1 von 6 (12 h). Neue Werte: Automatik mit Be- und Entfeuchtung (vorher Kühlen), 2,0 °C (vorher 7,0 °C), 85 % (vorher 75 %), Umluft 24 min an, 36 min Pause (vorher immer an), Abluft 15 min an, 216 min Pause (vorher aus)
```

Nach gut 7 Minuten (12 simulierte Stunden):

```text
Event program_phase: Reifeprogramm „dryaging2“: Phase 2 von 6 (8 h). Neue Werte: 4,0 °C (vorher 2,0 °C), 30 % (vorher 85 %), Umluft 42 min an, 18 min Pause (vorher 24 min an, 36 min Pause), Abluft 15 min an, 108 min Pause (vorher 15 min an, 216 min Pause)
```

Dann alle knapp 5 Minuten die Phasen 3 und 4, nach 7 Minuten Phase 5 (7,0 °C und 45 %),
nach weiteren 5 Minuten Phase 6. Dazwischen taut der Schrank alle 6 simulierten Stunden
ab (`defrost_started`, ohne `grep` zu sehen). In einer zweiten SSH-Sitzung:

```sh
sudo -u reifeos reifeos program status
sudo -u reifeos reifeos climate
```

`status` zeigt Phase, Stunde und den nächsten Wechsel (die Zeiten sind für echte Stunden
gerechnet, nicht für den Zeitraffer). `climate` zeigt die Werte der laufenden Phase und
darunter den Hinweis, dass ein Programm läuft.

### Neustart und Stopp

Während das Programm läuft:

```sh
sudo systemctl restart reifeos
```

Erwartet: `Event program_resumed: Reifeprogramm „dryaging2“ läuft weiter: Phase …, Stunde …`
in derselben Phase und Stunde wie vorher. Danach:

```sh
sudo -u reifeos reifeos program stop
sudo -u reifeos reifeos climate
```

Erwartet: `Event program_stopped: … Die Werte der Phase bleiben.`, und `climate` zeigt
weiter die Werte dieser Phase. Wer das Programm bis zum Ende laufen lässt (gut eine halbe
Stunde), sieht zuletzt `program_finished` mit 7,0 °C und 33 %.

### Zurückstellen

```sh
sudo systemctl stop reifeos
sudo nano /etc/reifeos/reifeos.toml
#   [simulator]  speed = 1.0
#   [core]       measure_interval_s = 10.0
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo systemctl start reifeos
```

Der Import stellt die Einstellungen wieder auf die Werte aus dem Schrank.

**Fertig, wenn:** Die Tests für die Reifeprogramme sind grün (CI), und am Test-Pi läuft
`dryaging2` im Zeitraffer mit den Phasenwechseln wie oben durch.
