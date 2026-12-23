# Testlauf am Schrank (Schritt 4.8, Freigabe 2)

ReifeOS regelt zum ersten Mal den echten Schrank: auf einer zweiten SD-Karte im Zero 2 W,
mit den Einstellungen und dem Verlauf aus Pi-Ager. Die Pi-Ager-Karte bleibt unverändert
liegen und ist jederzeit der Weg zurück.

**Fertig, wenn:** Temperatur und Feuchte werden über den ganzen Testlauf gehalten, es gibt
keine ungeklärten Alarme, und die Oberfläche reagiert auf dem Zero 2 W flüssig.

> **Ware im Schrank:** Solange Ware im Schrank hängt, läuft **kein Reifeprogramm**.
> ReifeOS übernimmt die Betriebsart und die Sollwerte, mit denen Pi-Ager gerade regelt
> (Stand 21.12.2026: „Kühlen“ mit 7,0 °C, Abtauen alle 6 Stunden), und hält sie einfach.
> Die kurze Reifung mit einem kleinen Stück aus dem Plan folgt erst, wenn der Schrank leer
> ist (siehe [Später](#später-wenn-der-schrank-leer-ist)).

## Ablauf

| Teil                                                     | Wo           | Dauer          | Wer regelt      |
| -------------------------------------------------------- | ------------ | -------------- | --------------- |
| [1. Karte vorbereiten](#1-karte-vorbereiten)             | Test-Pi 4    | etwa 1 Stunde  | Pi-Ager         |
| [2. Daten übernehmen](#2-daten-aus-pi-ager-übernehmen)   | Test-Pi 4    | 10 Minuten     | Pi-Ager         |
| [3. Karten tauschen](#3-karten-tauschen)                 | Schrank      | etwa 5 Minuten | niemand         |
| [4. Erste Stunde](#4-die-erste-stunde)                   | Browser, SSH | 1 Stunde       | ReifeOS         |
| [5. Testlauf](#5-testlauf-jeden-tag-5-minuten)           | Browser, SSH | einige Tage    | ReifeOS         |
| [Zurück zu Pi-Ager](#zurück-zu-pi-ager)                  | Schrank      | 5 Minuten      | wieder Pi-Ager  |

Teil 1 geht an einem beliebigen Tag vorher. Teil 2 und 3 gehören zusammen: Zwischen der
Kopie der Pi-Ager-Datenbank und dem Tausch fehlen ReifeOS nur diese Minuten im Verlauf.

Die Karte wird im Test-Pi vorbereitet, weil der Zero 2 W im Schrank bis zum Tausch
weiterregelt. Das 64-Bit-Abbild von Raspberry Pi OS startet in beiden.

**Material:** die zweite SD-Karte (ab 16 GB), der Test-Pi 4, am Mac der aktuelle Stand des
Repositorys (`git pull`). Beide Schrank-Karten beschriften, „Pi-Ager“ und „ReifeOS“. Die
Pi-Ager-Karte kommt in keinen anderen Pi und wird nie beschrieben. Für den Schrank-Pi
nehmen die Befehle wie in [0.3](einrichtung.md#03-kopie-der-pi-ager-datenbank)
`pi@pi-ager.local` an, bei Bedarf anpassen.

## 1. Karte vorbereiten

### SD-Karte beschreiben

Im Raspberry Pi Imager wie in [0.2](einrichtung.md#sd-karte-beschreiben), aber:

- Gerät *Raspberry Pi Zero 2 W*, Betriebssystem *Raspberry Pi OS Lite (64-bit)* auf Basis
  von Debian 13 (Trixie)
- Hostname `reifeos-schrank`
- Benutzer `pi` (auf keinen Fall `reifeos`, der Name gehört dem Dienst)
- WLAN: dasselbe Netz, mit dem Pi-Ager im Schrank läuft. Der Zero 2 W kann nur 2,4 GHz.
  Land `DE`, Zeitzone `Europe/Berlin`
- SSH mit deinem öffentlichen Schlüssel

### Im Test-Pi starten

Test-Pi herunterfahren, seine eigene Karte herausnehmen und beiseitelegen, die neue
einstecken, Strom an. Nach ein bis zwei Minuten:

```sh
ssh pi@reifeos-schrank.local

sudo apt update && sudo apt full-upgrade -y
sudo apt install -y i2c-tools sqlite3
```

### Busse wie Pi-Ager einstellen

Derselbe Block wie in [0.2](einrichtung.md#busse-wie-im-schrank-einstellen), nur ohne
`total_mem` (der Zero 2 W hat ohnehin 512 MB):

```sh
sudo tee -a /boot/firmware/config.txt > /dev/null <<'EOF'

[all]
# ReifeOS im Schrank: gleiche Busse wie Pi-Ager
dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27
dtoverlay=spi1-1cs,cs0_pin=16
enable_uart=1
dtoverlay=miniuart-bt
# Relais schon beim Einschalten aus
gpio=3,4,7,8,18,23,24,25=op,dh
EOF

sudo raspi-config nonint do_serial_cons 1   # serielle Konsole aus, UART bleibt fürs Display
sudo reboot
```

Zum Vergleich, was Pi-Ager im Schrank eingestellt hat (liest nur, ändert nichts):

```sh
ssh pi@pi-ager.local "grep -E '^(dtoverlay|dtparam|enable_uart|gpio)' /boot/firmware/config.txt"
```

Erwartet: dieselben `dtoverlay`-Zeilen für I2C-Bus 3, SPI1 und die UART. Steht dort
noch etwas, das zur Hardware gehört (zum Beispiel ein weiteres `dtoverlay`), schick mir
die Ausgabe, bevor es weitergeht.

Im Schrank stand bei Pi-Ager außerdem (Stand 23.12.2026):

- `dtparam=i2c_arm=on`: **nicht** übernehmen. Das schaltet I2C-Bus 1 auf GPIO 2/3, an
  GPIO 3 hängt aber die Heizung. ReifeOS braucht nur Bus 3; auf der neuen Karte bleibt
  die Zeile auskommentiert (`#dtparam=i2c_arm=on`), wie Raspberry Pi OS sie anlegt.
- `dtparam=audio=on` und `dtoverlay=vc4-kms-v3d`: Vorgaben von Raspberry Pi OS, stehen
  auf der neuen Karte schon und stören nicht.

Die `gpio=`-Zeile fehlt bei Pi-Ager; auf der neuen Karte hält sie die Relais schon
während des Starts aus. `total_mem` gehört nur auf den Test-Pi.

Auf der neuen Karte nach dem Neustart gegenprüfen:

```sh
grep -E '^(dtoverlay|dtparam|enable_uart|gpio)' /boot/firmware/config.txt
```

Erwartet: `dtparam=audio=on`, `dtoverlay=vc4-kms-v3d`, die Overlays für Bus 3 und SPI1,
`enable_uart=1`, `dtoverlay=miniuart-bt` und die `gpio=`-Zeile, aber kein `i2c_arm`.

### ReifeOS aufspielen

Am Mac, im Hauptordner des Repositorys:

```sh
git pull
backend/deploy/deploy.sh pi@reifeos-schrank.local
```

Der Dienst startet erst einmal mit dem Simulator. `http://reifeos-schrank.local:8080`
zeigt die Seite zum Passwort-Setzen. Noch **kein** Passwort setzen: Die Datenbank mit
dem Passwort wird gleich wieder gelöscht.

### Konfiguration für den Schrank

Auf `reifeos-schrank` (ssh wie oben). Die Werte stammen aus der Pi-Ager-Datenbank: echte
Hardware statt Simulator, als zweiter Sensor das MiThermometer `ATC_800BF3`,
Fleischfühler 1 und Waage 1:

```sh
sudo sed -i \
  -e 's/^backend = "simulator"/backend = "raspberry_pi"/' \
  -e 's/^external_sensor_type = "sht3x".*/external_sensor_type = "mithermometer"\nmithermometer = "ATC_800BF3"/' \
  -e 's/^external_sensor = false/external_sensor = true/' \
  -e 's/^meat_probes = 0/meat_probes = 1/' \
  -e 's/^scales = 0/scales = 1/' \
  /etc/reifeos/reifeos.toml
```

Steckt in der Tür das Nextion-Display, und hängt die Webcam am Zero, zusätzlich (sonst
weglassen, beides lässt sich später auch im Browser einschalten, unter „Hardware“ bei
„Verbaute Komponenten im Reifeschrank“):

```sh
sudo sed -i -e 's/^display = false/display = true/' /etc/reifeos/reifeos.toml   # Display
sudo sed -i -e 's/^camera = false/camera = true/' /etc/reifeos/reifeos.toml     # Webcam
```

Prüfen:

```sh
grep -E '^(backend|external_sensor|external_sensor_type|mithermometer|meat_probes|scales|display|camera) ' \
  /etc/reifeos/reifeos.toml
sudo -u reifeos reifeos config > /dev/null && echo "Konfiguration in Ordnung"
```

Erwartet: `backend = "raspberry_pi"`, `external_sensor = true`,
`external_sensor_type = "mithermometer"`, `mithermometer = "ATC_800BF3"`,
`meat_probes = 1`, `scales = 1`, Display und Webcam wie gewählt, dann „Konfiguration in
Ordnung“.

### Dienst anhalten und Probedaten löschen

```sh
sudo systemctl disable --now reifeos
sudo sh -c 'rm -f /var/lib/reifeos/reifeos.sqlite3* /var/lib/reifeos/simulator.json'
sudo poweroff
```

Der Dienst startet damit erst auf dem Zero 2 W, mit den übernommenen Daten. Ab hier
**nicht** mehr `deploy.sh` auf diese Karte anwenden, bis sie im Schrank steckt: Die
Installation schaltet den Dienst wieder ein. Ist es doch passiert, die zwei Befehle oben
noch einmal.

Bis zum Tauschtag darf der Test-Pi wieder seine eigene Karte bekommen.

## 2. Daten aus Pi-Ager übernehmen

Am Tauschtag, Pi-Ager regelt dabei weiter. Zuerst in Pi-Agers Oberfläche nachsehen, dass
**kein Reifeprogramm** läuft, und die neue Karte wieder in den Test-Pi stecken und
starten.

Am Mac (wie in [0.3](einrichtung.md#03-kopie-der-pi-ager-datenbank), danach weiter auf
die neue Karte):

```sh
# 1. Auf dem Schrank-Pi die Kopie anlegen (Pi-Ager läuft weiter)
ssh -t pi@pi-ager.local \
  'sudo sqlite3 /var/www/config/pi-ager.sqlite3 ".backup /tmp/pi-ager-kopie.sqlite3" \
   && sudo chmod 644 /tmp/pi-ager-kopie.sqlite3'

# 2. Auf den Mac holen und auf dem Schrank-Pi wieder löschen
mkdir -p ~/ReifeOS-Daten
scp pi@pi-ager.local:/tmp/pi-ager-kopie.sqlite3 ~/ReifeOS-Daten/pi-ager-$(date +%F).sqlite3
ssh -t pi@pi-ager.local 'sudo rm /tmp/pi-ager-kopie.sqlite3'

# 3. Auf die neue Karte
scp ~/ReifeOS-Daten/pi-ager-$(date +%F).sqlite3 pi@reifeos-schrank.local:/tmp/pi-ager.sqlite3
```

Dann auf der neuen Karte:

```sh
ssh -t pi@reifeos-schrank.local

sudo chown reifeos /tmp/pi-ager.sqlite3 && sudo chmod 600 /tmp/pi-ager.sqlite3
sudo -u reifeos reifeos import-piager /tmp/pi-ager.sqlite3
sudo rm /tmp/pi-ager.sqlite3      # enthält Zugangsdaten im Klartext

sudo -u reifeos reifeos program status
sudo -u reifeos reifeos climate
```

Erwartet:

- Der Import meldet die Reifeprogramme, die Einstellungen, die Kalibrierungen
  (`climate`, `climate_external`, `scale_1`, `scale_2`, `meat_probe_1`) und gut eine
  Million Messwerte. Er dauert auf dem Pi 4 unter einer Minute. Die Hinweise zum
  MiThermometer und zu den Zugangsdaten sind erwartet: Das MiThermometer ist schon
  eingestellt, die Zugangsdaten kommen in Teil 4 dazu.
- `program status` zeigt „Es lief noch kein Reifeprogramm.“ Steht dort ein laufendes
  Programm, läuft es auch in Pi-Ager: dann hier aufhören und mir Bescheid geben.
- `climate` zeigt dieselben Werte wie Pi-Ager, Stand 21.12.2026:

  ```text
  Betriebsart     0 Kühlen
  Sollwerte       7,0 °C, 75 %
  Kühlung         ein ab 8,0 °C, aus bei 7,0 °C, danach mindestens 60 s aus
  …
  Abtauen         alle 6 h bis 11,0 °C: Kühlung aus, Heizung an, Umluft an
  ```

Jetzt das Passwort für den Benutzer „admin“ setzen und den Dienst für den nächsten Start einschalten:

```sh
sudo -u reifeos reifeos password
sudo systemctl enable reifeos      # ohne --now: er startet erst im Zero 2 W
sudo poweroff
```

Warten, bis die grüne LED des Test-Pi aus bleibt, dann die Karte herausnehmen.

## 3. Karten tauschen

Ab dem Herunterfahren von Pi-Ager regelt niemand, bis ReifeOS läuft. Mit geschlossener
Tür steigt die Temperatur in diesen Minuten kaum.

1. Pi-Ager herunterfahren (oder in Pi-Agers Oberfläche „Herunterfahren“):

   ```sh
   ssh -t pi@pi-ager.local 'sudo poweroff'
   ```

2. Warten, bis die grüne LED des Zero aus bleibt (etwa 20 Sekunden), dann den Strom
   trennen. Mit USV so, wie du den Schrank-Pi sonst stromlos machst.
3. Pi-Ager-Karte heraus, beiseitelegen. ReifeOS-Karte hinein. Strom an.
4. Nach etwa zwei Minuten `http://reifeos-schrank.local:8080` öffnen und mit dem Passwort
   aus Teil 2 anmelden. Die Kühlung wartet nach dem Start bis zu einer Minute
   (Kompressorschutz, wie bei Pi-Ager).

Erscheint nach fünf Minuten keine Seite und `ssh pi@reifeos-schrank.local` geht auch
nicht: [zurück zu Pi-Ager](#zurück-zu-pi-ager). Geht ssh, aber der Dienst läuft nicht,
schick mir die Ausgabe von:

```sh
ssh pi@reifeos-schrank.local 'systemctl status reifeos --no-pager; journalctl -u reifeos -n 50 --no-pager'
```

## 4. Die erste Stunde

1. **Übersicht:** Innen stehen Werte wie zuletzt in Pi-Ager (zwischen 7 und 8 °C), keine
   Alarme. Die Kühlung schaltet bei 8 °C ein und bei 7 °C aus, die Umluft läuft. Außen
   kommt vom MiThermometer, nach wenigen Sekunden.
2. **Verlauf:** Die Kurven aus Pi-Ager gehen weiter, mit einer Lücke von einigen
   Minuten beim Tausch.
3. **Ereignisse:** „ReifeOS … gestartet“, aber keine Warnung und kein Alarm. Kommt doch
   einer, bitte mit Uhrzeit notieren.
4. **Waage 1:** zeigt etwa denselben Wert wie zuletzt in Pi-Ager. **Nicht** tarieren und
   nicht kalibrieren, die Kalibrierung kommt aus Pi-Ager. Wenn es passt: ein Gewicht, das
   du kennst (zum Beispiel eine 500-g-Packung), kurz dazuhängen. Der Wert steigt um etwa
   so viel und fällt danach wieder.
5. **Tür:** Beim Öffnen geht das Licht an und das UV-Licht bleibt aus, wie bei Pi-Ager.
   Ereignisse zeigt „Schalter geöffnet“ und „Schalter geschlossen“.
6. **Fleischfühler 1:** wie zuletzt in Pi-Ager. Etwa −63 °C heißt: kein Fühler gesteckt,
   das ist dann richtig so. Steckt der Fühler, kurz in die Hand nehmen: Der Wert steigt.
7. **Display** (falls eingeschaltet): Es zeigt Temperatur und Feuchte wie die Übersicht.
   Die Licht-Taste schaltet das Licht für 10 Minuten ein. Zeigt es nichts von ReifeOS,
   steht der Grund im Protokoll:
   `journalctl -u reifeos -b --no-pager | grep -iE "display|nextion" | tail -n 20`.
8. **Webcam** (falls eingeschaltet): Die Seite „Webcam“ zeigt ein aktuelles Bild. Klappt
   das nicht, nimmt `reifeos camera /tmp/bild.jpg` ein Bild auf und sagt, woran es hakt.
9. **Benachrichtigungen:** Die Zugangsdaten wurden absichtlich nicht übernommen. Den
   Kanal, den du am Handy siehst (zum Beispiel Pushover), unter „Benachrichtigungen“
   einrichten und „Test senden“. Für den Testlauf dort zusätzlich zu Stromausfall und USV
   diese Ereignisse auf den Kanal legen: „Temperatur zu niedrig“, „Temperatur zu hoch“,
   „Sensor ausgefallen“, „Alles aus (sicherer Zustand)“, „Interner Fehler im Dienst“.
10. **Grenzwerte für den Testlauf:** Aus Pi-Ager kommen 0 °C und 35 °C, das ist für die
    Ware zu weit. Unter „Regelung“ → „Überwachung“ für den Testlauf „Temperatur Grenzwert
    tief“ 3 °C und „hoch“ 12 °C. Sie gelten für das Mittel über 40 Minuten, das Abtauen bis
    11 °C löst sie deshalb nicht aus. Danach kannst du sie lassen oder zurückstellen,
    Pi-Ager bekommt davon nichts mit.
11. **Speicher:**

    ```sh
    ssh pi@reifeos-schrank.local 'ps -o rss=,args= -u reifeos; free -m | head -2'
    ```

    Erwartet: wie am Test-Pi etwa 60 bis 70 MB für den Dienst.

Optional: Ein Proxy-Host im Nginx Proxy Manager für `reifeos-schrank` wie in
[4.7](test-am-pi.md#app-auf-dem-handy-über-https), mit `trusted_proxies` in
`/etc/reifeos/reifeos.toml` und `sudo systemctl restart reifeos` (wenige Sekunden ohne
Regelung).

## 5. Testlauf: jeden Tag 5 Minuten

Mindestens drei Tage, gern eine Woche. Täglich:

- **Übersicht und Verlauf** (24 Stunden): Die Temperatur pendelt zwischen 7 und 8 °C, alle
  6 Stunden ein Abtauen bis 11 °C, danach kühlt es wieder herunter. Die Feuchte bleibt in
  dem Bereich, den sie vor dem Tausch mit Pi-Ager hatte (in der Betriebsart „Kühlen“
  regelt weder Pi-Ager noch ReifeOS die Feuchte).
- **Ereignisse:** neue Warnungen oder Alarme notieren, mit Uhrzeit.
- **Flüssig?** Am Handy und am Rechner die Seiten wechseln, im Verlauf 30 Tage zoomen.
  Hakt etwas, schreib mir, wo und wie lange.
- **Werte am Pi:**

  ```sh
  ssh pi@reifeos-schrank.local 'ps -o rss=,args= -u reifeos; free -m | head -2; uptime; vcgencmd get_throttled; vcgencmd measure_temp; systemctl show reifeos -p NRestarts; journalctl -u reifeos -p warning --since -24h --no-pager | tail -n 20'
  ```

  Erwartet: Dienst bei etwa 60 bis 70 MB und nicht täglich mehr, `throttled=0x0` (sonst
  ist das Netzteil zu schwach, bei Pi-Ager genauso), unter 70 °C, `NRestarts=0`, im
  Protokoll höchstens erklärbare Warnungen. Das Protokoll gibt es auch im Browser unter
  „Ereignisse“ → „Protokoll“.

Einmal während des Testlaufs:

- **Neustart** unter „System“ → „Neu starten“. Nach etwa zwei Minuten regelt ReifeOS
  weiter, im Verlauf eine kurze Lücke. Danach das Protokoll und den Hardware-Wächter
  prüfen (beides richtet `install.sh` ein):

  ```sh
  ssh pi@reifeos-schrank.local 'journalctl --list-boots --no-pager | tail -n 3; systemctl show -p RuntimeWatchdogUSec'
  ```

  Erwartet: mindestens zwei Zeilen bei den Starts, das Protokoll vor dem Neustart ist also
  noch da (`journalctl -b -1`), und `RuntimeWatchdogUSec=15s`.
- **Backup** unter „System“ → „Backup jetzt“, wenn in Pi-Ager eine NFS-Freigabe
  eingerichtet war (sie wird übernommen). ReifeOS legt dort eine eigene Datei
  `<name>_<datum>.tar.gz` ab und räumt nur eigene Dateien auf, Pi-Agers Abbilder bleiben.

## Zurück zu Pi-Ager

Sofort zurück, wenn:

- die Temperatur außerhalb des Abtauens länger als 30 Minuten über 10 °C oder unter 5 °C
  liegt,
- „Alles aus (sicherer Zustand)“ nicht von selbst endet,
- der Dienst immer wieder neu startet (`NRestarts` steigt) oder die Oberfläche auch nach
  einem Neustart nicht erreichbar ist,
- dir bei der Ware irgendetwas komisch vorkommt.

So geht es zurück:

1. ReifeOS herunterfahren: „System“ → „Herunterfahren“, oder
   `ssh -t pi@reifeos-schrank.local 'sudo poweroff'`. Ist der Pi nicht erreichbar, einfach
   den Strom trennen.
2. Warten, bis die LED aus bleibt, Strom trennen, Pi-Ager-Karte hinein, Strom an.
3. Pi-Ager regelt mit seinen alten Einstellungen weiter. In seinem Verlauf fehlt die Zeit
   des Testlaufs, und was du in ReifeOS geändert hast (Sollwerte, Grenzwerte), kennt
   Pi-Ager nicht.

Die ReifeOS-Karte dann bitte nicht löschen: Mit ihrem Protokoll finden wir den Grund.

## Später, wenn der Schrank leer ist

Der zweite Teil aus dem Plan: eine kurze erste Reifung mit einem kleinen Stück. Dafür ein
kurzes Reifeprogramm starten und Phasenwechsel, Sollwerte und Befeuchter beobachten. Bis
dahin bleibt es beim Kühlbetrieb.

Dann kann auch das Display sein neues Aussehen bekommen, wenn du willst:
[Firmware „ReifeOS“ für das Display](test-am-pi.md#firmware-reifeos-für-das-display). Im
Testlauf bleibt es besser bei Pi-Agers Seiten.

## Was ich danach brauche

- wie lange der Testlauf lief,
- die Werte vom Pi am ersten und am letzten Tag (RSS, `throttled`, `NRestarts`),
- jede Warnung und jeden Alarm mit Uhrzeit, und ob du ihn dir erklären kannst,
- deinen Eindruck von der Oberfläche am Handy und am Rechner,
- was Waage, Fleischfühler, Display, Webcam und MiThermometer gezeigt haben.

Damit lassen sich auch die Schritte abhaken, die bisher auf echte Hardware gewartet haben
(Klimasensor 2.2, Fleischfühler 2.8, Waagen 2.9, Display 2.10, Webcam 3.6).
