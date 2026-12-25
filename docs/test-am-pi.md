# Prüfen am Test-Pi

Hier steht je Funktion, was für die Prüfung am Test-Pi angeschlossen wird und welche
Befehle zu welchem Ergebnis führen sollen. Vorher immer den aktuellen Stand aufspielen
(im Hauptordner des Repositorys am Mac):

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Seit 0.18.0 schreibt der Dienst sein Protokoll in der Systemsprache, ab Werk auf Deutsch. Die
Zeilen, die in den älteren Abschnitten als Erwartung stehen, haben noch den englischen
Wortlaut, zum Beispiel `Relay light on (switch)` statt `Relais Licht an (Schalter)`. Die
Suchbefehle finden beides.

Am Test-Pi hängt nur Niederspannung. Es wird kein Gerät mit 230 V angeschlossen, die
LEDs auf dem Relaismodul zeigen, was geschaltet wird.

## Relais und GPIO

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
sicherer Zustand. Pi-Ager setzt das nicht. Fehlt die Zeile auf einem älteren Test-Pi (die
[Einrichtung](einrichtung.md#busse-wie-im-schrank-einstellen) enthält sie), einmal ergänzen:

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

## Klimasensoren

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

## Regelung von Temperatur und Feuchte

Ob die Regelung richtig schaltet, prüfen die automatischen Tests: In jeder Betriebsart
trifft sie dieselben Entscheidungen wie Pi-Agers Originalcode, und im Simulator hält sie
die Sollwerte. Am Test-Pi geht es darum, dass die eigenen Pi-Ager-Einstellungen ankommen
und der Dienst damit regelt. Dafür läuft der Dienst mit dem Simulator, ein Sensor ist
nicht nötig.

### Einstellungen aus Pi-Ager übernehmen

Die [Kopie der Pi-Ager-Datenbank](einrichtung.md#kopie-der-pi-ager-datenbank) auf den
Test-Pi kopieren (am Mac) und dort importieren:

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
(nach der Prüfung der Klimasensoren steht dort vielleicht noch `raspberry_pi`). Damit es nicht eine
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

## Lüftung, Licht und UV

Dass die Timer wie bei Pi-Ager schalten, prüfen die automatischen Tests: Mit laufenden
Timern schaltet jeder Durchlauf alle Relais wie Pi-Agers Originalcode, auch wenn sich
Einstellungen ändern. Am Test-Pi geht es darum, dass die Relais im eingestellten Takt
schalten. Ein Sensor ist dafür nicht nötig: Der Dienst läuft mit dem Simulator und
schaltet die echten Relais am GPIO mit.

### Einstellungen neu übernehmen

Der Import nimmt auch die Timer mit und ob das UV-Licht pausiert ist. Deshalb die Kopie der
Pi-Ager-Datenbank noch einmal importieren:

```sh
ssh -t pi@reifeos-test.local
sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos climate
```

Liegt die Kopie nicht mehr unter `/tmp` (nach einem Neustart des Pi ist sie weg), wie
[oben](#einstellungen-aus-pi-ager-übernehmen) noch einmal mit `scp` hinüberkopieren. Mit den
Einstellungen aus dem Schrank stehen unter den Schaltpunkten auch die Timer:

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

## Abtauen und Kompressorschutz

Dass Abtauen, Einschaltverzögerung und Stromprüfung wie bei Pi-Ager ablaufen, prüfen die
automatischen Tests: ein ganzer Abtauzyklus und ein ausgefallener Kompressor im
simulierten Schrank, Durchlauf für Durchlauf gegen Pi-Agers Originalcode, samt den
gemeldeten Ereignissen. Am Test-Pi geht es darum, beides im Log zu sehen. Wieder ohne
Sensor, mit dem Simulator im Zeitraffer.

### Einstellungen neu übernehmen

Der Import nimmt auch die Einschaltverzögerung, das Abtauen und die Stromüberwachung mit.
Außerdem stellt er die Test-Takte aus „Lüftung, Licht und UV“ zurück:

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

Mit `gpio_relays = true` (siehe „Lüftung, Licht und UV“) lässt sich das in einer zweiten
SSH-Sitzung auch an den Pins sehen (Heizung GPIO 3, Kühlung GPIO 4, Umluft GPIO 24, `lo` heißt
an):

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

## Reifeprogramme

Dass die Programme wie bei Pi-Ager ablaufen, prüfen die automatischen Tests: Pi-Agers
Reifetabellen-Thread und ReifeOS lassen dieselben Programme laufen, mit Start am Anfang
und mittendrin, Stopp und Stromausfall, und ein importiertes Programm läuft im
simulierten Schrank im Zeitraffer durch. Am Test-Pi geht es darum, ein Programm aus dem
Schrank zu starten und seine Phasenwechsel im Log zu sehen. Wieder ohne Sensor, mit dem
Simulator im Zeitraffer.

### Programme ansehen

Die Programme kommen mit dem Import aus Pi-Ager. Er stellt außerdem die Test-Einstellungen
aus „Abtauen und Kompressorschutz“ zurück:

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
journalctl -u reifeos -f | grep -E "(Event|Ereignis) program"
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

## Überwachung und Ereignisse

Dass Grenzwerte, Befeuchterprüfung, USV, Netzwächter und Schalter wie bei Pi-Ager
melden, prüfen die automatischen Tests gegen Pi-Agers Originalcode, und ein Test löst im
simulierten Schrank jeden Alarm einmal aus. Am Test-Pi geht es darum, die Alarme mit den
eigenen Einstellungen auszulösen und sie im Log und in der Ereignistabelle zu sehen. Dazu
reicht wieder der Simulator; wer mag, prüft zum Schluss die echten Eingänge mit einem
Steckbrückenkabel.

### Aufspielen und Einstellungen neu übernehmen

Eine eigene systemd-Einheit fährt den Pi bei schwachem USV-Akku herunter, `deploy.sh`
richtet sie ein. Der Import nimmt auch Überwachung, Schalter und Summer mit und stellt die
Test-Einstellungen aus „Reifeprogramme“ zurück:

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
ssh -t pi@reifeos-test.local
systemctl is-active reifeos-poweroff.path       # erwartet: active
sudo systemctl stop reifeos
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos climate
```

Ist `/tmp/pi-ager.sqlite3` nach einem Neustart des Pi weg, die Kopie wie
[oben](#einstellungen-aus-pi-ager-übernehmen) noch einmal hinüberkopieren. Mit den Einstellungen
aus dem Schrank stehen unten diese Zeilen:

```text
  Grenzwerte      Alarm unter 0,0 °C und über 35,0 °C (Mittel von 40 min), erneut erst nach 3,0 °C Abstand
  Feuchteprüfung  aus
  USV             fährt herunter, wenn der Akku schwach ist
  Schalter        offen: Licht an und UV-Licht aus
  Summer          short bei ups_battery_low, power_failed
```

Die Werte müssen zu Pi-Agers Einstellungsseite passen, die Summer-Zeile zur Spalte
„Alarm“ der Benachrichtigungen. Der Schalter ist wie bei Pi-Ager ein Türkontakt: offen
heißt Tür auf, dann geht das Licht an und das UV-Licht aus. Im Simulator ist er zu
Beginn offen, und ohne angeschlossenen Schalter liest ReifeOS den Eingang auch am echten
Pi als offen. Das Licht ist dann an. Das gilt genauso am Schrank, falls dort an GPIO 22
nichts angeschlossen ist.

### Jeden Alarm im Simulator auslösen

Damit die Alarme in wenigen Minuten kommen, läuft der Simulator zehnmal so schnell, und
ein paar Einstellungen werden zum Testen verstellt: Grenzwerte 12 °C und 15 °C mit dem
Mittel über eine Minute, Betriebsart 1 (mit Befeuchter) und Befeuchterprüfung an. Der
simulierte Befeuchter ist kaputt, er läuft, aber es kommt keine Feuchte heraus.

```sh
sudo nano /etc/reifeos/reifeos.toml
#   [simulator]  speed = 10.0
#   [core]       measure_interval_s = 1.0
sudo -u reifeos reifeos settings set climate '{"mode": 1}'
sudo -u reifeos reifeos settings set monitoring '{"temperature_low": 12, "temperature_high": 15, "temperature_average_min": 1, "humidity_average_min": 1, "humidifier_check": true}'
sudo -u reifeos reifeos simulate humidifier broken
sudo systemctl start reifeos
journalctl -u reifeos -f | grep -E "Event|Ereignis|Relay light|Relais Licht|Buzzer|Summer|Shutdown|Herunterfahren"
```

Erwartet, gleich nach dem Start (der simulierte Schrank beginnt bei 20 °C, der Schalter
ist offen):

```text
Relay light on (switch)
Event temperature_high: Die Temperatur im Schrank hat die Obergrenze von 15,0 °C erreicht: 20,00 °C im Mittel der letzten 1 min.
```

Nach einer Minute, und dann jede Minute wieder (zehn simulierte Minuten):

```text
Event humidifier_failure: Die Feuchte bleibt seit 10 min mehr als 10,0 % unter dem Sollwert von 75,0 % (53,6 % im Mittel): vielleicht arbeitet der Befeuchter nicht.
```

Nach knapp zwei Minuten, wenn der Schrank unter 12 °C abgekühlt ist:

```text
Event temperature_low: Die Temperatur im Schrank hat die Untergrenze von 12,0 °C erreicht: 11,91 °C im Mittel der letzten 1 min.
```

Dann in einer zweiten SSH-Sitzung Schalter, Strom und USV umschalten, jeweils ein paar
Sekunden Abstand:

```sh
sudo -u reifeos reifeos simulate switch closed    # Tür zu
sudo -u reifeos reifeos simulate power failed     # Stromausfall
sudo -u reifeos reifeos simulate battery low      # USV-Akku schwach
sudo -u reifeos reifeos simulate power ok
sudo -u reifeos reifeos simulate battery ok
sudo -u reifeos reifeos simulate switch open      # Tür auf
```

Erwartet, in dieser Reihenfolge:

```text
Relay light off (switch)
Event switch_closed: Der Schalter ist geschlossen.
Event power_failed: Die Stromversorgung ist ausgefallen.
Buzzer: power_failed
Event ups_battery_low: Die USV meldet einen schwachen Akku. Der Raspberry Pi fährt herunter. {'shutdown': True}
Buzzer: ups_battery_low
Shutdown requested, but not possible here (simulator)
Event power_restored: Die Stromversorgung ist wieder da.
Event ups_battery_ok: Der Akku der USV ist wieder in Ordnung.
Relay light on (switch)
Event switch_opened: Der Schalter ist offen.
```

Der schwache Akku kommt wie bei Pi-Ager erst nach drei Runden mit derselben Lesung, hier zwei
bis drei Sekunden später als die anderen (im Normalbetrieb mit 10 s pro Runde gut 20 Sekunden).
Herunterfahren tut der Pi im Simulator nicht, dort steht nur der Hinweis. Steht noch
`gpio_relays = true`, schaltet das Licht-Relais mit, und ein Summer an GPIO 13 piept dreimal
kurz für Stromausfall und schwachen Akku. Zum Schluss die Ereignistabelle:

```sh
sudo -u reifeos reifeos events
```

Dort stehen dieselben Ereignisse mit Uhrzeit und Stufe (Alarm, Warnung, Info), dazu
`service_started` vom Start des Dienstes.

### Echte Eingänge und Summer (wer mag)

Die Eingänge sind aktiv bei 0 V: Ein Steckbrückenkabel vom Eingang an Masse (GND) ist
dasselbe wie ein geschlossener Schalter, ein schwacher Akku oder ein Stromausfall. Sonst
hält der Pi sie über seinen internen Widerstand auf 3,3 V. Die Pins genau abzählen: Pin
17 daneben ist 3,3 V, Pin 16 ein Relais-Ausgang, beide dürfen nicht an Masse.

| Eingang | GPIO | Pin | Masse daneben |
| --- | --- | --- | --- |
| Schalter (Türkontakt) | 22 | 15 | Pin 14 |
| USV, Akku schwach | 11 | 23 | Pin 25 |
| Netzwächter, Strom weg | 26 | 37 | Pin 39 |

```sh
reifeos inputs --watch
```

Erwartet zuerst `Schalter (GPIO 22): offen, USV-Akku (GPIO 11): in Ordnung, Strom
(GPIO 26): da`. Pin 15 mit Pin 14 verbinden: eine neue Zeile mit `Schalter (GPIO 22):
geschlossen`, beim Abziehen wieder `offen`. Genauso Pin 23 an Pin 25 und Pin 37 an Pin 39.
Ende mit Ctrl+C. Der Befehl liest die GPIOs direkt; läuft der Dienst mit dem Simulator,
sind sie frei.

Wer einen Summer zur Hand hat, schließt ihn an GPIO 13 (Pin 33) an, so wie er im
Schrank angeschlossen ist. Steht `gpio_relays = true`, belegt der Dienst den Summer,
dann vorher `sudo systemctl stop reifeos`.

```sh
reifeos buzzer          # dreimal kurz (short)
reifeos buzzer long     # dreimal lang, 24 Sekunden
```

### Zurückstellen

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos simulate reset
sudo nano /etc/reifeos/reifeos.toml
#   [simulator]  speed = 1.0
#   [core]       measure_interval_s = 10.0
sudo -u reifeos reifeos import-piager --no-history /tmp/pi-ager.sqlite3
sudo systemctl start reifeos
```

Der Import stellt Betriebsart und Überwachung wieder auf die Werte aus dem Schrank,
`simulate reset` den simulierten Schrank auf normal.

**Fertig, wenn:** Die Tests für Überwachung und Ereignisse sind grün (CI), und am Test-Pi
erscheint jeder Alarm, den `reifeos simulate` auslöst, im Log und in `reifeos events`.

## Fleischfühler und Stromsensor

Dass ReifeOS aus den Rohwerten des Wandlers dieselben Temperaturen und Ströme ausrechnet
wie Pi-Ager, prüfen die automatischen Tests gegen Pi-Agers Originalcode, für alle 19
Fühlertypen. Am Test-Pi geht es um die echten Teile: Wandler und Fühler anschließen,
ablesen und schauen, ob die Werte stimmen.

### Anschließen

Bei ausgeschaltetem Pi. Der Wandler MCP3204 hängt wie im Schrank am SPI-Bus 1, mit
Chip-Select auf GPIO 16 (GPIO 18, der übliche Chip-Select von SPI1, schaltet bei
Pi-Ager den Befeuchter):

| MCP3204 (Pin)       | Pi-Pin | Bedeutung              |
| ------------------- | ------ | ---------------------- |
| VDD (14), VREF (13) | 17     | 3,3 V                  |
| AGND (12), DGND (7) | 39     | Masse                  |
| CLK (11)            | 40     | GPIO 21, SPI1 SCLK     |
| DOUT (10)           | 35     | GPIO 19, SPI1 MISO     |
| DIN (9)             | 38     | GPIO 20, SPI1 MOSI     |
| CS (8)              | 36     | GPIO 16, Chip-Select   |
| CH0 bis CH3 (1 bis 4) | –    | Fühler 1 bis 4         |

Jeder Fühler bildet mit einem Widerstand von 47 kΩ einen Spannungsteiler: 47 kΩ von
3,3 V zum Kanal, der Fühler vom Kanal nach Masse. So rechnet Pi-Ager; wer Pi-Agers
Platine oder ein Ersatzteil davon hat, hat das schon. Ohne eingesteckten Fühler zieht
der Widerstand den Kanal auf 3,3 V, der Rohwert ist dann 4095.

Die Einstellung für SPI1 steht seit der [Einrichtung](einrichtung.md) in
`/boot/firmware/config.txt` (`dtoverlay=spi1-1cs,cs0_pin=16`). Nach dem Einschalten:

```sh
ls /dev/spidev1.0        # muss es geben
```

Den Stromwandler (LEM HO 6-P) braucht nur, wer die Stromprüfung des Kompressors nutzt.
Am Test-Pi bitte keinen Netzstrom durch ihn führen; wer ihn prüfen mag, nimmt einen
Gleichstrom aus einem Netzteil mit Kleinspannung (Typ `LEM-HO6P-DC`, Nummer 19).

### Aufspielen und Fühlertypen einstellen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
ssh -t pi@reifeos-test.local
sudo -u reifeos reifeos probes types          # die 19 Typen von Pi-Ager
sudo -u reifeos reifeos probes set 1 Fantast  # je Kanal den Typ, der dort steckt
sudo -u reifeos reifeos probes set 2 ...
```

Der Import aus Pi-Ager hat Kanal 1 schon auf `Fantast` gestellt, wie im Schrank. Die
anderen Kanäle bekommen den Typ der Fühler, die am Test-Pi stecken (Name oder Nummer
aus der Liste, `0` für keinen).

### Ablesen

```sh
sudo -u reifeos reifeos probes --watch        # alle 2 s, Ende mit Ctrl+C
```

Erwartet, mit vier Fühlern bei Raumtemperatur (Zahlen als Beispiel):

```text
MCP3204 an /dev/spidev1.0 (Rohwert von 0 bis 4095)
Kanal 1  Fantast         2274/4095     58,7 kΩ  21,4 °C
Kanal 2  iGrill2         2928/4095    118,0 kΩ  21,2 °C
...
```

- Alle Fühler zeigen ungefähr dieselbe Temperatur, und die passt zum Raum (ein, zwei
  Grad Abweichung sind bei solchen Fühlern normal).
- Eine Fühlerspitze in der Hand steigt innerhalb einer halben Minute auf über 30 °C,
  in Eiswasser fällt sie auf etwa 0 °C.
- Ein abgezogener Fühler zeigt `nicht eingesteckt`.
- Eine deutlich falsche Temperatur bei plausiblem Widerstand heißt meist: falscher Typ
  eingestellt. Der Widerstand bei 25 °C steht in `probes types` (z. B. 50,08 kΩ beim
  Fantast).
- `Fehler: SPI-Bus 1 fehlt` heißt, die Zeile in `config.txt` fehlt oder der Pi wurde
  danach nicht neu gestartet. Lauter Rohwerte von 0 oder 4095 auf allen Kanälen sprechen
  für ein Verdrahtungsproblem (Masse, 3,3 V oder Chip-Select).

Wer weniger als vier Fühler hat, steckt einen nacheinander an jeden Kanal.

### Im Dienst

In `/etc/reifeos/reifeos.toml` drei Zeilen ändern; `log_level` steht oben, die anderen
beiden unter `[hardware]`. `DEBUG` ist nur zum Prüfen da, damit jede Messung im Log
steht.

```sh
sudo nano /etc/reifeos/reifeos.toml
#   log_level = "DEBUG"
#   [hardware]  backend = "raspberry_pi"
#               meat_probes = 4     (mit current_sensor = true höchstens 3)
sudo systemctl restart reifeos
journalctl -u reifeos -f | grep -E "Measured|Gemessen|Fühler"
```

Fehlt einem Kanal der Typ, steht beim Start eine Warnung wie
`Fühler 3 hat keinen Typ und zeigt nichts an`. Alle 10 Sekunden folgt eine Zeile mit
`meat=(21.4, 21.2, ...)`, dieselben Werte wie bei `probes`. Ohne Klimasensor geht der Dienst in
den sicheren Zustand, die Fühler liest und speichert er trotzdem.

### Zurückstellen

```sh
sudo nano /etc/reifeos/reifeos.toml
#   log_level = "INFO"
#   [hardware]  backend = "simulator" (oder raspberry_pi lassen, wenn alles da ist)
sudo systemctl restart reifeos
```

**Fertig, wenn:** Alle vier Fühler zeigen am Test-Pi plausible Werte.

## Waagen

Dass ReifeOS die Bits des HX711 genauso liest und das Gewicht genauso filtert, tariert
und kalibriert wie Pi-Ager, prüfen die automatischen Tests gegen Pi-Agers Originalcode
an einem nachgebildeten HX711. Am Test-Pi geht es um die echten Wägezellen: anschließen,
kalibrieren und mit einem bekannten Gewicht nachwiegen.

### Anschließen

Bei ausgeschaltetem Pi. Jede Wägezelle hängt an ihrem HX711-Modul (E+, E-, A+, A- nach
dem Datenblatt der Zelle), das Modul an diesen Pins:

| HX711 | Waage 1          | Waage 2           |
| ----- | ---------------- | ----------------- |
| VCC   | Pin 1 (3,3 V)    | Pin 17 (3,3 V)    |
| GND   | Pin 6            | Pin 20            |
| DT    | Pin 29 (GPIO 5)  | Pin 19 (GPIO 10)  |
| SCK   | Pin 31 (GPIO 6)  | Pin 21 (GPIO 9)   |

Das Modul an 3,3 V hängen, nicht an 5 V: Sonst kommen auf der Datenleitung 5 V am Pi an.
GPIO 9 und 10 sind auch die Pins von SPI0; das bleibt wie in der
[Einrichtung](einrichtung.md) aus (kein `dtparam=spi=on`).

### Aufspielen und ablesen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
ssh -t pi@reifeos-test.local
systemctl is-active reifeos      # läuft er mit backend = "raspberry_pi", erst:
sudo systemctl stop reifeos      # (sonst gehören ihm die GPIOs der Waagen)
sudo -u reifeos reifeos scale --watch
```

Ohne `scales` in der Konfiguration liest der Befehl beide Waagen. Erwartet ist je Waage
eine Zeile wie `Waage 1     812,4 g  (Rohwert 243117)`. Das Gewicht stimmt noch nicht,
aber der Rohwert muss sich ändern, wenn man auf die Zelle drückt. Steht da
`nicht bereit, ist der HX711 angeschlossen?`, fehlt Strom oder die Datenleitung; ein
Rohwert, der sich beim Drücken nicht rührt, spricht für die Verdrahtung der Zelle.

Der Import aus Pi-Ager hat für Waage 1 die Kalibrierung aus dem Schrank übernommen
(Referenzwert 205, Nullpunkt 373,5 g). Sie gehört zur Wägezelle im Schrank, am Test-Pi
wird deshalb neu kalibriert. Das ändert nur die Datenbank des Test-Pi; ein neuer Import
holt die Werte aus dem Schrank zurück.

### Kalibrieren

Ein Gewicht, das man genau kennt, z. B. ein Paket mit 500 g, das man auf der
Küchenwaage nachgewogen hat:

```sh
sudo -u reifeos reifeos scale calibrate 1 500
```

Der Befehl führt durch die drei Schritte wie Pi-Agers Assistent: Waage entlasten,
Gewicht auflegen, Gewicht abnehmen. Nach jedem Schritt Enter drücken und warten, bis der
nächste kommt (jeder Schritt misst 20-mal, das dauert einige Sekunden). Am Ende stehen
Referenzwert und Nullpunkt da. Dasselbe mit `scale calibrate 2 ...` für Waage 2.

Danach nachwiegen:

```sh
sudo -u reifeos reifeos scale --watch
```

- Leer zeigen beide Waagen ungefähr 0 g, mit dem bekannten Gewicht ungefähr dessen
  Gewicht. Ein paar Gramm Abweichung sind bei solchen Zellen normal; nach dem Auflegen
  braucht der Filter einige Lesungen, bis der Wert steht.
- Ein zweites, anderes Gewicht zeigt ebenfalls das richtige an (dann stimmt nicht nur
  der eine Punkt).
- Steht hinten `n-mal wiederholt`, musste ReifeOS Lesungen wiederholen, weil ein Takt zu
  lange dauerte. Ab und zu ist das normal. Wächst die Zahl mit fast jeder Lesung, bitte
  melden: dann ist das Takten über libgpiod auf diesem Pi zu langsam.
- `sudo -u reifeos reifeos scale tare 1` nimmt das, was gerade dranhängt, als Null
  (z. B. einen leeren Haken).

### Im Dienst

```sh
sudo nano /etc/reifeos/reifeos.toml
#   log_level = "DEBUG"                  (nur zum Prüfen)
#   [hardware]  backend = "raspberry_pi"
#               scales = 2
sudo systemctl restart reifeos
journalctl -u reifeos -f | grep -E "Measured|Gemessen|Waage"
```

Alle 10 Sekunden steht eine Zeile mit `weights=(...)`, dieselben Werte wie bei
`scale --watch`. Fehlt einer Waage die Kalibrierung, meldet der Dienst das beim Start.

### Zurückstellen

```sh
sudo nano /etc/reifeos/reifeos.toml
#   log_level = "INFO"
#   [hardware]  backend = "simulator" (oder raspberry_pi lassen, wenn alles da ist)
sudo systemctl restart reifeos
```

**Fertig, wenn:** Ein bekanntes Gewicht wird auf beiden Waagen richtig angezeigt.

## Nextion-Display

Dass ReifeOS mit dem Display genauso spricht und auf jede Taste dasselbe schickt wie
Pi-Ager, prüfen die automatischen Tests gegen Pi-Agers Originalcode, Taste für Taste.
Am Test-Pi geht es um das echte Display: anschließen, finden, alle Seiten und Tasten
einmal durchgehen. Damit das ohne Sensoren und Relaismodul geht, zeigt das Display dabei
den simulierten Schrank.

### Anschließen

Bei ausgeschaltetem Pi. Das Display hat vier Adern:

| Display      | Pi-Pin | Bedeutung              |
| ------------ | ------ | ---------------------- |
| +5V (rot)    | 2      | 5 V                    |
| GND (schwarz)| 6      | Masse                  |
| RX (gelb)    | 8      | GPIO 14, TX des Pi     |
| TX (blau)    | 10     | GPIO 15, RX des Pi     |

TX und RX werden gekreuzt: was der Pi sendet, empfängt das Display. Die UART ist seit
der [Einrichtung](einrichtung.md) eingeschaltet (`enable_uart=1`,
`dtoverlay=miniuart-bt`, serielle Konsole aus). Nach dem Einschalten:

```sh
ls -l /dev/serial0       # muss auf ttyAMA0 zeigen
```

Das Display braucht Pi-Agers Firmware. Ein Display aus einem Pi-Ager-Schrank hat sie.
Ein neues Display bekommt sie über eine microSD-Karte (FAT32). Die Datei liegt gepackt im
Repo, je Modell eine (das Modell steht hinten auf dem Display, z. B. `NX3224T024`):

```sh
gunzip -c backend/src/reifeos/display_data/pi-ager/NX3224T024.tft.gz > pi-ager.tft
```

`pi-ager.tft` als einzige Datei auf die Karte, Karte ins Display, Strom an, warten bis
"Update successed" dasteht, Strom aus, Karte raus.

### Display finden

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
ssh -t pi@reifeos-test.local
reifeos display
```

Erwartet (Zahlen als Beispiel):

```text
Display an /dev/serial0, 9600 Baud
  Modell:        NX3224T024_011R
  Version:       163
  Seriennummer:  D264B8204F0E1828
  Speicher:      4194304 Byte
  Firmware:      Classic Pi-Ager
  Seite:         0 (boot_fridge)
```

- `Kein Display an /dev/serial0: No baud rate suited` heißt, es antwortet nicht. Der
  Befehl nennt, was zu prüfen ist; meist sind TX und RX vertauscht.
- `Der Anschluss ist belegt` heißt, der Dienst spricht schon mit dem Display (nur wenn
  `display = true` gesetzt ist). Dann erst `sudo systemctl stop reifeos`.

Dann die Tasten:

```sh
reifeos display --watch      # Ende mit Ctrl+C
```

Jede Berührung einer Taste gibt eine Zeile wie
`20:15:03  Seite 0, Taste 2 gedrückt: ohne Aufgabe`. Die Seiten wechseln dabei nicht,
das macht erst der Dienst. Es reicht zu sehen, dass Berührungen ankommen.

### Im Dienst mit dem simulierten Schrank

In `/etc/reifeos/reifeos.toml` unter `[simulator]` eine Zeile ändern (`backend` bleibt
`"simulator"`):

```sh
sudo nano /etc/reifeos/reifeos.toml
#   [simulator]  real_display = true
sudo systemctl restart reifeos
journalctl -u reifeos -f | grep -i display
```

Das Display springt auf die Hauptseite und zeigt Temperatur und Feuchte des simulierten
Schranks. Sie kommen wie bei Pi-Ager aus dem Mittel der letzten 40 Minuten; direkt nach
dem Start ist das die erste Messung, nach einer Minute die zweite dazu. Jetzt einmal
alles durchgehen, wie man es von Pi-Ager kennt:

- **Seiten:** Menü, Relais, Werte, Einstellungen, Info und zurück. Auf jeder Seite
  stehen Werte, alle 3 Sekunden neu. Die Info-Seite zeigt Display-Modell, ReifeOS-Version,
  Pi-Modell, WLAN-Name und IP-Adresse.
- **Aussehen:** im Menü auf Steak und zurück auf Kühlschrank. Die Seiten wechseln mit.
- **Licht:** Das Symbol wird hell, auf der Relais-Seite ist Licht an. Ein zweiter Druck
  macht es aus, sonst geht es nach 10 Minuten von selbst aus (Log:
  `Light turned off after 10 minutes`).
- **Sollwerte:** Menü, dann die Seite mit Temperatur, Feuchte und Betriebsart. Werte
  ändern und speichern. Danach zeigen Hauptseite und `sudo -u reifeos reifeos events`
  die neuen Werte (`settings_changed: Am Display geändert: ...`), und
  `sudo -u reifeos reifeos climate` auch. Feuchte über 95 % springt beim Speichern auf
  95 zurück.
- **Start/Stopp:** auf derselben Seite. Nach Stopp sind auf der Relais-Seite alle Relais
  aus (nur das Licht folgt noch der Licht-Taste), die Hauptseite zeigt wie bei Pi-Ager
  `--.-` statt Temperatur und Feuchte, und `sudo -u reifeos reifeos control` sagt
  `Die Regelung ist angehalten`. Nach Start regelt der Schrank wieder, mit einer
  Minute Verzögerung für den Kompressor. Umgekehrt: `sudo -u reifeos reifeos control stop`
  in der Konsole, und spätestens nach 10 Sekunden steht die Taste auf Stopp.
- **Schlafen:** 60 Sekunden nicht berühren, das Display wird dunkel; eine Berührung
  weckt es, die Werte stimmen sofort wieder.
- **Dienst stoppen:** `sudo systemctl stop reifeos` zeigt die Seite "offline", ein
  Start wieder die Hauptseite.

Mit angeschlossenem Relaismodul und `gpio_relays = true` schalten Licht-Taste und
Start/Stopp auch die echten Relais.

### Mit echter Hardware

Sobald Klimasensor und Relais am Test-Pi hängen, dasselbe mit den echten Teilen:

```sh
sudo nano /etc/reifeos/reifeos.toml
#   [hardware]   backend = "raspberry_pi"
#                display = true
#   [simulator]  real_display = false
sudo systemctl restart reifeos
```

Ohne Klimasensor geht der Dienst in den sicheren Zustand; das Display zeigt dann `--.-` statt
Temperatur und Feuchte, und alle Relais bleiben aus, auch das Licht.

### Zurückstellen

```sh
sudo -u reifeos reifeos control start    # falls die Regelung noch angehalten ist
sudo nano /etc/reifeos/reifeos.toml
#   [simulator]  real_display = false (oder lassen, solange das Display dranhängt)
sudo systemctl restart reifeos
```

**Fertig, wenn:** Das Display zeigt die Werte und alle Tasten reagieren wie bei Pi-Ager.

## MiThermometer über Bluetooth

Dass ReifeOS die Pakete des MiThermometers genauso umrechnet und nach 120 Sekunden ohne
Paket genauso aufgibt wie Pi-Ager, prüfen die automatischen Tests gegen Pi-Agers
Originalcode. Am Test-Pi geht es um den echten Empfang: Der Test-Pi hört das
MiThermometer des Schranks mit, und dann werden Verbindungsabbrüche ausgelöst.

Am Schrank ändert sich nichts. Das Thermometer sendet seine Werte an jeden, der zuhört;
Pi-Ager empfängt sie weiter wie bisher. Das Thermometer dabei **nicht** anfassen und die
Batterie drin lassen, sonst meldet auch Pi-Ager den Ausfall. Den Test-Pi so aufstellen,
dass er höchstens ein paar Meter vom Thermometer entfernt ist.

### Bluetooth am Test-Pi

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
ssh -t pi@reifeos-test.local
bluetoothctl list
```

Erwartet ist eine Zeile wie `Controller B8:27:EB:12:34:56 reifeos-test [default]`. Wie
bei Pi-Ager läuft Bluetooth über die Mini-UART (`dtoverlay=miniuart-bt` aus der
[Einrichtung](einrichtung.md)); die UART an GPIO 14 und 15 bleibt fürs Display frei.

- `bluetoothctl: command not found`: `sudo apt install bluez`, dann
  `backend/deploy/deploy.sh` noch einmal (es trägt den Dienst in die Gruppe `bluetooth`
  ein, die erst mit bluez kommt).
- Keine Zeile: `sudo systemctl status hciuart bluetooth` zeigt, was fehlt;
  `rfkill list` zeigt, ob Bluetooth gesperrt ist (`sudo rfkill unblock bluetooth`).

### Ablesen

Der Name des Thermometers steht im Pi-Ager-Webinterface bei den Einstellungen des
zweiten Sensors, z. B. `ATC_800BF3`. In `/etc/reifeos/reifeos.toml` unter `[hardware]`
drei Zeilen ändern bzw. ergänzen (`backend` bleibt `"simulator"`):

```sh
sudo nano /etc/reifeos/reifeos.toml
#   [hardware]  external_sensor = true
#               external_sensor_type = "mithermometer"
#               mithermometer = "ATC_800BF3"
reifeos sensor --watch 5      # Ende mit Ctrl+C
```

Erwartet (Zahlen als Beispiel; die Zeile "Innen" meldet einen Fehler, solange am
Test-Pi kein Klimasensor hängt):

```text
Warte bis zu 15 s auf das MiThermometer …
Lese alle 5 s, Ende mit Ctrl+C.
20:15:03
Innen  SHT3x an 0x44 (I2C-Bus 3): Fehler: SHT3x an 0x44 (I2C-Bus 3) antwortet nicht. ...
Außen  MiThermometer A4:C1:38:80:0B:F3 (Bluetooth):  17,8 °C   59,9 %  (Batterie 2,45 V (35 %), Empfang -71 dBm, vor 2 s)
```

Temperatur, Feuchte und Batterie sollen zu dem passen, was Pi-Agers Webinterface beim
zweiten Sensor zeigt (Pi-Ager rechnet noch einen eingestellten Feuchte-Offset dazu).
"vor … s" bleibt meist unter 10.

- `Das MiThermometer sendet im Format „atc1441“` oder `nicht im Format „Custom“`: Das
  Thermometer sendet anders, als Pi-Ager es braucht. Das kann am Schrank nicht sein,
  solange Pi-Ager dort Werte zeigt; dann ist es ein anderes Thermometer.
- `Noch keine Daten empfangen` ohne weiteren Hinweis: Name falsch oder Thermometer zu
  weit weg.
- `Kein Zugriff auf den Bluetooth-Dienst`: `sudo usermod -aG bluetooth pi`, abmelden,
  wieder anmelden.

### Verbindungsabbrüche

`reifeos sensor --watch 5` weiterlaufen lassen und in einer zweiten Verbindung
(`ssh -t pi@reifeos-test.local`) nacheinander:

1. **Bluetooth-Dienst neu starten:** `sudo systemctl restart bluetooth`. Die Werte bleiben
   stehen und "vor … s" wächst bis gut 60, dann startet ReifeOS den Scan neu und die
   Werte kommen wieder frisch ("vor 2 s"). Ein Fehler erscheint dabei nicht, weil ein
   Paket 120 Sekunden gilt.
2. **Bluetooth sperren:** `sudo rfkill block bluetooth`. Gut zwei Minuten nach dem
   letzten Paket steht in der Zeile "Außen"
   `Fehler: ... Seit 121 s keine Daten (außer Reichweite, Batterie leer oder Bluetooth
   gestört). Bluetooth ist ausgeschaltet (sudo rfkill unblock bluetooth).`
   Der Befehl läuft weiter.
3. **Wieder freigeben:** `sudo rfkill unblock bluetooth`. Nach spätestens gut einer
   Minute (so lange wartet der Scan höchstens bis zum nächsten Versuch) kommen wieder
   Werte.

### Im Dienst

Jetzt dasselbe im Dienst: Mit `real_mithermometer` kommen die Außenwerte des simulierten
Schranks vom echten Thermometer, der Rest bleibt simuliert. `DEBUG` ist nur zum Prüfen
da, damit jede Messung im Log steht.

```sh
sudo nano /etc/reifeos/reifeos.toml
#   log_level = "DEBUG"
#   [simulator]  real_mithermometer = true
sudo systemctl restart reifeos
journalctl -u reifeos -f | grep -E "Measured|Gemessen|MiThermometer|Bluetooth|sensor_"
```

Direkt nach dem Start steht einmal `Reading climate_external failed: ... Noch keine
Daten empfangen.`, weil die erste Messung vor dem ersten Paket kommt. Danach alle
10 Sekunden eine Zeile mit `external=ClimateReading(temperature=17.81, humidity=59.94,
battery_v=2.448)`. Dann wie oben `sudo rfkill block bluetooth`: Nach gut zwei Minuten
folgen `Reading climate_external failed: ... Seit 121 s keine Daten ...` und nach drei
solchen Messungen

```text
Event sensor_failed: MiThermometer A4:C1:38:80:0B:F3 (Bluetooth): Seit 141 s keine Daten ...
```

Nach `sudo rfkill unblock bluetooth` folgen `Bluetooth scan for the MiThermometer ...
runs again` und `Event sensor_recovered`. `sudo -u reifeos reifeos events` zeigt beide
Ereignisse. Der Dienst läuft die ganze Zeit weiter (`systemctl status reifeos`), der
sichere Zustand kommt nicht, weil der zweite Sensor nur eine Warnung ist.

### Zurückstellen

```sh
sudo rfkill unblock bluetooth           # falls noch gesperrt
sudo nano /etc/reifeos/reifeos.toml
#   log_level = "INFO"
#   [simulator]  real_mithermometer = false
#   [hardware]   external_sensor = false (oder lassen, wenn der Test-Pi beim Schrank bleibt)
sudo systemctl restart reifeos
```

**Fertig, wenn:** Die Werte kommen am Test-Pi an und Verbindungsabbrüche werden
abgefangen.

## Vergleichstest mit Pi-Ager

Braucht keinen Test-Pi: Der Vergleich läuft am Mac mit einer frischen Kopie der
Pi-Ager-Datenbank, Anleitung und Ergebnis in [vergleichstest.md](vergleichstest.md).
Wer sehen möchte, wie lange er auf dem Pi braucht, kopiert die Kopie nach `/tmp` auf den
Test-Pi und startet ihn dort:

```sh
scp ~/ReifeOS-Daten/pi-ager-2026-12-22.sqlite3 pi@reifeos-test.local:/tmp/kopie.sqlite3
ssh pi@reifeos-test.local 'time sudo -u reifeos reifeos compare-piager /tmp/kopie.sqlite3; rm /tmp/kopie.sqlite3'
```

## API und Login

Dass ohne Login jeder Endpunkt „nicht angemeldet“ antwortet und die OpenAPI-Seite alle
Endpunkte listet, prüfen die automatischen Tests für jeden Endpunkt. Am Test-Pi geht es
darum, dass die API im Dienst läuft und vom Mac aus erreichbar ist. Hardware braucht es
dafür keine.

### Aufspielen und erreichen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
curl -i http://reifeos-test.local:8080/api/system
```

Erwartet ist `HTTP/1.1 401 Unauthorized` mit `{"detail":"nicht angemeldet"}`. Kommt
keine Verbindung zustande, zeigt `ssh pi@reifeos-test.local journalctl -u reifeos -p
warning -n 20` den Grund, zum Beispiel einen belegten Port (`api_unavailable`).

Dann im Browser am Mac `http://reifeos-test.local:8080/api/docs` öffnen. Die Seite listet
alle Endpunkte. `GET /api/auth` aufklappen, „Try it out“, „Execute“: Die Antwort ist
`{"password_set": false, "logged_in": false}`, und im Log des Dienstes steht beim Start
`No password is set yet`.

### Passwort setzen und anmelden

Gleich nach dem Aufspielen das Passwort setzen, solange es niemand anderes im Netz tut.
Eine der beiden Möglichkeiten:

- Auf der Doku-Seite `POST /api/auth/setup` mit `{"password": "…"}` ausführen. Antwort
  204, und der Browser ist angemeldet.
- Oder auf dem Pi: `ssh -t pi@reifeos-test.local sudo -u reifeos reifeos password`, danach
  auf der Doku-Seite `POST /api/auth/login` mit dem Passwort.

Danach liefert `GET /api/system` auf der Doku-Seite Version, `simulator` oder
`raspberry_pi` und den Start des Dienstes. `curl` ohne Cookie bekommt weiter 401.
Ein zweites `POST /api/auth/setup` antwortet mit 409.

### Abmelden und Sperre

- `POST /api/auth/logout`, dann `GET /api/system`: 401 „nicht angemeldet“.
- Fünfmal `POST /api/auth/login` mit einem falschen Passwort, dann mit dem richtigen:
  429 „Zu viele falsche Passwörter, wieder möglich in 60 s.“ Nach einer Minute geht es
  wieder. `sudo -u reifeos reifeos events` zeigt `login_blocked` mit der Adresse des
  Macs.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

zeigt den Speicher des Dienstes in KB. Mit der API sind es etwa 15 MB mehr als vorher;
die Zahl bitte mitschicken.

## Betrieb und Einstellungen über die API

Dass jeder Endpunkt tut, was er soll, und dass beim Speichern während laufender Regelung
nichts verloren geht, prüfen die automatischen Tests, auch mit einem Lasttest am ganzen
Dienst. Am Test-Pi geht es darum, dass Einstellungen im laufenden Dienst ankommen, ohne
Neustart. Hardware braucht es dafür keine, mit Relais sieht man es aber am Klicken.

### Aufspielen und anmelden

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Dann `http://reifeos-test.local:8080/api/docs` öffnen und mit `POST /api/auth/login`
anmelden. Die neuen Endpunkte stehen unter „Betrieb“, „Einstellungen“,
„Reifeprogramme“, „Kalibrierung“ und „Verlauf“.

### Status, Start und Stopp

- `GET /api/status`: Messwerte, Sollwerte, Relais. `climate_mean` sind die Werte, die
  auch das Display zeigt.
- `PUT /api/control` mit `{"running": false}`: Die Relais gehen aus. Auf dem Pi zeigt
  `sudo -u reifeos reifeos control` „angehalten“, `sudo -u reifeos reifeos events`
  „Regelung angehalten (im Browser)“. Mit `{"running": true}` wieder starten.

### Eine Einstellung ohne Neustart

1. `GET /api/settings` und unter `values.timers.exhaust` die Abluft-Zeiten notieren.
2. `PATCH /api/settings` mit `{"timers": {"exhaust": {"on_s": 60, "off_s": 60}}}`. Die
   Antwort nennt unter `changed` alte und neue Zeiten. Innerhalb von zwei Minuten schaltet
   die Abluft im Minutentakt (`GET /api/status`, `relays.exhaust_fan`), ohne Neustart.
3. Mit den notierten Zeiten zurückstellen. `sudo -u reifeos reifeos events` zeigt beide
   Änderungen als `settings_changed`.
4. Ein ungültiger Wert, etwa `{"climate": {"setpoint_humidity": 120}}`: Antwort 422 mit
   dem Grund, und `GET /api/settings` zeigt, dass sich nichts geändert hat.

### Speichern unter Last

Am Mac 200-mal hintereinander speichern (ein leeres Objekt ändert nichts, geht aber den
ganzen Weg bis in die Datenbank und erzeugt je ein Ereignis):

```sh
PI=http://reifeos-test.local:8080
curl -s -c /tmp/reifeos.cookie -H 'content-type: application/json' \
  -d '{"password": "DEIN-PASSWORT"}' $PI/api/auth/login
for i in $(seq 200); do
  curl -s -o /dev/null -w '%{http_code}\n' -b /tmp/reifeos.cookie -X PATCH \
    -H 'content-type: application/json' -d '{"monitoring": {}}' $PI/api/settings
done | sort | uniq -c
```

Erwartet ist nur `200 200`. Danach auf der Doku-Seite `GET /api/history/measurements` mit
`points` 100 und `start` = jetzt minus 600 Sekunden (`date +%s` zeigt jetzt): Unter `ts`
steht etwa jede Minute ein Wert, auch während der Schleife lief.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Vorher waren es 75 MB. Die Zahl nach der Schleife bitte mitschicken.

## Live-Daten im Browser

Bestanden ist die Prüfung, wenn eine Änderung im Simulator ohne Neuladen im Browser
erscheint. Die automatischen Tests prüfen das schon mit dem ganzen Dienst; am Test-Pi
sieht man es mit eigenen Augen, über das echte Netz. Hardware braucht es keine.

### Aufspielen und die Live-Seite öffnen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

1. `http://reifeos-test.local:8080/api/docs` öffnen und mit `POST /api/auth/login`
   anmelden (falls die letzte Sitzung nicht mehr gilt).
2. Im selben Browser einen zweiten Tab mit `http://reifeos-test.local:8080/api/live/view`.
   Oben steht grün „verbunden“, darunter Uhrzeit am Pi, Klima, Sollwerte, Relais und
   Schalter. Alle 10 Sekunden kommt eine neue Messrunde (Uhrzeit springt), ohne dass die
   Seite neu lädt.

### Eine Änderung im Simulator

Auf dem Pi:

```sh
ssh pi@reifeos-test.local
sudo -u reifeos reifeos simulate switch closed
```

Auf der Live-Seite wechselt „Schalter“ innerhalb einer Sekunde auf „geschlossen“ und
leuchtet kurz gelb, nicht erst mit der nächsten Messrunde. Danach:

```sh
sudo -u reifeos reifeos simulate power failed   # in der Liste: Ereignis power_failed
sudo -u reifeos reifeos simulate reset          # alles wieder normal
```

### Aus dem anderen Tab

- In der Doku-Seite `PUT /api/control` mit `{"running": false}`: Auf der Live-Seite steht
  sofort „angehalten“, in der Liste das Ereignis `control_stopped`. Mit `{"running": true}`
  wieder starten.
- `PATCH /api/settings` mit `{"climate": {"setpoint_temperature": 13}}`: Die Sollwerte
  ändern sich sofort. Danach auf den alten Wert zurückstellen.
- Zweimal die Live-Seite offen (auch am Handy im selben WLAN, nach dem Anmelden dort):
  beide zeigen dasselbe.

### Abmelden und neu starten

- `sudo systemctl restart reifeos` auf dem Pi: Die Live-Seite zeigt „getrennt (1012 …)“ und
  verbindet sich nach ein paar Sekunden von selbst wieder.
- In der Doku-Seite `POST /api/auth/logout`: Spätestens nach einer Minute zeigt die
  Live-Seite „nicht angemeldet“.

### Speicher

Mit offener Live-Seite:

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Vorher waren es 79 MB. Die Zahl bitte mitschicken.

## Benachrichtigungen und MQTT

Bestanden ist die Prüfung, wenn für jeden Kanal über die API eine Testnachricht ausgelöst
werden kann, die ankommt. Prüfen kannst du E-Mail, Pushover, WhatsApp über OpenWA und
MQTT; Telegram prüfen die automatischen Tests gegen einen Ersatz-Server. Die Zugangsdaten
trägst du selbst ein, sie landen nur auf dem Pi.

### Aufspielen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

`http://reifeos-test.local:8080/api/docs` öffnen und mit `POST /api/auth/login` anmelden.
Alle Endpunkte stehen unter „Benachrichtigungen“.

### Kanäle eintragen und testen

Jeweils mit „Try it out“ erst `PUT`, dann `POST …/test`. Kommt 204, hat der Server die
Nachricht angenommen; sie sollte gleich ankommen. Bei 502 steht in `detail`, warum nicht.
Beides steht auch im Journal, ohne Zugangsdaten:

```sh
ssh pi@reifeos-test.local 'journalctl -u reifeos --since "-1h" --no-pager | grep -E "Test message|Testnachricht"'
```

Kommt eine E-Mail trotz 204 nicht an, hat der Mailserver sie angenommen: dann im Spam
nachsehen und bei Mails an dich selbst unter „Gesendet“. Viele Anbieter wollen für SMTP ein
App-Passwort oder eine Freischaltung in ihren Einstellungen.

- **E-Mail** `PUT /api/notifications/email`:

  ```json
  {"host": "smtp.example.org", "port": 587, "username": "du@example.org",
   "password": "…", "recipients": ["du@example.org"]}
  ```

  Port 465 nimmt SSL, 587 STARTTLS. Absender ist der Benutzername, sonst `"sender"`.
- **Pushover** `PUT /api/notifications/pushover`: `{"user_key": "…", "api_token": "…"}`
  (User Key von pushover.net, Token einer dort angelegten Anwendung).
- **WhatsApp** `PUT /api/notifications/openwa`: dieselbe Adresse, derselbe API-Key und
  dieselbe Session wie im ioBroker-Adapter, dazu deine Nummer:

  ```json
  {"url": "http://192.168.1.100:2785", "api_key": "…", "session": "…",
   "chat_id": "+49 151 12345678"}
  ```

- **MQTT** `PUT /api/notifications/mqtt`: `{"host": "192.168.1.5"}`, dazu `username`,
  `password` und `topic`, falls dein Broker das braucht. Die Testnachricht steht dann unter
  `<topic oder reifeos-test>/test`, und alle 10 Sekunden kommen die Werte unter
  `…/status/…` (im ioBroker-Objektbaum des MQTT-Adapters oder mit
  `mosquitto_sub -h 192.168.1.5 -t 'reifeos-test/#' -v`).

Danach `GET /api/notifications`: Passwort, Token und Key stehen dort als `***`. Schickst du
ein `PUT` mit `***` statt des Passworts, bleibt das gespeicherte.

### Nur für den Dienst lesbar

```sh
ssh pi@reifeos-test.local 'sudo ls -l /var/lib/reifeos/credentials.json'
```

`-rw------- 1 reifeos reifeos`: nur der Dienst liest sie. In der Datenbank stehen keine
Zugangsdaten.

### Ein Ereignis wirklich melden

`PATCH /api/settings` mit

```json
{"notifications": {"events": {"switch_closed": ["email", "pushover", "openwa"]}}}
```

Dann auf dem Pi:

```sh
sudo -u reifeos reifeos simulate switch closed
sudo -u reifeos reifeos simulate reset
```

Auf allen drei Kanälen kommt „ReifeOS reifeos-test: Schalter geschlossen“. Danach die
Auswahl so einstellen, wie du sie haben willst (`null` für ein Ereignis entfernt es).

### Ein Kanal, der nicht geht

Bei E-Mail ein falsches Passwort eintragen und das Ereignis noch einmal auslösen. Nach
gut 5 Minuten steht in `GET /api/events` `notification_failed` mit dem Grund. Danach das
richtige Passwort wieder eintragen.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Vorher waren es 60 MB (ohne Anmeldung seit dem Start). Mit MQTT verbunden rechne ich mit
etwa 2 MB mehr. Die Zahl bitte mitschicken.

## Systemhelfer: Netzwerk, Uhr, Neustart, Backup

Bestanden ist die Prüfung, wenn sich WLAN, Hotspot, Uhrzeit, Neustart und Backup über die API
auslösen lassen und der Dienst keinen sudo-Eintrag hat. Die Display-Firmware prüfen nur
die automatischen Tests, solange am Test-Pi kein Display hängt.

Zwei Dinge vorher:

- **Netzwerkkabel:** Beim Hotspot und beim WLAN-Wechsel verlässt der Pi kurz sein WLAN.
  Hängt er zusätzlich am Kabel, bleibt die API die ganze Zeit erreichbar. Ohne Kabel geht
  es auch, dann musst du dich mit Handy oder Mac in den Hotspot hängen (siehe unten).
- **NFS-Freigabe für das Backup:** auf dem NAS eine Freigabe mit NFS-Zugriff für die
  Adresse des Test-Pi, Schreibrecht für root (bei Synology unter „NFS-Berechtigungen“:
  Squash „Keine Zuordnung“ oder „root zu admin zuordnen“). Die Freigabe, die Pi-Ager für
  sein Backup benutzt, geht auch; ReifeOS legt nur eigene Dateien an und löscht nur
  solche mit seinem Namen.

### Aufspielen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Dabei installiert `install.sh` beim ersten Mal das Paket `nfs-common` und richtet den
Systemhelfer ein. Dann prüfen:

```sh
ssh pi@reifeos-test.local 'sudo -l -U reifeos; systemctl is-active reifeos-helper.socket; ls -l /run/reifeos-helper.sock'
```

Erwartet: „User reifeos is not allowed to run sudo …“, `active` und
`srw-rw---- 1 root reifeos … /run/reifeos-helper.sock`. Endpunkte unter „System“ und
„Display“ in `http://reifeos-test.local:8080/api/docs` (vorher anmelden).

### Netzwerk ansehen

`GET /api/system/network`: unter `wifi` dein WLAN mit Signal und `country`, unter
`saved` die gespeicherten WLANs (vom Raspberry Pi Imager meist „preconfigured“). Danach
`POST /api/system/network/scan`: die WLANs in der Nähe. Der Helfer läuft jetzt und beendet
sich nach einer Minute wieder:

```sh
ssh pi@reifeos-test.local 'systemctl status reifeos-helper --no-pager | head -5'
```

### Uhr und Zeitzone

`GET /api/system/time` zeigt Zeit, Zeitzone und `synchronized: true`. Ein
`PUT /api/system/time` mit `{"time": 1766400000}` muss deshalb mit 409 abgelehnt werden
(die Uhr kommt aus dem Internet). `PUT /api/system/time/zone` mit
`{"zone": "Europe/Berlin"}` geht und ändert nichts, wenn sie schon stimmt.

### Hotspot

`PUT /api/system/network/hotspot` mit `{"ssid": "ReifeOS-Test", "password": "mindestens8"}`
(ein Passwort deiner Wahl, 8 bis 63 Zeichen), dann `POST /api/system/network/hotspot/start`.
Die Antwort kommt sofort, eine Sekunde später ist das WLAN „ReifeOS-Test“ zu sehen.

- Mit Kabel: `GET /api/system/network` zeigt unter `hotspot` `active: true`.
- Ohne Kabel: Handy oder Mac mit „ReifeOS-Test“ verbinden und
  `http://10.42.0.1:8080/api/docs` öffnen, dort neu anmelden.

Dann `POST /api/system/network/hotspot/stop`: der Pi geht zurück in dein WLAN (ohne Kabel
wieder unter `reifeos-test.local`). Falls etwas hängen bleibt: Ein Neustart bringt immer
das normale WLAN zurück.

### WLAN wechseln, mit falschem Passwort

`PUT /api/system/network/wifi` mit deinem WLAN-Namen und einem falschen Passwort:

```json
{"ssid": "<dein WLAN>", "password": "falschfalsch", "country": "DE"}
```

Antwort 202. Ohne Kabel ist der Pi jetzt bis zu einer Minute weg. Danach zeigt
`GET /api/system/network` unter `last_change` `ok: false` mit „Das WLAN-Passwort stimmt nicht. Zurück auf …“
und der Pi ist wieder in deinem WLAN wie vorher. Mit dem richtigen Passwort wiederholt,
steht dort `ok: true`, und unter `saved` gibt es „reifeos-wlan“ mit `reifeos: true`.

### Backup

`PUT /api/system/backup` mit deiner Freigabe:

```json
{"share": "192.168.1.10:/volume1/backup", "keep": 3}
```

Dann `POST /api/system/backup` (202) und nach ein paar Sekunden `GET /api/system/backup`:
unter `last` `ok: true` und der Dateiname, etwa `ReifeOS-reifeos-test_2026-12-23-101500.tar.gz`.
Die Datei liegt auf dem NAS; darin sind `reifeos.sqlite3`, `reifeos.toml`,
`credentials.json` (falls eingerichtet) und `manifest.json`. Viermal sichern: Danach liegen
dort nur noch drei. Geht es nicht, steht der Grund in `last.message` (etwa „Das NAS
verweigert den Zugriff …“) und als Ereignis `backup_failed`; Einzelheiten mit

```sh
ssh pi@reifeos-test.local 'journalctl -u reifeos-helper --since "-10min" --no-pager'
```

### Neustart

`POST /api/system/reboot`: Nach etwa einer Minute ist der Pi wieder da, in
`GET /api/events` stehen `system_reboot` und danach `service_started`.
`POST /api/system/poweroff` nur, wenn du an den Stecker kommst: Der Pi bleibt aus, bis der
Strom einmal weg war.

### Display-Firmware

Ohne Display am Test-Pi antwortet `GET /api/display/firmware` mit 503 „Es ist kein
Nextion-Display eingerichtet.“ Mit Display (angeschlossen wie unter „Nextion-Display“):
`connected: true` und die Firmware-Nummer des Displays. Aufspielen geht am einfachsten im
Browser, siehe nächster Abschnitt. Das Display ist dann je nach Modell 5 bis 8 Minuten
beschäftigt und zeigt danach die Hauptseite.

### Firmware „ReifeOS“ für das Display

Geht nur mit einem echten Display (Modell mit K oder T im Namen, zum Beispiel NX3224K028).
Mit dem NX3224K028 im Schrank hat das Aufspielen in beide Richtungen geklappt (23.12.2026).
Bei einem anderen Modell vorher bereitlegen, womit es sicher zurückgeht: eine microSD-Karte
(FAT32) mit nur Pi-Agers unveränderter `pi-ager.tft` für das Modell (siehe „Nextion-Display“).

1. Im Browser „Hardware“ > „Display“: Dort stehen das Modell und „Firmware: Classic
   Pi-Ager“. „ReifeOS“ ausgewählt lassen, „Aufs Display spielen“. Eine Datei braucht es nicht.
2. Das Display zeigt den Fortschritt, 5 bis 8 Minuten lang. Danach kommt kurz das Startbild:
   auf Schwarz das Logo, darunter „ReifeOS“ und „startet“, ganz unten Punkte, alles mittig.
   Dann kommt die Startseite mit den großen Zahlen. Im Browser steht „Firmware: ReifeOS“.
3. Alle vier Seiten und das Licht antippen. Trifft jeder Tipp die Taste, auf die du drückst?
   Sind alle Farben richtig (Zahlen fast weiß, aktive Seite rötlich)? Baut sich eine Seite in
   weniger als einer Sekunde auf?
4. „Regelung“: + gedrückt halten, dann „Speichern“. „Anhalten“ fragt nach; nach 5 Sekunden
   ohne zweiten Tipp steht wieder „Anhalten“ da.
5. „Mehr“: den QR-Code mit dem Handy öffnen. „Dunkel nach“ durchtippen, danach unten jede
   Taste noch einmal: Alle müssen weiter reagieren.
6. Eine Minute warten: Das Display wird dunkel. Die erste Berührung macht es nur hell.
7. Dem Display kurz den Strom nehmen: Spätestens 10 Sekunden später ist die Seite wieder da.
8. `sudo systemctl stop reifeos`: „ReifeOS ist beendet“. Danach wieder starten.

Zurück zu Pi-Agers Seiten geht es genauso, mit „Classic Pi-Ager“. Zeigt das
Display nach dem Aufspielen einen Fehler oder gar nichts, die vorbereitete microSD-Karte ins
Display stecken und den Strom einmal aus- und einschalten.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Vorher waren es 69 MB. Der Dienst selbst wächst kaum; der Helfer läuft nur bei Bedarf
und braucht dann etwa 20 MB, die er nach einer Minute wieder freigibt. Die Zahl bitte
mitschicken.

## Webcam

Bestanden ist die Prüfung, wenn sich ein aktuelles Bild über die API abrufen lässt. Am
Test-Pi geht das vorerst nur mit dem Bild des Simulators: Die Webcam hat einen
Micro-USB-Stecker für den Zero 2 W, der Pi 4 hat nur USB-A-Buchsen. Mit der echten Webcam
prüfen wir es beim Testlauf am Zero 2 W, oder früher mit einem Adapter von
USB-A-Stecker auf Micro-USB-Buchse. Wie ReifeOS mit der Webcam spricht, prüfen bis dahin
die automatischen Tests an einer nachgebildeten Webcam.

### Aufspielen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
ssh pi@reifeos-test.local 'id reifeos'
```

`install.sh` nimmt den Dienstbenutzer in die Gruppe `video` auf; `id reifeos` zeigt sie
mit an.

### Ohne Webcam

```sh
ssh pi@reifeos-test.local 'reifeos camera --list'
```

Erwartet: Die Videogeräte des Pi 4 selbst (`bcm2835-codec`, `bcm2835-isp` und so weiter)
mit „kein JPEG“ oder „keine Bilder“, aber keins mit „JPEG, geeignet“. `reifeos camera`
ohne `--list` sagt dann „Kein Bild: Keine Webcam mit JPEG-Bildern unter …“. Ist noch
`camera = false` eingestellt, antwortet `GET /api/camera` (unter „Webcam“ in
`http://reifeos-test.local:8080/api/docs`, vorher anmelden) mit 503 „Es ist keine Webcam
eingerichtet.“

### Bild des Simulators

In `/etc/reifeos/reifeos.toml` unter `[hardware]`:

```toml
camera = true
```

```sh
ssh pi@reifeos-test.local 'sudo systemctl restart reifeos'
```

Dann im Browser, wenn du angemeldet bist: `http://reifeos-test.local:8080/api/camera`.
Erwartet: das feste Bild des Simulators.

### Mit der Webcam (später)

Webcam anstecken, dann:

```sh
reifeos camera --list          # die Webcam mit "JPEG, geeignet"
reifeos camera /tmp/bild.jpg   # "Bild von /dev/videoN: 640 x 480, ... kB in 1,0 s"
```

Am Test-Pi mit Simulator dazu unter `[simulator]` `real_camera = true` und den Dienst neu
starten; am Zero 2 W mit `backend = "raspberry_pi"` reicht `camera = true`. Danach
`http://<name-des-pi>.local:8080/api/camera` im Browser: ein frisches Bild, bei jedem
Neuladen ein neues. Zieht man die Webcam ab, kommt 502 mit „Keine Webcam …“ oder „… ist
nicht mehr da (abgezogen?)“, nach dem Anstecken geht es ohne Neustart wieder.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Vorher waren es 62 MB. Die Webcam kostet den Dienst fast nichts: Sie läuft nur, während
ein Bild aufgenommen wird, und das Bild wird nicht umgerechnet. Die Zahl bitte mitschicken.

## Anmeldung in der Oberfläche

Bestanden ist die Prüfung, wenn der Login gegen den Test-Pi funktioniert und die CI das Frontend
baut und testet. `deploy.sh` baut die Oberfläche mit; dafür braucht der Mac einmal `npm ci` im
Ordner `frontend` (siehe [Einrichtung](einrichtung.md#entwicklungsumgebung-am-mac)).

### Aufspielen

```sh
git pull
cd frontend && npm ci && cd ..
backend/deploy/deploy.sh pi@reifeos-test.local
```

### Anmelden

1. `http://reifeos-test.local:8080/` im Browser öffnen. Erwartet: die Seite „Anmelden“ (das
   Passwort ist seit „API und Login“ gesetzt). Ein schon angemeldeter Browser kommt direkt zur
   Übersicht; dann erst „Abmelden“.
2. Ein falsches Passwort: „Das Passwort ist falsch.“ unter dem Feld.
3. Das richtige Passwort: die Übersicht mit Version, Hardware „Simulator“ und der
   Startzeit des Dienstes.
4. Seite neu laden: Du bleibst angemeldet. „Abmelden“ führt zurück zur Anmeldung, und
   `http://reifeos-test.local:8080/` zeigt dann wieder die Anmeldung.
5. Am Handy im selben WLAN dieselbe Adresse: Die Seite passt aufs Display, mit dunklem
   Design, wenn das Handy dunkel eingestellt ist.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Vorher waren es 64 MB. Die Oberfläche liegt nur als Dateien im Paket und wird beim
Abruf von der Karte gelesen; der Dienst sollte kaum wachsen, auch nicht nach mehreren
Anmeldungen (vor der Einstellung `MALLOC_MMAP_THRESHOLD_` im Dienst waren es danach etwa
20 MB mehr). Die Zahl bitte mitschicken.

## Design und Navigation

Bestanden ist die Prüfung, wenn alle Seiten im endgültigen Design stehen und sich hell und
dunkel umschalten lassen. `deploy.sh` holt die neuen Pakete (Reka UI, Symbole, Schrift)
selbst mit `npm ci`.

### Aufspielen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

### Am Rechner

1. `http://reifeos-test.local:8080/` öffnen und anmelden. Erwartet: links die Seitenleiste
   wie im Mockup, mit Logo, sechs Seiten, darunter „Einstellungen“ mit Regelung, Hardware,
   Benachrichtigungen und System. Die Schrift ist Archivo wie in den Mockups.
2. Jede Seite anklicken: oben ihr Titel, links ist sie markiert. „System“ zeigt Version,
   Hardware und Startzeit.
3. Unten in der Seitenleiste die drei Knöpfe: Sonne = hell, Mond = dunkel, der dritte =
   wie das Gerät. Auf „Dunkel“ und neu laden: Die Seite bleibt dunkel und blitzt beim
   Laden nicht hell auf.
4. „Abmelden“ unten in der Seitenleiste führt zur Anmeldung.

### Am Handy

1. Dieselbe Adresse im Browser. Erwartet: oben „ReifeOS“ mit Logo und Glocke, unten fünf
   Tabs (Übersicht, Verlauf, Programme, Webcam, Mehr), nichts lässt sich seitlich
   verschieben.
2. „Mehr“: Waagen, Ereignisse, die Einstellungen, darunter „Darstellung“ und „Abmelden“.
   Auf „Waagen“: Der Titel oben heißt „Waagen“, unten bleibt „Mehr“ markiert.
3. Unter „Darstellung“ zwischen Hell, Dunkel und Automatisch wechseln.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Am Dienst ändert sich nichts; nach PR 31 und ein paar Anmeldungen sollte er wieder bei
etwa 64 MB liegen.

## Übersicht

Bestanden ist die Prüfung, wenn die Übersicht dem Mockup entspricht und sich live über den
WebSocket aktualisiert.

### Aufspielen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Damit die Schrankgrafik alles zeigt, was sie kann, darf der Simulator Kernfühler, Waagen
und Außenfühler nachbilden. Nur wenn der Test-Pi mit `backend = "simulator"` läuft, in
`/etc/reifeos/reifeos.toml` unter `[hardware]` ergänzen:

```toml
meat_probes = 1
scales = 2
external_sensor = true
```

und den Dienst neu starten: `sudo systemctl restart reifeos`.

### Am Rechner

1. `http://reifeos-test.local:8080/` öffnen. Erwartet: links der Schrank wie im Mockup,
   oben im Display Temperatur und Feuchte mit Sollwert, Relais-Schilder an ihrem Platz
   (Abluft, Umluft, Befeuchter, Heizung, Kühlung), eingeschaltete dunkel. Mit dem
   Simulator wie oben: Waage 1 und 2 und Kern 1 an den Stangen, darunter der Außenfühler.
2. Oben rechts „Regelung läuft“, die Betriebsart, die Uhrzeit des Pi und „Anhalten“.
3. Live: Die Werte im Display ändern sich etwa alle 10 Sekunden, ohne neu zu laden.
4. Läuft ein Reifeprogramm, steht es rechts mit Tag, nächstem Phasenwechsel und vier
   Phasen; sonst „Gerade läuft kein Reifeprogramm.“ Zum Ausprobieren am Mac eines
   starten (Programm 1, ab Phase 2; welche es gibt, zeigt `GET /api/programs`):
   ```sh
   PI=http://reifeos-test.local:8080
   curl -s -c /tmp/reifeos.cookie -H 'content-type: application/json' \
     -d '{"password": "DEIN-PASSWORT"}' $PI/api/auth/login
   curl -s -b /tmp/reifeos.cookie -H 'content-type: application/json' \
     -d '{"program_id": 1, "phase": 2}' $PI/api/program-run
   ```
   Die Übersicht zeigt es sofort. Beenden: dasselbe mit `-X DELETE` und ohne `-d …`.
5. „Anhalten“: Es kommt eine Rückfrage. „Abbrechen“ lässt alles laufen, „Anhalten“
   schaltet alle Relais aus, oben steht „Angehalten“. „Starten“ schaltet zurück.

### Live in zwei Fenstern

1. Die Übersicht am Rechner und am Handy öffnen.
2. Am Rechner „Anhalten“ und bestätigen. Erwartet: Am Handy steht innerhalb einer Sekunde
   „Angehalten“, alle Kacheln sind hell. „Starten“ am Handy, am Rechner läuft es wieder.

### Verbindung weg und wieder da

1. Übersicht offen lassen, am Pi `sudo systemctl restart reifeos`.
2. Erwartet: oben „Keine Verbindung zum Pi …“, die Werte werden blass. Sobald der Dienst
   wieder läuft (einige Sekunden), verschwindet der Hinweis von selbst, ohne neu zu laden.

### Am Handy

Wie im Handy-Mockup: Statuszeile mit „Anhalten“, Temperatur und Feuchte groß, das
Reifeprogramm als Karte (antippen führt zu den Reifeprogrammen), acht Relais-Kacheln,
darunter Waagen und Fühler.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Jede offene Übersicht hält eine WebSocket-Verbindung; mit zwei offenen Fenstern sollte
der Dienst bei etwa 64 MB bleiben.


## Verlauf (Diagramme)

Fertig, wenn: 30 Tage Verlauf lassen sich auf dem Handy flüssig ansehen und zoomen.

Den Branch wie gewohnt auf den Test-Pi bringen: `backend/deploy/deploy.sh pi@reifeos-test.local`.
Die neue Migration (Sollwert und Abtauen je Messung) läuft beim Start von selbst.

### 30 Tage echter Verlauf auf dem Test-Pi

Der Test-Pi hat bisher nur den Simulator-Verlauf seit seiner Einrichtung. Für 30 Tage
den Pi-Ager-Verlauf in eine frische Datenbank übernehmen; die bisherige bleibt daneben
liegen. Am Mac:

```sh
scp ~/ReifeOS-Daten/pi-ager-2026-12-21.sqlite3 pi@reifeos-test.local:/tmp/pi-ager.sqlite3
ssh -t pi@reifeos-test.local
```

Auf dem Pi:

```sh
sudo systemctl stop reifeos
sudo sh -c 'cd /var/lib/reifeos && mkdir vor-4.4 && mv reifeos.sqlite3* vor-4.4/'
sudo -u reifeos reifeos import-piager /tmp/pi-ager.sqlite3   # dauert einige Minuten
sudo -u reifeos reifeos password                              # neue Datenbank, neues Passwort
sudo systemctl start reifeos
```

Zurück zur alten Datenbank: Dienst stoppen, `reifeos.sqlite3*` löschen, die Dateien aus
`vor-4.4/` zurückschieben, starten.

Wie schnell der Pi 30 Tage liefert (am Mac, `DEIN-PASSWORT` ersetzen):

```sh
PI=http://reifeos-test.local:8080
curl -s -c /tmp/reifeos.cookie -H 'content-type: application/json' \
  -d '{"password": "DEIN-PASSWORT"}' $PI/api/auth/login
END=$(date +%s); START=$((END - 30*86400))
for p in 350 1000; do
  curl -s -o /dev/null -b /tmp/reifeos.cookie -w "$p Werte: %{time_total} s, %{size_download} Byte\n" \
    "$PI/api/history/measurements?start=$START&end=$END&points=$p"
done
curl -s -o /dev/null -b /tmp/reifeos.cookie -w "Relais: %{time_total} s\n" \
  "$PI/api/history/relays?start=$START&end=$END&points=1000"
```

Erwartet: jede Abfrage unter einer Sekunde (am Entwicklungsrechner 0,05 bis 0,1 s).

### Am Rechner

1. „Verlauf“ öffnen. Erwartet: Temperatur, Luftfeuchte, Gewicht (je Waage), Fleischfühler
   und darunter die Relais, alle mit denselben Uhrzeiten. Links der neueste Wert.
2. „30 Tage“: Die Diagramme füllen sich in etwa einer Sekunde. Vom Pi-Ager-Verlauf sind
   bis zum Tag der Kopie Linien zu sehen, dann eine Lücke bis heute.
3. Mit der Maus über ein Diagramm fahren: Ein Strich folgt in allen Diagrammen, links
   stehen die Werte an dieser Stelle und oben die Uhrzeit.
4. Einen Bereich markieren (ziehen): Es wird hineingezoomt, nach einem Moment mit feinerer
   Auflösung. „Ganzer Zeitraum“ oder ein Doppelklick geht zurück.
5. „Übersicht“: Rechts unter dem Reifeprogramm Temperatur, Feuchte und Relais der letzten
   24 Stunden. Mit dem Simulator kommt jede Minute ein Wert dazu, ohne neu zu laden.
6. Sollwert und Abtauen: Neue Messungen speichern den Sollwert (schwarze Linie, im dunklen
   Design weiß) und ob der Schrank abtaut (grau hinterlegt). Der Pi-Ager-Verlauf hat beides
   nicht; mit dem Simulator ist der Sollwert nach einigen Minuten als Linie da.
7. Neben einem Diagramm den Haken bei einem Messwert wegnehmen, etwa „Kern 2“: Seine Linie
   verschwindet, die Achse passt sich den übrigen an. Nach dem Neuladen der Seite ist er
   immer noch aus, bis der Haken wieder da ist.

### Am Handy

1. „Verlauf“ antippen, „30 Tage“. Erwartet: Die Werte stehen über ihren Diagrammen, die
   Relais als Streifen mit ihrem Symbol, alle Diagramme beginnen an derselben Stelle.
2. Mit zwei Fingern auseinanderziehen: Es zoomt ohne Ruckeln, ein Finger verschiebt nach
   links und rechts. Auf und ab wischen scrollt die Seite wie sonst.
3. „Ganzer Zeitraum“ geht zurück.

Das ist der eigentliche Prüfpunkt: Zoomen und Verschieben sollen sich auf deinem
Handy flüssig anfühlen. Am Entwicklungsrechner zeichnet der Browser dabei 60 Bilder in der
Sekunde; bei auf ein Viertel gedrosseltem Prozessor sinkt es dort auf etwa 36, weil der
Testbrowser ohne Grafikkarte zeichnet.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Die Diagramme rechnet der Browser; der Pi mittelt nur in der Datenbank. Nach einigen
Abfragen über 30 Tage sollte der Dienst bei etwa 64 MB bleiben.

## Einstellungen und Reifeprogramme

Fertig, wenn: Alles aus der heutigen Einstellungsseite ist bedienbar, und jedes Speichern
meldet Erfolg oder einen Fehler.

Den Branch wie gewohnt auf den Test-Pi bringen: `backend/deploy/deploy.sh pi@reifeos-test.local`.
Die Datenbank aus „Verlauf (Diagramme)“ (mit den Pi-Ager-Programmen) passt dafür gut.

### Regelung

1. „Regelung“ öffnen (am Rechner links unter „Einstellungen“, am Handy unter „Mehr“).
   Erwartet: Betriebsart und Sollwerte, Umluft und Abluft, Schaltpunkte mit den drei
   Offset-Tabellen, Entfeuchten, Kühlung, Kompressor prüfen, Abtauen, Licht und UV,
   Überwachung. Mit Pi-Agers Einstellungsseite vergleichen: fehlt etwas?
2. Die Solltemperatur ändern. Erwartet: Unten erscheint „Nicht gespeichert:
   Solltemperatur von … auf …“ mit „Verwerfen“ und „Speichern“.
3. Auf eine andere Seite gehen. Erwartet: die Rückfrage „Änderungen verwerfen?“.
   „Bleiben“.
4. „Speichern“. Erwartet: „Gespeichert: …“ in Grün, die Übersicht zeigt den neuen Sollwert.
5. Einen Fehler auslösen: „Temperatur Grenzwert tief“ auf 50 (über „hoch“) und speichern.
   Erwartet: der Grund vom Dienst in Rot, die Änderung bleibt ungespeichert. „Verwerfen“.

### Sollwerte ändern mit laufendem Programm

1. Unter „Reifeprogramme“ ein Programm wählen, „Starten“, z. B. ab Phase 2.
2. In der Übersicht „Sollwerte ändern“ (am Handy unter den Messwerten). Die Temperatur
   mit Plus erhöhen. Erwartet: „vorher …“, der Hinweis, wann das Programm die Werte
   wieder umstellt, und der Schalter „Auch in Phase 2 von „…“ speichern“.
3. Schalter an, „Übernehmen“. Erwartet: Die Übersicht zeigt den neuen Sollwert; im
   Programm steht er in Phase 2; unter „Ereignisse“ (oder `reifeos events`) „… Auch in
   Phase 2 von „…“ gespeichert.“

### Reifeprogramme

1. Eine Phase des laufenden Programms aufklappen, die Feuchte ändern, „Speichern“.
   Erwartet: „Gespeichert: Phase …, Luftfeuchte von … auf …“. Ist es die laufende
   Phase, stellt die Regelung den Wert sofort um (Übersicht).
2. „Exportieren“ → „CSV für Pi-Ager“ und die Datei mit einem Texteditor ansehen. Erwartet: dieselben
   Spalten wie Pi-Agers Export, beginnend mit `modus,setpoint_humidity,…`. (Pi-Ager
   selbst bleibt dafür unberührt.)
3. Dieselbe Datei umbenennen und mit „Importieren“ wieder einlesen. Erwartet: ein
   neues Programm mit dem Dateinamen als Namen. Noch einmal importieren: „Es gibt schon
   ein Reifeprogramm …“.
4. „Neues Programm“, Namen eingeben, eine Phase hinzufügen, speichern. „Duplizieren“,
   dann die Kopie löschen (mit Rückfrage).
5. Am Handy: Liste, ein Programm antippen, „Alle Programme“ führt zurück.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Die Seiten rechnen im Browser; der Dienst sollte bei etwa 64 bis 67 MB bleiben.

## Verwaltung

Fertig, wenn: Alles aus den heutigen Seiten Admin und Benachrichtigungen ist erreichbar.

Den Branch wie gewohnt auf den Test-Pi bringen: `backend/deploy/deploy.sh pi@reifeos-test.local`.
Am Rechner stehen die Seiten links unter „Einstellungen“, am Handy unter „Mehr“.

### Benachrichtigungen

1. „Benachrichtigungen“ öffnen. Erwartet: die Kanäle, die du schon eingerichtet hast,
   als „eingerichtet“, MQTT mit „verbunden“.
2. Bei E-Mail „Ändern“. Erwartet: Server, Port und Empfänger stehen drin, das Passwort
   ist leer mit „Gespeichert. Leer lassen, um es zu behalten.“ Nichts ändern,
   „Speichern“, dann „Test senden“. Erwartet: „Testnachricht über E-Mail verschickt.“
   und die Mail kommt an (das Passwort blieb also erhalten).
3. „Test senden“ auch bei Pushover, OpenWA und MQTT. Ein Fehler steht in Rot direkt beim
   Kanal.
4. In „Welche Ereignisse wohin“ bei „Strom wieder da“ Pushover ankreuzen und als Summer
   „kurz“ wählen. Erwartet: unten „Nicht gespeichert: Strom wieder da: Pushover, Summer
   kurz“. „Speichern“, Seite neu laden: der Haken ist noch da. Danach wieder entfernen.
5. Mit Pi-Agers Seite „Benachrichtigungen“ vergleichen: fehlt etwas?

### System

1. „System“ öffnen. Erwartet: WLAN mit Name, Signal und Adresse, die gespeicherten WLANs,
   Hotspot, Uhrzeit (aus dem Internet gestellt), Backup, Passwort, Neustart.
2. „Nach WLANs suchen“. Erwartet: die WLANs in der Nähe, das stärkste oben. Verbinden
   bitte nur, wenn du den Pi danach auch anders erreichst (Kabel oder Hotspot).
3. Backup: die NFS-Freigabe steht drin. „Backup jetzt“. Erwartet: „Backup läuft …“,
   danach das Ergebnis mit Uhrzeit.
4. Passwort: ein neues setzen und dich am Handy neu anmelden müssen; danach wieder das
   alte.
5. „Neu starten“ (mit Rückfrage). Erwartet: „Der Pi startet in 2 s neu“, nach etwa einer
   Minute ist die Seite wieder da.

### Waagen und Hardware

Am Test-Pi gibt es keine Wägezellen; die Waagen-Seite sagt dann „Es ist keine Waage
angeschlossen“. Den Assistenten probieren wir beim [Testlauf am Schrank](testlauf-schrank.md).

1. „Hardware“ öffnen. Erwartet oben „Verbaute Komponenten im Reifeschrank“ mit dem, was in
   `/etc/reifeos/reifeos.toml` steht, und darunter „Steht in /etc/reifeos/reifeos.toml auf
   dem Pi.“
2. Feuchte-Korrektur des Klimasensors auf 1,5 % stellen, speichern. Erwartet: Die Feuchte
   in der Übersicht steigt um 1,5. Danach zurück auf 0.
3. „Schalter“: Licht auf „nichts“, speichern, Tür bzw. Schalter öffnen. Erwartet: das
   Licht bleibt aus. Danach wieder „an, solange der Schalter offen ist“.
4. „Display“: Erwartet „Kein Display eingerichtet“ (am Test-Pi ohne Display).

### Teile im Schrank ändern

1. Bei „Verbaute Komponenten im Reifeschrank“ auf „Ändern“. Erwartet: der Dialog mit den Teilen, wie sie in
   der Datei stehen. Die Fleischfühler um einen erhöhen (oder die Webcam einschalten),
   „Speichern und neu starten“. Erwartet: „ReifeOS startet neu …“, nach etwa einer halben
   Minute „ReifeOS läuft mit den neuen Komponenten.“ und die neue Zahl in der Liste. Unter
   „Fleischfühler“ gibt es jetzt einen Eingang mehr.
2. Auf dem Pi nachsehen, was sich geändert hat:

   ```sh
   ssh pi@reifeos-test.local 'sudo diff /etc/reifeos/reifeos.toml.bak /etc/reifeos/reifeos.toml'
   ```

   Erwartet: nur die eine Zeile, Kommentare und die anderen Abschnitte stehen wie vorher.
   Danach im Dialog wieder den alten Wert einstellen.
3. Etwas, das nicht passt: Außensensor an, Art „MiThermometer (Bluetooth)“, Name leer
   lassen, speichern. Erwartet: der Grund in Rot im Dialog, ReifeOS startet nicht neu
   und die Datei bleibt, wie sie ist. Läuft der Test-Pi mit `real_mithermometer = true`
   unter `[simulator]`, gilt dasselbe für „Außensensor aus“.
4. Den Rückfall auf die alten Teile, wenn ReifeOS mit den neuen nicht anläuft, prüfen die
   automatischen Tests. Am Pi lässt er sich kaum auslösen, denn ein fehlendes Teil merkt
   ReifeOS erst beim Messen (als Alarm) und nicht beim Start. Falls du ihn doch einmal
   siehst: Im Dialog steht dann der Grund aus dem Journal und „Die alten Teile gelten
   wieder.“

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Erwartet: etwa 61 bis 67 MB.

## Weitere Seiten und App auf dem Handy

Fertig, wenn: Jede Seite von Pi-Ager hat ein Gegenstück, und die App lässt sich auf dem
Handy installieren.

Den Branch wie gewohnt auf den Test-Pi bringen: `backend/deploy/deploy.sh pi@reifeos-test.local`.
Welche Pi-Ager-Seite wo steckt, steht als Tabelle in `frontend/README.md` unter „Ereignisse,
Webcam, Was ist neu“. Bitte einmal mit Pi-Agers Menü vergleichen: fehlt etwas?

### Übersicht und Verlauf zeigen dasselbe

Dein Hinweis vom 22.12.: Der Schrank zeigte 22,3 °C und 64 %, der Verlauf daneben 22,5 °C
und 71 %. Der Schrank zeigte das Mittel der letzten 40 Minuten wie Pi-Agers Monitor, der
Verlauf die neueste Messung. Jetzt zeigen beide die neueste Messung (das Mittel bleibt am
Display und für die Grenzwerte).

1. Übersicht am Rechner öffnen, Verlauf auf „24 Std“. Erwartet: Temperatur und Feuchte im
   Schrank und neben den Diagrammen sind gleich und ändern sich zusammen.
2. Mit der Maus über ein Diagramm fahren. Erwartet: daneben die Werte an der Stelle; Maus
   weg, wieder die aktuellen.

### Ereignisse

1. „Ereignisse“ öffnen (am Handy unter „Mehr“). Erwartet: die neuesten oben, mit Symbol und
   Farbe je Schwere. Der Neustart beim Aufspielen steht als „ReifeOS beendet.“ und „ReifeOS
   0.1.0… gestartet.“ darin, ältere Starts ebenso (sie hatten vorher keinen Text).
2. In einem zweiten Fenster die Übersicht öffnen und dort die Regelung anhalten und wieder
   starten. Erwartet: Im ersten Fenster stehen beide Meldungen sofort oben, ohne neu zu
   laden.
3. Bei einer Meldung auf den Haken: Sie wird blass. „Nur ungesehene“ einschalten: Sie fehlt
   jetzt. „Alle gesehen“: „Alles gesehen.“
4. „Als CSV“: Erwartet eine Datei `reifeos-ereignisse-<Datum>.csv`. In Numbers öffnen:
   Spalten Zeit, Schwere, Art, Meldung, Gesehen, Umlaute und °C richtig. Excel mit deutscher
   Einstellung trennt beim Doppelklick nur an Semikolons; dort über „Daten“ → „Aus
   Text/CSV“ öffnen.

### Protokoll

1. Tab „Protokoll“. Erwartet: die letzten 200 Zeilen von ReifeOS, die neueste unten. Zum
   Vergleich: `ssh pi@reifeos-test.local 'journalctl -u reifeos -n 5 -o short-iso'`.
2. „Protokoll von“ auf „Systemhelfer“. Erwartet: seine Zeilen (er wurde gerade gestartet,
   um das Protokoll zu holen).
3. „Nur Warnungen und Fehler“ an. Erwartet: nur noch solche, oder „Keine Einträge.“
4. „Als Datei“. Erwartet: eine Textdatei mit denselben Zeilen.

### Webcam und Licht

Am Test-Pi kommt das Bild aus dem Simulator (die echte Webcam passt nicht an den Pi 4).
Steht auf der Seite „Es ist keine Webcam eingerichtet.“, über „Unter Hardware einschalten“
→ „Verbaute Komponenten im Reifeschrank“ → „Ändern“ die Webcam einschalten.

1. „Webcam“ öffnen. Erwartet: ein Bild mit Aufnahmezeit. „Neues Bild“: neue Zeit. „Bild
   speichern“: eine JPEG-Datei.
2. „Alle 30 Sekunden ein neues Bild“ an. Erwartet: Die Zeit springt alle 30 s weiter. In
   einen anderen Tab wechseln und nach einer Minute zurück: Solange die Seite nicht zu
   sehen war, hat sie keine Bilder geholt.
3. Licht: Erwartet „Nach Zeitsteuerung an.“ oder „Aus.“. Auf „Licht an“ (bzw. „Dauerhaft an“,
   wenn die Zeitsteuerung es gerade an hat): „Von Hand eingeschaltet.“, in der Übersicht
   ist das Licht an. „Zurück zur Zeitsteuerung“: wie vorher.

### Was ist neu und Sprache

1. Unten in der Seitenleiste auf „Version 0.1.0…“. Erwartet: „Was ist neu“ mit den
   Änderungen dieser Version. Dieselbe Seite erreicht man unter „System“ und am Handy
   unter „Mehr“.
2. Unten in der Seitenleiste „EN“. Erwartet: Menü, Seiten und Knöpfe auf Englisch, auch nach
   dem Neuladen. Texte vom Dienst (Meldungen, Fehler, Protokoll) bleiben Deutsch. Am Handy
   steht der Schalter unter „Mehr“ → „Sprache“. Danach wieder „DE“.

### App auf dem Handy über HTTPS

1. In deinem Nginx Proxy Manager einen Proxy Host für den Test-Pi anlegen, wie in
   `backend/README.md` unter „Über HTTPS mit einem Reverse-Proxy“ beschrieben (Port 8080,
   „Websockets Support“ an, Let's-Encrypt-Zertifikat).
2. Am Rechner die HTTPS-Adresse öffnen und anmelden. Erwartet: Übersicht mit laufender
   Uhrzeit (Live-Werte gehen durch den Proxy), Ereignisse, Webcam.
3. Die Adresse, von der der Proxy kommt:

   ```sh
   ssh pi@reifeos-test.local 'journalctl -u reifeos --since -10min | grep -E "Login of|Anmeldung von"'
   ```

   Sie in `/etc/reifeos/reifeos.toml` eintragen (`sudo nano /etc/reifeos/reifeos.toml`).
   Gibt es schon einen Abschnitt `[api]`, die Zeile dort ergänzen, sonst beides ans Ende:

   ```toml
   [api]
   trusted_proxies = ["192.168.1.5"]
   ```

   Dann `sudo systemctl restart reifeos`, über den Proxy neu anmelden und den Befehl oben
   noch einmal: Jetzt steht dort die Adresse deines Rechners (bzw. deines Anschlusses von
   unterwegs) statt der des Proxys.
4. Android (Chrome): die HTTPS-Adresse öffnen, Menü ⋮ → „App installieren“ (oder „Zum
   Startbildschirm hinzufügen“ → „Installieren“). iPhone (Safari): Teilen → „Zum
   Home-Bildschirm“. Erwartet: das Symbol mit dem Haken auf rotem Grund; die App öffnet
   ohne Browserleiste, mit der Anmeldung bzw. der Übersicht. Stand das Symbol schon ohne
   Bild auf dem Home-Bildschirm (iOS 27, vor dem Nachtrag), es löschen und neu hinzufügen:
   iOS holt das Symbol nur beim Hinzufügen.
5. Nur Android: Handy in den Flugmodus, App öffnen. Erwartet: „Der Reifeschrank ist gerade
   nicht erreichbar“ mit „Noch einmal versuchen“. Flugmodus aus, „Noch einmal versuchen“:
   ReifeOS ist wieder da.
6. Über http im Heimnetz (`http://reifeos-test.local:8080`) geht weiterhin „Zum
   Startbildschirm hinzufügen“, aber nur als Verknüpfung, die im Browser öffnet. Das ist
   erwartet: Browser installieren Apps nur über HTTPS.

### Funde aus dem ersten Test

1. „Benachrichtigungen“: bei Telegram auf „Einrichten“. Erwartet: der Dialog mit Bot-Token
   und Chat-ID, im Text „@BotFather“. Die Knöpfe „Einrichten“ stehen auf Höhe des
   Kanalnamens und rechts bündig mit „Test senden“ der eingerichteten Kanäle.
2. „System“ → WLAN: Erwartet steht dein WLAN mit den Emojis im Namen richtig in der Liste
   statt als „???????“. Verbinden nur, wenn der Test-Pi dieses WLAN wirklich nutzen soll.
3. „Hardware“: Erwartet heißt die oberste Karte „Verbaute Komponenten im Reifeschrank“.

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Erwartet: etwa 61 bis 67 MB. Das Protokoll liest der Systemhelfer, und die
CSV-Datei entsteht beim Senden; beides sollte den Dienst nicht wachsen lassen.

## Testlauf am Schrank

Der Testlauf läuft nicht am Test-Pi, sondern im Schrank, mit einer zweiten SD-Karte im
Zero 2 W. Vorbereitung, Kartentausch, Prüfungen und der Weg zurück zu Pi-Ager stehen in
[Testlauf am Schrank](testlauf-schrank.md).

## Version 0.2.0: Browser-Push

Fertig, wenn: Eine Testnachricht und ein echtes Ereignis kommen auf dem iPhone und am Mac an,
auch bei geschlossener App.

Du brauchst die https-Adresse des Pi (Nginx Proxy Manager, siehe
[App auf dem Handy über HTTPS](#app-auf-dem-handy-über-https)), denn Browser erlauben Push nur
dort. Der Pi selbst braucht Internet.

### Aufspielen

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-test.local
```

Unten in der Seitenleiste steht danach Version 0.2.0.

### iPhone

1. ReifeOS vom Home-Bildschirm öffnen (nicht in Safari), „Mehr“ → „Benachrichtigungen“, bei
   „Browser-Push“ auf „Einrichten“, dann „Hier einschalten“. Erwartet: iOS fragt, ob ReifeOS
   Mitteilungen senden darf. „Erlauben“. Danach steht das iPhone in der Zeile „Browser-Push“.
2. „Test senden“ antippen und das iPhone sperren. Erwartet: „Testnachricht“ auf dem
   Sperrbildschirm.
3. Die Adresse zum Vergleich in Safari öffnen, „Browser-Push“ → „Geräte“. Erwartet: der
   Hinweis, dass es auf dem iPhone nur in der App geht.

### Mac

1. Die https-Adresse in Safari oder Chrome öffnen und dort ebenso einschalten.
2. „Test senden“. Erwartet: Die Nachricht kommt auf beiden Geräten an.
3. `http://reifeos-test.local:8080` öffnen, „Browser-Push“ → „Geräte“. Erwartet: der Hinweis
   auf HTTPS und die Liste mit beiden Geräten.

### Ein Ereignis

1. In „Welche Ereignisse wohin“ bei „Schalter geschlossen“ die Spalte „Browser“ ankreuzen und
   speichern. Der Hinweis „Bekommt noch nichts“ bei Browser-Push verschwindet.
2. Die App auf dem iPhone ganz schließen, dann am Test-Pi:

   ```sh
   ssh pi@reifeos-test.local 'sudo -u reifeos reifeos simulate switch closed'
   ```

   Erwartet: „Schalter geschlossen“ auf beiden Geräten. Antippen öffnet ReifeOS bei den
   Ereignissen. Danach `sudo -u reifeos reifeos simulate reset`.
3. Die Auswahl so einstellen, wie du sie haben willst.

### Ausschalten

„Geräte“ → Papierkorb neben dem Mac, dann „Test senden“. Erwartet: Nur das iPhone meldet sich.

Kommt etwas nicht an, steht der Grund in Rot unter „Browser-Push“ und im Journal:

```sh
ssh pi@reifeos-test.local 'journalctl -u reifeos --since -10min --no-pager | grep -i -E "webpush|push"'
```

### Speicher

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
```

Erwartet: wie bisher etwa 61 bis 70 MB, auch nach dem Senden.

## Version 0.3.0: Reifeprotokoll als PDF

Protokolle gibt es für Programme, die mit ReifeOS gelaufen sind. Läuft gerade eins, geht es
auch damit, dann ist es ein Zwischenstand. Gibt es noch gar keinen Lauf: ein Programm
starten, ein paar Minuten laufen lassen und wieder beenden.

1. „Reifeprogramme“ → „Reifeprotokolle“ öffnen. Erwartet: alle Läufe, der neueste oben, mit
   „läuft“, „fertig“, „angehalten“ oder „abgebrochen“.
2. Beim obersten Lauf auf „PDF“ tippen. Erwartet: Der Knopf zeigt einige Sekunden „Wird
   erstellt …“, dann speichert der Browser `Reifeprotokoll <Name> <Datum>.pdf`.
3. Die Datei öffnen. Erwartet: Beginn, Ende und Phasen stimmen, die Diagramme passen zur
   Seite „Verlauf“, Umlaute und °C sind richtig.
4. „Jede einzelne Schaltung anhängen“ einschalten und noch einmal auf „PDF“ tippen.
   Erwartet: am Ende zusätzlich „Alle Schaltungen“ mit Uhrzeit und Dauer.
5. Auf dem iPhone in der App vom Home-Bildschirm wiederholen. Erwartet: iOS zeigt das PDF
   oder bietet an, es zu sichern.

Dauer und Speicher am Pi, vom Mac aus. Die Nummer des Laufs steht in der ersten Ausgabe unter
`id`, im letzten `curl` statt der `1` einsetzen:

```sh
PI=http://reifeos-test.local:8080
curl -s -c /tmp/reifeos.txt -H 'Content-Type: application/json' \
  -d '{"password": "DEIN-PASSWORT"}' $PI/api/auth/login
curl -s -b /tmp/reifeos.txt "$PI/api/program-runs?limit=3"; echo
curl -s -b /tmp/reifeos.txt -o /tmp/protokoll.pdf \
  -w '%{http_code}: %{time_total} s, %{size_download} Byte\n' $PI/api/program-runs/1/report
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos'
rm /tmp/reifeos.txt /tmp/protokoll.pdf
```

Erwartet: einige Sekunden, unter 300 kB, und danach höchstens ein paar MB mehr als vorher.

## Version 0.4.0: ReifeOS-Datei für Reifeprogramme

1. „Reifeprogramme“ öffnen, ein Programm mit Beschreibung wählen (oder eine eintragen und
   speichern), „Exportieren“ → „ReifeOS-Datei“. Erwartet: Der Browser speichert
   `<Name>.json`.
2. „Importieren“ und diese Datei wählen. Erwartet: ein neues Programm „<Name> (importiert)“
   mit derselben Beschreibung und denselben Phasen.
3. Die Datei in einem Texteditor öffnen, bei einer Phase `"humidity"` auf `120` setzen,
   speichern und importieren. Erwartet: „Phase …, Feld „humidity“: erlaubt ist eine Zahl von 0
   bis 95.“, und es entsteht kein Programm.
4. „Exportieren“ → „CSV für Pi-Ager“ und die Datei umbenannt wieder importieren. Erwartet: wie
   bisher, der Name kommt aus dem Dateinamen.
5. Schritte 1 und 2 auf dem iPhone in der App vom Home-Bildschirm. Erwartet: Die Datei lässt
   sich sichern und beim Importieren auswählen.
6. Das importierte Programm wieder löschen.

## Version 0.5.0: Timelapse

Am Test-Pi kommt das Bild aus dem Simulator, es sieht also immer gleich aus. Licht, Abstand und
Video lassen sich damit prüfen, wie ein echtes Video aussieht, erst am Schrank mit der Webcam.

1. „Webcam“ → „Timelapse“ öffnen, „Ein Bild“ auf „alle 5 Minuten“ stellen. Erwartet: darunter
   steht, wie viele Bilder, wie viel Platz und wie viel Video das in 28 Tagen ergibt, und ein
   Hinweis zum Lichtrelais.
2. Licht aus lassen und „Aufnahme starten“. Erwartet: „Nimmt gerade ein Bild auf …“, das Licht
   geht an (in der Übersicht zu sehen, am Schrank auch zu hören), nach ein paar Sekunden steht
   dort das erste Bild, und das Licht geht wieder aus.
3. Unter „Livebild“ das Licht von Hand einschalten und das nächste Bild abwarten. Erwartet: Das
   Licht bleibt danach an. Zurück zur Zeitsteuerung schalten.
4. Nach etwa einer halben Stunde „Ansehen“. Erwartet: Mit dem Schieber und „Abspielen“ laufen
   die Bilder durch, mit Tag und Uhrzeit.
5. „Video erstellen“, danach „Video speichern“. Erwartet: eine Datei `Timelapse <Name>
   <Datum>.mp4`, die sich öffnen lässt. Einmal über `http://reifeos-test.local:8080` (dauert so
   lange wie das Video) und einmal über die HTTPS-Adresse (viel schneller).
6. Dasselbe auf dem iPhone in der App vom Home-Bildschirm. Erwartet: „Teilen“ bietet an, das
   Video in den Fotos zu sichern.
7. „Aufnahme beenden“ und die Timelapse löschen. „Ein Bild“ zurück auf „jede Stunde“.

Die Regelung darf davon nichts merken:

```sh
ssh pi@reifeos-test.local 'ps -o rss=,args= -u reifeos; sudo du -sh /var/lib/reifeos/timelapse'
ssh pi@reifeos-test.local 'journalctl -u reifeos --since -1h --no-pager | grep -i -E "timelapse|watchdog|error|fehler|fehlgeschlagen"'
```

Erwartet: Speicher wie vorher (etwa 61 bis 70 MB) und keine Fehler.

Am Schrank mit der echten Webcam zusätzlich ansehen, ob die Bilder gut belichtet sind. Sind sie
zu hell oder zu dunkel, braucht die Webcam nach dem Einschalten des Lichts mehr Zeit als die
zwei Sekunden, die sie jetzt bekommt.

## Version 0.6.0: Benutzer mit Rollen

Vor dem Aufspielen im Browser angemeldet bleiben. Für den Test braucht es einen zweiten
Browser, am einfachsten ein privates Fenster oder das Handy.

1. Nach dem Aufspielen die Seite neu laden. Erwartet: Du bist noch angemeldet, unten in der
   Seitenleiste steht „admin“ mit der Rolle „Admin“, und unter „Einstellungen“ gibt es „Benutzer“.
2. Im zweiten Browser anmelden. Erwartet: Es fragt nur nach dem Passwort, und das bisherige geht.
   Dort wieder abmelden.
3. „Benutzer“ → „Benutzer anlegen“: Name „Test“, Rolle „Viewer“, ein Passwort. Erwartet: „Test“
   steht in der Liste mit „Noch nie angemeldet“.
4. Im zweiten Browser die Anmeldung neu laden. Erwartet: Sie fragt jetzt auch nach dem
   Benutzernamen. Als „Test“ anmelden. Erwartet: Die Werte laufen live mit, es gibt keine Knöpfe
   zum Ändern und in der Seitenleiste keine Einstellungen.
5. Den zweiten Browser auf der Übersicht lassen und „Test“ zum „User“ machen. Erwartet:
   „Sollwerte ändern“, „Anhalten“ und die Seite „Regelung“ erscheinen dort ohne Neuladen,
   „System“, „Hardware“ und „Benachrichtigungen“ nicht.
6. Als „Test“ das Licht schalten und einen Sollwert ändern. Erwartet: Beides wirkt.
7. „Test“ löschen. Erwartet: Der zweite Browser landet sofort bei der Anmeldung, und sie fragt
   wieder nur nach dem Passwort.
8. Am Display Start/Stopp, Licht und die Sollwerte bedienen, während ein zweiter Benutzer
   angelegt ist. Erwartet: alles wie bisher.
9. „Ereignisse“ ansehen. Erwartet: Anlegen, Ändern und Löschen stehen dort mit deinem Namen.

Passwort vergessen, mit mehreren Benutzern:

```sh
ssh -t pi@reifeos-test.local sudo -u reifeos reifeos password          # nennt die Benutzer
ssh -t pi@reifeos-test.local sudo -u reifeos reifeos password admin    # fragt das neue ab
```

**Zurück auf 0.5.1** geht nur mit einem Backup der Datenbank von vorher: Die ältere Version
kennt die Benutzer nicht und lehnt die neue Datenbank beim Start ab.

## Version 0.6.1: Beschreibung der API im eigenen Fenster

1. Am Handy die App vom Home-Bildschirm öffnen, „System“ → „Beschreibung der API“. Erwartet: Die
   Seite geht in einem eigenen Fenster auf, oben steht „Zurück zu ReifeOS“.
2. Nach unten blättern. Erwartet: „Zurück zu ReifeOS“ bleibt oben stehen.
3. Darauf tippen. Erwartet: Du bist wieder in ReifeOS auf der Seite „System“ und noch angemeldet.
4. Dasselbe im Browser am Mac. Erwartet: ein neuer Tab, „Zurück zu ReifeOS“ schließt ihn wieder.

## Fertiges Image: SD-Karte aus GitHub

Der Schrank bleibt dabei unberührt, getestet wird am Test-Pi mit einer freien SD-Karte. Die
Karte des Test-Pi geht auch, seine bisherige Einrichtung ist danach weg.

**Image holen**

1. Bei GitHub *Actions → Image*, den neuesten grünen Lauf öffnen, unten bei *Artifacts*
   `reifeos-image` laden (gut 550 MB) und die ZIP-Datei auspacken.
2. Im Terminal in den ausgepackten Ordner wechseln und einmal

   ```sh
   python3 imager-manifest.py
   ```

   ausführen. Erwartet: „Fertig. Jetzt reifeos-…-raspios-arm64.rpi-imager-manifest
   doppelklicken …“.
3. Die `.rpi-imager-manifest`-Datei doppelklicken. Erwartet: Der Raspberry Pi Imager öffnet
   sich, unter den Betriebssystemen steht „ReifeOS“ mit der Version. Der Imager muss Version 2 oder
   neuer sein (`brew upgrade --cask raspberry-pi-imager`).

**Karte beschreiben**

4. Gerät *Raspberry Pi 4*, Betriebssystem *ReifeOS*, die SD-Karte. Erwartet: Der Imager
   fragt nach seinen Einstellungen.
5. Einstellungen: Hostname `reifeos-image` (damit er sich nicht mit `reifeos-test` und
   `reifeos-schrank` vertut), Benutzer `pi` mit Passwort, WLAN mit Land `DE`, Zeitzone
   `Europe/Berlin`, SSH mit deinem Schlüssel. I2C, SPI oder die serielle Schnittstelle bietet
   der Imager hier nicht an, das ist Absicht.
6. Wer den Speicher wie am Zero 2 W haben will: Nach dem Schreiben die Karte noch einmal
   einstecken und auf `bootfs` in `config.txt` ganz unten `total_mem=512` ergänzen.

**Erster Start**

7. Karte in den Test-Pi, einschalten, 3 bis 5 Minuten warten (die Karte wird vergrößert,
   Benutzer und WLAN eingerichtet).
8. Im Browser `http://reifeos-image.local:8080`. Erwartet: ReifeOS fragt nach einem neuen
   Passwort. Setzen. Erwartet: die Übersicht. Fehlende Sensoren melden sich als Alarm, das ist
   am Test-Pi ohne Teile richtig.
9. Per SSH nachsehen:

   ```sh
   ssh pi@reifeos-image.local
   cat /etc/reifeos/image                     # Version und welches Raspberry Pi OS
   systemctl is-active reifeos reifeos-helper.socket reifeos-poweroff.path
   grep -E '^(dtoverlay|enable_uart|gpio)' /boot/firmware/config.txt
   cat /boot/firmware/cmdline.txt             # ohne console=serial0
   ls /dev/i2c-3 /dev/spidev1.0
   systemctl show -p RuntimeWatchdogUSec      # 15s
   journalctl --list-boots                    # nach einem Neustart zwei Zeilen
   ps -o rss= -p "$(systemctl show -p MainPID --value reifeos)"   # Speicher in kB
   free -m
   ```

   Erwartet: drei Mal `active`, die Busse wie im Schrank, beide Geräte da, der Wächter auf
   15 s. Bitte den Speicher (Zahl von `ps`) und die Zeile `Mem:` von `free -m` mitschicken.
   (`systemctl show -p MemoryCurrent` geht auf Raspberry Pi OS nicht, es zählt den Speicher
   einzelner Dienste nicht.)
10. `sudo reboot`, danach wieder `http://reifeos-image.local:8080`. Erwartet: Anmeldung mit
    dem Passwort von eben, `journalctl --list-boots` zeigt zwei Starts.

## Version 0.7.0: Einrichtungs-Hotspot und Assistent

Wieder am Test-Pi mit einer freien Karte, der Schrank bleibt unberührt. Das Image baut GitHub
für diesen PR von selbst (*Actions → Image*, Lauf mit dem Namen des PR).

**Ohne WLAN beschreiben**

1. Image holen und `python3 imager-manifest.py` wie unter „Fertiges Image“ (oben,
   Schritte 1 bis 3).
2. Im Imager wie dort, aber **ohne WLAN**: Hostname `reifeos-image`, Benutzer `pi`, Zeitzone,
   SSH mit deinem Schlüssel. Der Test-Pi bekommt auch kein Netzwerkkabel.

**Einrichtungs-Hotspot**

3. Einschalten und warten. Erwartet: Nach dem ersten Start (3 bis 5 Minuten) und weiteren
   90 Sekunden zeigt das Handy das WLAN „ReifeOS-Einrichtung“ ohne Schloss.
4. Mit dem Handy einwählen. Erwartet: Das Handy öffnet ReifeOS von selbst (iPhone: ein Fenster
   „Anmelden“, Android: die Meldung „Im WLAN anmelden“ antippen). Kommt nichts, im Browser
   `http://10.42.0.1` öffnen, das muss ohne `:8080` gehen.
5. Passwort festlegen. Erwartet: der Assistent, „Schritt 1 von 3, Notfall-Hotspot“.
6. Notfall-Hotspot einrichten, zum Beispiel Name `Reifeschrank-Notfall` und ein Passwort.
   Erwartet: „Schritt 2 von 3, WLAN“ mit den WLANs aus der Umgebung, das stärkste oben.
7. Dein WLAN antippen, Passwort eingeben, *Verbinden*. Erwartet: „Fast fertig“ mit der Adresse
   `http://reifeos-image.local:8080`. Das Handy verliert den Hotspot, das ist richtig.
8. Handy zurück in dein WLAN, die Adresse öffnen. Erwartet: Anmeldung mit dem Passwort von
   eben, danach die Übersicht. Unter *Ereignisse* steht „Kein Netz: Einrichtungs-Hotspot …
   gestartet“.

Gern auch einmal in Schritt 7 ein falsches WLAN-Passwort eingeben. Erwartet: Nach etwa einer
Minute ist „ReifeOS-Einrichtung“ wieder da, nach dem Einwählen (und eventuell der Anmeldung)
wieder der Assistent.

**Notfall-Hotspot**

9. Per SSH das WLAN wegnehmen, als wäre der Router aus (die Verbindung bricht dabei ab):

   ```sh
   ssh pi@reifeos-image.local
   sudo nmcli connection modify reifeos-wlan connection.autoconnect no
   sudo nmcli connection down reifeos-wlan
   ```

10. 10 Minuten warten. Erwartet: Das Handy zeigt „Reifeschrank-Notfall“ mit Schloss, der offene
    Hotspot kommt nicht. Einwählen mit dem Passwort aus Schritt 6, `http://10.42.0.1`.
    Erwartet: die Anmeldung von ReifeOS (kein Assistent mehr).
11. Handy aus dem Hotspot nehmen und 5 Minuten warten. Erwartet: Der Pi versucht sein WLAN
    wieder und ist ohne Neustart zurück unter `http://reifeos-image.local:8080`. Dann per SSH
    aufräumen und den Speicher ansehen:

    ```sh
    sudo nmcli connection modify reifeos-wlan connection.autoconnect yes
    systemctl is-active reifeos-portal
    journalctl -u reifeos --since -30min | grep -i hotspot
    ps -o rss= -p "$(systemctl show -p MainPID --value reifeos)"
    ```

    Erwartet: `active` und die Hotspot-Zeilen. Bitte den Speicher (Zahl von `ps`, kB)
    mitschicken.

## Version 0.7.1: Protokollliste und Abmelden

1. Am Mac „Reifeprogramme“ → „Reifeprotokolle“ öffnen, am Handy ein Programm starten. Erwartet:
   Es steht am Mac nach ein, zwei Sekunden von selbst oben in der Liste, mit „läuft“. Danach das
   Programm wieder anhalten. Erwartet: Die Liste zeigt „angehalten“.
2. Auf einer beliebigen Seite „Abmelden“. Erwartet: Die Adresse endet auf `/login`, ohne
   `?next=…` dahinter, und nach dem Anmelden erscheint die Übersicht.

## Version 0.7.2: Timelapse-Bilder ohne Verzögerung

1. „Webcam“ → „Timelapse“, „Aufnahme starten“ und auf der Seite bleiben. Erwartet: Sobald „Nimmt
   gerade ein Bild auf …“ verschwindet, steht dort „1 Bild“ und das Bild ist zu sehen, ohne neu
   zu laden. Das Licht geht im selben Moment aus.
2. „Aufnahme beenden“ und die Timelapse löschen.

## Version 0.8.0: Updates ohne neue SD-Karte

Am Test-Pi, der Schrank bleibt unberührt. Es geht mit jeder Karte, auf der ReifeOS läuft
(`reifeos-test` oder die Image-Karte `reifeos-image`), unten steht `reifeos-test`. Geprüft
werden ein echtes Update von der Vorversion und ein absichtlich fehlschlagendes mit
Rückfall. Dafür braucht es zwei Releases auf GitHub, darum in drei Teilen.

**Teil 1: 0.8.0 aufspielen (mit diesem PR)**

1. Vom Mac aus dem Hauptordner des Repositorys, auf dem Branch des PR:

   ```sh
   backend/deploy/deploy.sh pi@reifeos-test.local
   ```

   Erwartet: läuft durch wie immer.
2. Per SSH nachsehen:

   ```sh
   ssh pi@reifeos-test.local
   ls -l /opt/reifeos /opt/reifeos/versions
   systemctl show -p ExecStart reifeos | grep -o '/opt/reifeos/[^ ]*'
   reifeos update status
   ```

   Erwartet: `current -> versions/0.8.0`, `venv -> current`, unter `versions` nur `0.8.0`,
   der Dienst startet `/opt/reifeos/current/bin/reifeos`. `reifeos update status` zeigt
   „Aktiv: /opt/reifeos/versions/0.8.0“ und „Letztes Update: noch keines“.
3. Im Browser *System*, ganz unten über *Neustart und Herunterfahren* steht *Update*:
   „Läuft 0.8.0“. *Nach Updates suchen*. Erwartet, solange es noch keinen Release gibt:
   „Nachsehen hat nicht geklappt: Auf GitHub ist noch keine Version veröffentlicht“. Damit ist
   klar, dass der Pi GitHub erreicht.

**Teil 2: Release 0.8.0 (nach dem Merge, nur mit deinem OK)**

4. Ich setze den Tag `v0.8.0`, sobald du es freigibst (oder du selbst, siehe
   [Entwicklung, Release](entwicklung.md#release)). Nach gut 15 Minuten liegen unter
   *Releases → ReifeOS 0.8.0* vier Dateien: `reifeos-0.8.0-update.tar.gz`, das Image
   `….img.xz`, seine Prüfsumme `….img.xz.sha256` und `….rpi-imager-manifest`.
5. Im Browser *Nach Updates suchen*. Erwartet: „Neueste 0.8.0 vom …“ und „ReifeOS ist auf dem
   neuesten Stand.“
6. Wer mag, beschreibt eine freie Karte direkt aus dem Release: nur die
   `.rpi-imager-manifest`-Datei laden und doppelklicken, der Imager lädt das Image selbst
   (sonst wie unter „Fertiges Image“, Schritte 4 bis 8). Erwartet: Imager zeigt „ReifeOS
   0.8.0“, die Karte startet wie dort.

**Teil 3: Update auf 0.8.1 (sobald es den Release gibt)**

7. Erst der absichtliche Fehler, per SSH:

   ```sh
   sudo reifeos update install 0.8.1 --simulate-failure
   ```

   Erwartet: Zeile für Zeile, wie weit es ist („Lade ReifeOS 0.8.1 (… MB)“, „Installiere
   ReifeOS 0.8.1 neben 0.8.0“, „Halte ReifeOS 0.8.0 an und sichere die Datenbank“, …, „Fehler:
   absichtlicher Fehler …. Stelle ReifeOS 0.8.0 wieder her“), nach einigen Minuten „Update auf
   0.8.1 fehlgeschlagen: absichtlicher Fehler zum Ausprobieren (--simulate-failure). ReifeOS
   0.8.0 läuft mit der Datenbank von vorher.“ Das Installieren dauert am längsten, der Schrank
   regelt dabei weiter. Danach:

   ```sh
   readlink /opt/reifeos/current
   ls /opt/reifeos/versions
   journalctl -u reifeos-update --no-pager | tail -n 30
   ```

   Erwartet: `versions/0.8.0`, nur `0.8.0` (die halbe 0.8.1 ist wieder weg). Im Browser läuft
   0.8.0 mit allen Werten von vorher, unter *Ereignisse* steht „Update zurückgenommen“.
8. Jetzt das echte Update im Browser: *System → Update → Auf 0.8.1 aktualisieren*, die Frage mit
   *Aktualisieren* beantworten. Erwartet: Mit drehendem Zeichen erscheinen dieselben Schritte
   wie eben. Während der Dienst neu startet, bleibt der letzte eine Weile stehen, dann lädt die
   Seite selbst neu und links unten steht „Version 0.8.1“. Unter *Ereignisse* „Update
   installiert“.
9. Per SSH:

   ```sh
   reifeos update status
   ls /opt/reifeos/versions /var/lib/reifeos/update
   ps -o rss= -p "$(systemctl show -p MainPID --value reifeos)"   # Speicher in kB
   free -m
   ```

   Erwartet: „Aktiv: …/0.8.1“, „Daneben: 0.8.0“, die Sicherung `before-0.8.1.sqlite3`.
   Bitte die Dauer von Schritt 8 (Klick bis neu geladen), den Speicher und die Zeile `Mem:`
   mitschicken.

## Version 0.8.1: Einrichtungs-Hotspot auf einer Karte ohne WLAN

Auf der Karte aus 0.8.0 (ohne WLAN beschrieben) war das WLAN aus: `rfkill list` zeigte
„Soft blocked: yes“, `nmcli radio` „WIFI disabled“. Als Notbehelf schaltet
`sudo nmcli radio wifi on` es ein, danach kommt der Hotspot binnen 2 Minuten.

**Update von 0.8.0** (das ist zugleich Teil 3 von „Version 0.8.0“): Auf einer Karte mit 0.8.0 und
Netz, sobald der Release 0.8.1 da ist, wie dort in den Schritten 7 bis 9.

**Die Korrektur selbst:**

1. Eine Karte aus dem Release 0.8.1 beschreiben, **ohne WLAN** (nur die
   `.rpi-imager-manifest`-Datei laden und doppelklicken, Einstellungen wie bei „Version 0.7.0“).
2. Ohne Netzwerkkabel einschalten und nichts eintippen. Erwartet: Nach dem ersten Start und
   weiteren 90 Sekunden zeigt das Handy „ReifeOS-Einrichtung“.
3. Weiter wie in „Version 0.7.0“ ab Schritt 4. Danach, wer mag, per SSH:

   ```sh
   sudo journalctl -b -u reifeos-helper -g "WLAN on|WLAN ein|[Hh]otspot" --no-pager
   ```

   Erwartet: „Switching the WLAN on“ und „hotspot: ReifeOS-Einrichtung is up“.

## Version 0.8.2: Schritte gleich nach dem Klick auf Update

Behebt: Nach *Auf … aktualisieren* blieb der Knopf stehen, die Schritte kamen erst nach einem
Seitenwechsel (nach einem absichtlich fehlgeschlagenen Update mit `--simulate-failure`).

Das Update auf 0.8.2 läuft noch mit der Seite und dem Update-Programm von 0.8.1, zeigt also noch
das alte Verhalten. Prüfen lässt sich die Korrektur beim nächsten Update von 0.8.2 aus:

1. Auf einer Karte mit 0.8.2 einmal `sudo reifeos update install --simulate-failure` (mit der
   dann neuesten Version), damit das letzte Ergebnis „zurückgerollt“ ist.
2. Unter *System* auf *Auf … aktualisieren* klicken und bestätigen. Erwartet: Der Knopf ist
   sofort weg, darunter „Update startet …“ und nach ein paar Sekunden die einzelnen Schritte,
   ohne die Seite zu verlassen. Am Ende lädt die Seite neu.

## Version 0.9.0: Ab wann ein Ausfall des Bluetooth-Sensors gemeldet wird

Dafür braucht der Pi das echte MiThermometer: am Schrank ist es ohnehin eingestellt, am Test-Pi
mit `real_mithermometer = true` (siehe „MiThermometer über Bluetooth“). Das Thermometer
nicht anfassen, der Ausfall wird mit ausgeschaltetem Bluetooth nachgestellt.

1. Als Admin *Hardware* öffnen. Erwartet: Der Kasten „Außensensor über Bluetooth“ mit „Ausfall
   melden nach“ und 2 min. Als User oder Viewer gibt es die Seite nicht.
2. 5 min eintragen und *Speichern*. Unter *Ereignisse* steht die Änderung.
3. Per SSH Bluetooth sperren und auf die Uhr sehen:

   ```sh
   sudo rfkill block bluetooth
   ```

   Erwartet: Nach gut 2 Minuten verschwindet der Außenwert aus der *Übersicht*, eine Meldung
   gibt es noch nicht. Nach 5 bis 5½ Minuten kommt „Sensor ausgefallen“ (*Ereignisse* und die
   eingerichteten Kanäle).
4. Bluetooth wieder einschalten:

   ```sh
   sudo rfkill unblock bluetooth
   ```

   Erwartet: Binnen etwa 2 Minuten ist der Außenwert wieder da, dazu das Ereignis, dass der
   Sensor wieder misst.
5. Die gewünschte Zeit einstellen.

## Version 0.10.0: Backup auf eine Freigabe mit Benutzer und Passwort

Vorher auf dem NAS: eine Freigabe (zum Beispiel `backup`) und ein Benutzer mit Passwort, der
darauf schreiben darf. SMB muss eingeschaltet sein, mindestens in Version 2.1 (bei Synology unter
*Systemsteuerung* > *Dateidienste* > *SMB*, bei der FRITZ!Box unter *Heimnetz* > *USB / Speicher*).

1. Den Pi auf 0.10.0 bringen und kurz nachsehen, dass der Kernel SMB kann:

   ```sh
   modinfo -F description cifs
   ```

   Erwartet: eine Zeile mit „VFS to access SMB3 servers …“. Ein zusätzliches Paket braucht es nicht.
2. Unter *System* > *Backup* „SMB (Windows-Freigabe)“ wählen. Erwartet: Benutzer und Passwort
   erscheinen, die Freigabe ist leer. Eintragen, zum Beispiel `//192.168.1.10/backup`, und
   *Speichern*. Erwartet: Das Passwortfeld ist wieder leer, darunter „Gespeichert. Leer lassen, um
   es zu behalten.“
3. *Backup jetzt*. Erwartet: „Letztes Backup …“ mit Dateiname und Größe, und die Datei liegt auf
   dem NAS.
4. Ein falsches Passwort speichern und noch einmal sichern. Erwartet: „Das NAS lehnt die Anmeldung
   ab …“. Danach das richtige wieder eintragen.
5. Wer bisher NFS benutzt hat: zurück auf NFS stellen und sichern. Erwartet: Es geht wie vorher.

Das Passwort steht nur in `credentials.json` (nur für den Dienst lesbar), nicht in der Datenbank
und nicht im Protokoll. Details, falls das Einhängen scheitert, nennt der Kernel:

```sh
sudo dmesg | grep CIFS | tail
```

## Version 0.10.1: Verbindung prüfen, bevor das Backup entsteht

Den Pi auf 0.10.1 bringen, unter *System* > *Backup* steht die Freigabe aus 0.10.0.

1. Das Passwort noch einmal eintragen und *Speichern*. Erwartet: kurz „Verbindung wird
   geprüft …“, dann „Verbindung geprüft, die Freigabe funktioniert.“ Auf dem NAS bleibt keine
   Probedatei liegen.
2. Ein falsches Passwort eintragen und *Speichern*. Erwartet: „Die Verbindung klappt noch nicht:
   Das NAS lehnt die Anmeldung ab …“.
3. Mit dem falschen Passwort *Backup jetzt*. Erwartet: nach wenigen Sekunden derselbe Grund, und
   auf dem Pi entstand keine Backup-Datei.
4. Das richtige Passwort eintragen und *Speichern*, dann *Backup jetzt*. Erwartet: Verbindung
   geprüft, danach „Letztes Backup …“ mit Dateiname und Größe.
5. Wer mag: das NAS ausschalten (oder eine freie IP-Adresse eintragen) und *Speichern*. Erwartet:
   nach etwa 10 bis 15 Sekunden „Das NAS antwortet nicht.“ Danach wieder richtig einstellen.

## Version 0.11.0: Automatisches Backup

Den Pi auf 0.11.0 bringen, unter *System* > *Backup* steht die Freigabe von vorher. Der Dienst
sollte seit mindestens fünf Minuten laufen, so lange wartet er nach dem Start.

1. *Automatisch sichern* einschalten. Erwartet: „Abstand in Tagen“ mit 7 und „Uhrzeit“
   mit 03:00 erscheinen.
2. Zum Ausprobieren Abstand 1 und eine Uhrzeit in zwei bis drei Minuten einstellen, dann
   *Speichern*. Erwartet: „Nächstes automatisches Backup:“ mit heute und dieser Uhrzeit.
3. Warten, bis die Uhrzeit vorbei ist, und die Seite neu laden. Erwartet: „Letztes automatisches
   Backup …“ mit einem Dateinamen, der auf `_auto.tar.gz` endet, und als nächstes Mal steht morgen
   dieselbe Uhrzeit da. Die Datei liegt auf dem NAS.
4. Unter *Ereignisse* stehen „Automatisches Backup gestartet.“ und „Automatisches Backup …
   gespeichert“.
5. *Backup jetzt*. Erwartet: Das nächste automatische Backup bleibt, wo es war.
6. Tage und Uhrzeit einstellen, wie sie bleiben sollen, und *Speichern*. Zu der Uhrzeit müssen Pi
   und NAS an sein.

## Version 0.11.1: Automatisches Löschen nur für automatische Backups

Den Pi auf 0.11.1 bringen. Auf dem NAS liegen von vorher mindestens ein Backup von Hand und eines mit
`_auto` im Namen.

1. Unter *System* > *Backup* bei eingeschaltetem *Automatisch sichern* „Automatische behalten“ auf 1
   stellen und *Speichern*.
2. Zweimal *Backup jetzt*. Erwartet: Beide neuen Dateien liegen auf dem NAS, und es wurde nichts
   gelöscht.
3. Das nächste automatische Backup abwarten. Erwartet: „… gespeichert (…), 1 altes gelöscht.“ Auf dem
   NAS liegt nur noch die neueste Datei mit `_auto`, alle Dateien ohne `_auto` sind noch da.
4. „Automatische behalten“ einstellen, wie es bleiben soll, und *Speichern*.

## Version 0.11.2: Vor dem Update alles sehen, was neu ist

Das Update auf 0.11.2 zeigt noch die Seite der Version davor. Prüfen lässt sich die Änderung
beim nächsten Update von 0.11.2 (oder neuer) aus, am besten über mehrere Versionen hinweg:

1. Unter *System* > *Update* auf *Nach Updates suchen*. Erwartet: Über den Knöpfen steht
   „Alles Neue seit 0.11.2“ (die laufende Version).
2. Aufklappen. Erwartet: Eine Überschrift je Version, die neueste oben, bis zur ersten nach der
   laufenden, auch Versionen ohne eigenen Release auf GitHub.
3. Steht dort stattdessen „Neu in …“, ließ sich der Changelog nicht laden. Warum, sagt
   `journalctl -u reifeos | grep -E "Only the text|Nur der Text"`.

## Version 0.13.0: „Was ist neu“ auf Englisch

1. In der Seitenleiste auf *EN* stellen (am Handy unter *Mehr*) und auf die Versionsnummer
   tippen. Erwartet: „What's new“ mit allen Versionen auf Englisch, das Datum zum Beispiel als
   „Dec 25, 2026“.
2. Zurück auf *DE*. Erwartet: derselbe Inhalt auf Deutsch, ohne die Seite neu zu laden.
3. Beim nächsten Update von 0.13.0 (oder neuer) aus: auf *EN* unter *System* > *Update*
   „Everything new since …“ aufklappen. Erwartet: der englische Text. Steht dort der deutsche,
   sagt `journalctl -u reifeos | grep -E "No English notes|Keine englischen"`, warum.

## Version 0.14.0: Ereignisse auf Englisch

Den Pi auf 0.14.0 bringen.

1. In der Seitenleiste (am Handy unter *Mehr*) die Sprache auf *EN* stellen und *Events* öffnen.
   Erwartet: Alle Meldungen stehen auf Englisch da, auch die von vor dem Update, zum Beispiel
   „ReifeOS stopped.“. Namen von Programmen, Benutzern und Dateien sind unverändert.
2. Die Seite in einem zweiten Fenster offen lassen und unter *Overview* die Regelung mit *Stop*
   anhalten und mit *Start* wieder starten. Erwartet: Beides erscheint sofort und auf Englisch.
3. *As CSV*. Erwartet: Die Datei heißt `reifeos-events-….csv`, Kopfzeile und Meldungen sind
   englisch.
4. Die Sprache zurück auf *DE* stellen. Erwartet: Alle Ereignisse stehen sofort wieder auf
   Deutsch da.
5. Kommt in der Zeit eine Benachrichtigung aufs Handy, ist sie weiter auf Deutsch.

## Version 0.15.0: Benachrichtigungen und Fehlermeldungen auf Englisch

Den Pi auf 0.15.0 bringen.

1. *Benachrichtigungen* öffnen. Erwartet: Unter der Tabelle „Welche Ereignisse wohin“ steht
   „Sprache der Nachrichten“, gewählt ist *Deutsch*.
2. *English* wählen und speichern, dann bei einem eingerichteten Kanal *Test senden*. Erwartet:
   Die Nachricht hat den Betreff „ReifeOS …: Test message“, und auch der Text ist englisch.
3. Ein Ereignis auslösen, das an diesen Kanal geht (zum Beispiel den Netzstecker der USV kurz
   ziehen). Erwartet: Betreff, Text und Datum sind englisch, auf der Seite *Ereignisse* steht
   dasselbe Ereignis auf Deutsch.
4. Die Sprache der Oberfläche auf *EN* stellen, unter *My account* das Passwort ändern und dabei
   ein falsches bisheriges eingeben. Erwartet: „The current password is wrong.“.
5. Unter *System* beim Backup eine Freigabe eintragen, die es nicht gibt, und speichern.
   Erwartet: Der Grund steht auf Englisch da.
6. Die Oberfläche zurück auf *DE* stellen. Erwartet: Die Nachrichten kommen weiter auf Englisch,
   bis du sie unter *Benachrichtigungen* wieder auf *Deutsch* stellst.

## Version 0.16.0: Reifeprotokoll in der Sprache der Oberfläche

Den Pi auf 0.16.0 bringen.

1. In der Seitenleiste (am Handy unter *Mehr*) die Sprache auf *EN* stellen, *Curing programs* >
   *Curing reports* öffnen und bei einem Lauf auf *PDF* tippen. Erwartet: Die Datei heißt
   `Curing report <Name> <Datum>.pdf`, und alles darin ist englisch, auch die Ereignisse auf der
   letzten Seite. Name und Kommentare des Programms sind unverändert.
2. Die Sprache auf *DE* stellen und denselben Lauf noch einmal speichern. Erwartet:
   `Reifeprotokoll <Name> <Datum>.pdf` mit demselben Inhalt auf Deutsch.

## Version 0.17.0: Backup einspielen

Den Pi auf 0.17.0 bringen. Unter *System* > *Backup* steht die Freigabe von vorher, auf dem NAS liegt
mindestens ein Backup. Das Einspielen hält ReifeOS jedes Mal ein bis zwei Minuten an, darum nur am
Test-Pi.

1. *Backup jetzt*, damit es einen frischen Stand gibt. Danach unter *Einstellungen* einen Sollwert
   ändern, zum Beispiel die Luftfeuchtigkeit um 1 %.
2. *System* > *Backup einspielen* > *Vom NAS auswählen*. Erwartet: die Backups vom NAS, das neueste
   oben, automatische mit „automatisch“.
3. Das von eben antippen. Erwartet: „Lade …“, „Das Backup wird geprüft …“, dann „Geprüftes Backup“
   mit Zeitpunkt, Benutzern, Messwerten und Reifeprogramm. Die Regelung läuft dabei weiter.
4. *Dieses Backup einspielen* und bestätigen. Erwartet: Die Seite zeigt die Schritte, nach ein bis
   zwei Minuten kommt die Anmeldung mit „ReifeOS läuft jetzt mit dem Backup.“. Nach dem Anmelden
   steht der Sollwert wieder wie vor der Änderung, und unter *Ereignisse* steht „Backup vom …
   eingespielt.“.
5. Eine Backup-Datei vom NAS auf den Mac kopieren und mit *Datei auswählen* laden, einmal am Mac und
   einmal am Handy. Erwartet: dasselbe wie in Schritt 3. Mit *Verwerfen* passiert weiter nichts.
6. Irgendeine andere Datei auswählen, zum Beispiel ein Foto. Erwartet: „Dieses Backup geht nicht:
   Das ist kein Backup von ReifeOS.“
7. Zurück zum Stand vor Schritt 4, von Hand:

   ```sh
   sudo systemctl stop reifeos
   sudo -u reifeos reifeos restore undo
   sudo systemctl start reifeos
   ```

   Erwartet: „Stand von vor dem Einspielen zurückgeholt“, und der geänderte Sollwert ist wieder da.

Klappt das Einspielen nicht, sagt `journalctl -u reifeos-restore`, warum.

## Version 0.18.0: Systemsprache für Nachrichten und Protokoll

Den Pi auf 0.18.0 bringen.

1. *System* öffnen. Erwartet: Unter der Uhrzeit steht „Systemsprache“. Gewählt ist, was vorher
   unter *Benachrichtigungen* > „Sprache der Nachrichten“ stand, sonst *Deutsch*. Auf der Seite
   *Benachrichtigungen* führt ein Link hierher.
2. *Ereignisse* > *Protokoll* öffnen. Erwartet bei *Deutsch*: Die Zeilen seit dem Update sind
   deutsch, zum Beispiel „ReifeOS ist bereit“ und „Relais Umluft an (Regelung)“. Ältere Zeilen
   bleiben englisch.
3. Unter *System* auf *English* stellen, dann das Licht ein- und ausschalten und das Protokoll
   neu laden. Erwartet: Die neuen Zeilen sind englisch („Relay light on …“, „Event …“), ohne dass
   der Dienst neu startet. Die Seite *Ereignisse* und die Oberfläche bleiben deutsch.
4. Im Protokoll auf *Systemhelfer* umschalten und unter *System* nach einem WLAN suchen.
   Erwartet: Auch die neuen Zeilen des Helfers sind englisch.
5. Bei einem eingerichteten Kanal *Test senden*. Erwartet: Die Nachricht ist englisch.
6. `sudo systemctl restart reifeos`. Erwartet: Schon die erste Zeile nach dem Neustart ist in der
   gewählten Sprache. Danach die Systemsprache wieder auf *Deutsch* stellen.

## Version 0.19.0: Zielgewicht mit voraussichtlichem Datum

Den Pi auf 0.19.0 bringen. Am meisten zeigt der Test, wenn an einer Waage schon seit ein paar
Tagen etwas hängt.

1. *Waagen* öffnen und bei der Waage auf *Zielgewicht eingeben* tippen. Erwartet: Das
   Startgewicht ist ausgefüllt, darunter steht, seit wann das Stück hängt. Beides passt zu dem
   Tag, an dem es aufgehängt wurde. Weicht das Startgewicht ab, das richtige eintragen.
2. Bei *Verlust* 35 eingeben. Erwartet: Das Zielgewicht rechnet sich aus. Dann das Zielgewicht
   ändern. Erwartet: Der Verlust in Prozent folgt.
3. *Speichern*. Erwartet: Unter dem Gewicht stehen ein Balken bis zum Ziel, „Ziel erreicht etwa
   am …“ und die Spanne. Die Kurve zeigt das Gewicht bis heute und in hellerem Ton die Vorhersage
   bis zur Linie des Zielgewichts. Hängt das Stück noch keine zwei Tage, steht da, ab wann es ein
   Datum gibt.
4. *Übersicht* öffnen, am PC und am Handy. Erwartet: Eine Karte mit Gewicht, Balken und Datum. Am
   Handy steht diese Waage dafür nicht mehr in der Liste „Waagen und Fühler“.
5. Wie lange das Rechnen auf dem Pi dauert, am besten gleich nach
   `sudo systemctl restart reifeos`: *Waagen* öffnen. Erwartet: Datum und Kurve sind nach
   spätestens ein paar Sekunden da, die Messwerte laufen dabei weiter.
6. Das Stück kurz abnehmen und wieder anhängen. Erwartet: Das Datum bleibt.
7. Nach einigen Tagen noch einmal nachsehen. Erwartet: Das Datum liegt weiter in der Spanne vom
   Anfang. Es ändert sich täglich etwas, das ist richtig so.

## Version 0.20.0: Nachricht bei erreichtem Zielgewicht

Den Pi auf 0.20.0 bringen.

1. *Benachrichtigungen* öffnen. Erwartet: Unter „Programm und Regelung“ gibt es die Zeile
   „Zielgewicht erreicht“. Angehakt sind alle Kanäle, die schon bei einem anderen Ereignis
   angehakt sind. War nichts angehakt, hier den gewünschten Kanal ankreuzen und speichern.
2. Bei einer Waage, an der etwas hängt, unter *Waagen* ein Zielgewicht eingeben, das etwa 2 g
   unter dem jetzigen Gewicht liegt.
3. Warten, bis das Gewicht darunter gefallen ist. Erwartet: Spätestens gut zwei Stunden danach
   kommt über die angehakten Kanäle „Zielgewicht erreicht“ mit Waage, Gewicht und Verlust. Unter
   *Ereignisse* steht dasselbe.
4. `sudo systemctl restart reifeos` und eine Viertelstunde warten. Erwartet: Die Nachricht kommt
   nicht noch einmal.
5. Ein Zielgewicht eingeben, das schon erreicht ist, also über dem jetzigen Gewicht. Erwartet:
   Unter *Waagen* steht „Zielgewicht erreicht am …“, eine Nachricht kommt nicht.

## Version 0.21.0: Weitere Sprachen per Datei

Den Pi auf 0.21.0 bringen.

1. *System* öffnen. Erwartet: Unter „Systemsprache“ gibt es „Weitere Sprachen“. Bei *Neue Sprache*
   eine wählen, zum Beispiel Französisch, und *Vorlage herunterladen*. Erwartet: Nach spätestens
   ein paar Sekunden ist `reifeos-fr.json` gespeichert.
2. Die Datei in einem Texteditor öffnen und bei ein paar Texten `translation` ausfüllen, zum
   Beispiel bei `"de": "Übersicht"` „Vue d'ensemble“. Bei einem Text mit Platzhalter wie `{name}`
   den Platzhalter absichtlich weglassen.
3. *Sprachdatei hochladen*. Erwartet: Die Sprache steht in der Liste mit der Zahl der übersetzten
   Texte. Der Text ohne Platzhalter ist mit dem Grund genannt.
4. In der Seitenleiste, am Handy unter *Mehr*, *FR* wählen. Erwartet: Die Seite lädt neu, das
   Übersetzte ist französisch, der Rest englisch. Eine Anmeldung ist nicht nötig. Als anderer
   Benutzer oder in einem anderen Browser steht die Sprache auch zur Wahl.
5. Bei *Français* auf *Fehlende Texte* klicken. Erwartet: `reifeos-fr-rest.json` hat nur die Texte
   ohne Übersetzung. Darin einen ausfüllen und die Datei hochladen. Erwartet: Er kommt dazu, die
   anderen bleiben.
6. Als Systemsprache *Français* wählen und bei einem eingerichteten Kanal *Test senden*. Erwartet:
   Die Nachricht ist englisch oder, wenn übersetzt, französisch. *Löschen* bei der Sprache lehnt
   ReifeOS ab, solange sie Systemsprache ist.
7. `sudo systemctl restart reifeos`. Erwartet: Die Sprache ist noch da.
8. Systemsprache wieder auf *Deutsch* stellen und die Sprache löschen. Erwartet: Die Seite ist
   wieder deutsch.

## Version 0.22.0: Demo-Modus

Den Test-Pi auf 0.22.0 bringen, nicht den Schrank: Im Demo-Modus sind dort alle Geräte aus.

1. *Hardware* öffnen. Erwartet: Unter „Verbaute Komponenten im Reifeschrank“ steht „Demo-Modus“.
   Rechts steht „aus“, oder „Simulator“, wenn in `/etc/reifeos/reifeos.toml`
   `backend = "simulator"` steht. In diesem Fall zuerst *Auf echte Hardware umschalten*. Erwartet:
   Nach etwa einer halben Minute steht unter „Betrieb“ „Raspberry Pi mit echter Hardware“. Ohne
   angeschlossene Sensoren meldet ReifeOS danach einen ausgefallenen Klimasensor, das ist richtig.
2. *Demo-Modus einschalten* und bestätigen. Erwartet: Nach etwa einer halben Minute lädt die Seite
   neu. Oben steht auf jeder Seite, auch am Handy, „Demo-Modus: Alle Werte sind simuliert.“
   Angemeldet bist du noch. Hängt ein Display dran, zeigt es „ReifeOS ist beendet“.
3. *Übersicht* und *Verlauf* ansehen. Erwartet: Die Werte beginnen bei etwa 20 °C und 55 % und
   bewegen sich auf deine Sollwerte zu. Der Verlauf ist sonst leer, Programme und Einstellungen sind
   da.
4. Etwas ändern, zum Beispiel einen Sollwert, und ein Reifeprogramm starten.
5. *System* öffnen. Erwartet: Statt „Backup“ und „Backup einspielen“ steht dort, dass es das im
   Demo-Modus nicht gibt. Unter „Update“ steht „Kein Update möglich: der Demo-Modus ist an, bitte erst
   ausschalten.“
6. `sudo reboot`. Erwartet: Der Demo-Modus ist noch an, mit den Werten von vorher im Verlauf.
7. `gpioinfo | grep reifeos`. Erwartet: keine Ausgabe, der Dienst hat keine Relais belegt.
8. Unter *Hardware* den Demo-Modus ausschalten. Erwartet: Der Hinweis ist weg. Sollwert, Programme
   und Verlauf sind wie vor Schritt 2, ohne simulierte Werte. Unter *Ereignisse* steht „Demo-Modus
   beendet, es gelten wieder die Daten von vorher.“
9. `sudo ls /var/lib/reifeos`. Erwartet: Es gibt keinen Ordner `demo` mehr.

## Version 0.23.0: Benutzerhandbuch in der Oberfläche

Den Pi auf 0.23.0 bringen.

1. Am Computer links unten *Benutzerhandbuch* öffnen. Erwartet: Die erste Seite mit Bild und zwei
   Tabellen, „Für Nutzer“ und „Für Admins“. Ist das Fenster breit genug, stehen alle Kapitel auch
   rechts daneben.
2. Ein paar Kapitel öffnen, auch über Links im Text. Erwartet: Jedes beginnt oben, die Bilder sind
   da. *Zurück* im Browser führt an die Stelle, an der du warst.
3. Am Handy *Mehr* > *Benutzerhandbuch* öffnen, am besten in der App auf dem Startbildschirm.
   Erwartet: Text, Tabellen und Bilder passen auf den Bildschirm. *Alle Kapitel* führt zurück.
4. Im Kapitel *Installation* einen Link mit dem Pfeil nach rechts oben antippen. Erwartet: Er
   öffnet sich in einem eigenen Fenster, ReifeOS bleibt dahinter offen.
5. Wenn der Pi seinen Hotspot aufspannen kann: das Handy damit verbinden und das Handbuch öffnen.
   Erwartet: Es ist ohne Internet vollständig da, mit Bildern.

## Version 0.24.0: Benutzerhandbuch auf Englisch

Den Pi auf 0.24.0 bringen.

1. Das *Benutzerhandbuch* öffnen und ein Kapitel wählen, zum Beispiel *Waagen und Zielgewicht*.
   Links unten auf *EN* stellen. Erwartet: Dasselbe Kapitel steht auf Englisch da, auch die Bilder
   zeigen die englische Oberfläche. Mit *DE* ist es wieder deutsch.
2. Auf Englisch über *All chapters* und Links im Text ein paar Kapitel öffnen. Erwartet: Alles
   bleibt auf Englisch.
3. Falls eine weitere Sprache hochgeladen ist: auf sie umstellen. Erwartet: Das Handbuch ist auf
   Englisch.

## Version 1.0.0: das Update vom letzten Release

Das geht erst, wenn der Release 1.0.0 auf GitHub steht. Der letzte davor ist 0.22.0. Ist auf dem Pi
schon eine neuere Version, fehlen in Schritt 1 die Abschnitte bis zu ihr.

1. *System* > *Update* > *Nach Updates suchen*. Erwartet: 1.0.0 wird angeboten, darunter stehen die
   Abschnitte zu 1.0.0, 0.24.0 und 0.23.0.
2. *Auf 1.0.0 aktualisieren* und bestätigen. Erwartet: Nach dem Umschalten lädt die Seite neu, in der
   Seitenleiste steht 1.0.0. Sollwerte, Programme, Benutzer und Verlauf sind wie vorher.
3. *Was ist neu* öffnen, auch auf Englisch. Erwartet: Ganz oben steht 1.0.0 mit der Liste „Seit 0.1.0
   dazugekommen“.
4. Eine SD-Karte mit dem Image aus dem Release schreiben, wie im Handbuch unter
   [Installation](handbuch/admin/installation.md) beschrieben. Erwartet: Der Imager bietet
   „ReifeOS 1.0.0“ an, und der Pi startet damit.
