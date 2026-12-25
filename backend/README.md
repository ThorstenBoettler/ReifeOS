# ReifeOS-Backend

Kerndienst von ReifeOS in Python 3.13. Übersicht, Lizenz und Herkunft stehen in der
[README im Hauptordner](../README.md).

```sh
uv sync                     # Umgebung anlegen
uv run reifeos --version
uv run reifeos -c reifeos.dev.toml run     # Dienst mit Simulator starten, Ende mit Ctrl+C
uv run reifeos -c reifeos.dev.toml config  # wirksame Konfiguration anzeigen
uv run pytest               # Tests
uv run ruff check           # Lint
uv run ruff format          # Formatieren
uv run mypy                 # Typprüfung
```

## Betrieb auf dem Pi

Voraussetzung ist Raspberry Pi OS Lite 64 Bit auf Basis von Debian 13 (Trixie), eingerichtet
wie in [Einrichtung, Schritt 0.2](../docs/einrichtung.md). Den aktuellen Stand vom PC auf
den Test-Pi spielen (aus dem Hauptordner des Repositorys):

```sh
backend/deploy/deploy.sh <benutzer>@reifeos-test.local
```

Das Skript baut das Paket, kopiert es mit [`deploy/install.sh`](deploy/install.sh) per SSH
auf den Pi und führt dort die Installation aus. Beim ersten Mal legt sie den
Systembenutzer `reifeos` an (kein Login, nur in den Gruppen `gpio`, `i2c`, `spi`,
`dialout` und `video`), die Python-Umgebung unter `/opt/reifeos/versions/<Version>`, die
Konfiguration und den Dienst. `/opt/reifeos/current` zeigt auf die laufende Version, Dienst
und `/usr/local/bin/reifeos` gehen über diesen Verweis. Jedes weitere Mal legt sie die neue
Version daneben, schaltet um und behält die vorige (für den Rückfall eines Updates); eine
vorhandene Konfiguration bleibt unverändert. Die alte Umgebung `/opt/reifeos/venv` (bis 0.7.0)
wird dabei zu einem Verweis auf `current`. Ist `reifeos` auf dem Pi schon ein normaler Login-Benutzer, bricht sie ab,
ohne etwas zu ändern. Danach wird der Dienst neu gestartet und geprüft, ob er läuft. Die
Abhängigkeiten kommen in genau den Versionen aus `uv.lock` (per Hash geprüft) von PyPI,
der Pi braucht dafür Internet.

- Konfiguration: `/etc/reifeos/reifeos.toml` (Vorlage: [`deploy/reifeos.toml`](deploy/reifeos.toml))
- Dienst: [`deploy/reifeos.service`](deploy/reifeos.service), läuft als Benutzer `reifeos`,
  wird nach einem Absturz und bei hängender Ereignisschleife (Watchdog, 30 s) neu gestartet
- Logs: `journalctl -u reifeos` (nur Warnungen und Fehler: `journalctl -u reifeos -p warning`),
  ohne SSH in der Oberfläche unter „Ereignisse“ → „Protokoll“, in der
  [Systemsprache](#texte-auf-englisch). Raspberry Pi OS hält das
  Journal sonst nur im Speicher; `install.sh` legt es auf die SD-Karte (höchstens 64 MB,
  [`deploy/reifeos-journald.conf`](deploy/reifeos-journald.conf)), damit nach einem
  Absturz oder Stromausfall noch zu sehen ist, was davor war (`journalctl -b -1`).
- Hardware-Wächter: Hängt der ganze Pi, bleiben die Relais so stehen, wie sie gerade sind.
  `install.sh` lässt systemd deshalb den Wächter im Chip bedienen
  ([`deploy/reifeos-watchdog.conf`](deploy/reifeos-watchdog.conf)): Bleibt systemd 15 s
  stumm, startet der Pi neu, und `config.txt` hält die Relais aus, bis der Dienst wieder
  regelt.
- Systemhelfer: [`deploy/reifeos-helper.socket`](deploy/reifeos-helper.socket) und
  [`deploy/reifeos-helper.service`](deploy/reifeos-helper.service), Logs mit
  `journalctl -u reifeos-helper`. Für das Backup installiert `install.sh` das Paket
  `nfs-common`, falls es fehlt. Einen sudo-Eintrag für `reifeos` braucht es nicht; findet
  `install.sh` doch einen, warnt es.

## Updates (ab 0.8.0)

Neue Versionen kommen als Release von GitHub (wie einer entsteht:
[Entwicklung, Release](../docs/entwicklung.md#release)), ohne neue SD-Karte. Im Browser
unter „System“ > „Update“ oder auf dem Pi:

```sh
reifeos update status                    # was läuft, wie lief das letzte Update
reifeos update check                     # neueste Version auf GitHub
sudo reifeos update install              # die neueste einspielen und zusehen
sudo reifeos update install 0.8.1        # eine bestimmte
sudo reifeos update install --file reifeos-0.8.1-update.tar.gz   # ohne Internet
sudo reifeos update install --simulate-failure   # zum Ausprobieren: scheitert nach dem
                                                 # Umschalten, der Pi geht zurück
```

Das Update läuft als eigene systemd-Unit `reifeos-update` (Logs:
`journalctl -u reifeos-update`), mit dem Code der laufenden Version:

1. Update-Datei laden und Prüfsumme und Größe gegen GitHub prüfen.
2. Die neue Version mit `install.sh --prepare` neben die alte legen
   (`/opt/reifeos/versions/<neu>`); der Dienst regelt dabei weiter.
3. Dienst anhalten (alle Relais aus), Datenbank nach `<data_dir>/update/before-<neu>.sqlite3`
   sichern, mit der neuen Version die Migrationen ausführen, `install.sh --activate` schaltet
   `/opt/reifeos/current` um.
4. Dienst starten. Läuft er 30 s ohne Neustart und antwortet die API, ist das Update fertig;
   die vorige Version bleibt liegen, ältere werden gelöscht.
5. Sonst: Dienst anhalten, Datenbank aus der Sicherung zurück, Systemdateien zurück, auf die
   alte Version zurückschalten und sie starten. Das Ereignis „Update zurückgenommen“ sagt warum.

Der Stand steht in `/var/lib/reifeos-update/status.json`. Der Dienst sieht einmal am Tag auf
GitHub nach (`[update]` in der Konfiguration, `check = false` schaltet das ab) und meldet eine
neue Version einmal als Ereignis „Neue ReifeOS-Version“. Was seit der laufenden Version neu ist,
liest er aus der `CHANGELOG.md` am Tag der neuen Version (`reifeos/update/changelog.py`), denn
nicht jede Version bekommt einen Release. Lässt sie sich nicht laden, steht dort der Text des
Release. Für die englische Oberfläche liest er dazu die `CHANGELOG.en.md` (`notes_en` in der
API); fehlt sie, zeigt die Seite den deutschen Text.

Von Hand zurück auf die vorige Version (sie liegt noch unter `/opt/reifeos/versions/`), mit der
Datenbank von vor dem Update:

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos database restore /var/lib/reifeos/update/before-0.8.1.sqlite3
sudo /opt/reifeos/versions/0.8.0/bin/python -m reifeos.update.layout switch 0.8.0
sudo systemctl start reifeos
```

## Relais von Hand schalten

Auf dem Pi, zum Verdrahten und Prüfen (Anleitung: [Prüfen am Test-Pi](../docs/test-am-pi.md)).
Jeder Befehl beginnt und endet mit allen Relais aus, auch bei Ctrl+C.

```sh
reifeos relay list                    # Belegung: Relais, GPIO, Pin der Stiftleiste
reifeos relay test [--for 2]          # jedes Relais nacheinander kurz an
reifeos relay on cooling [--for 10]   # einzelne Relais an, bis Ctrl+C oder Ablauf
```

Die Pins sind die von Pi-Ager. Angesteuert wird über libgpiod (Paket `gpiod`, nur unter
Linux), der Benutzer braucht dafür nur die Gruppe `gpio`. Läuft der Dienst mit echter
Hardware (`backend = "raspberry_pi"`), belegt er die Relais; dann vorher
`sudo systemctl stop reifeos`.

## Klimasensoren ablesen

```sh
reifeos sensor              # eingestellte Sensoren einmal ablesen
reifeos sensor --watch [2]  # alle 2 s, bis Ctrl+C
```

Unterstützt sind SHT3x, SHT85, SHT4x, AHT1x, AHT2x und AHT30 am I2C-Bus 3, wie bei
Pi-Ager. Welcher Sensor an welcher Adresse sitzt, steht unter `[hardware]` in der
Konfiguration (`sensor_type`, `sensor_address`, `external_sensor_type` ...). Der Befehl
liest direkt am Bus, auch wenn der Dienst noch mit dem Simulator läuft. Zugriff über
`/dev/i2c-3`, der Benutzer braucht die Gruppe `i2c`.

Der zweite Sensor kann auch ein MiThermometer über Bluetooth sein, siehe unten.

## MiThermometer über Bluetooth

Seit Schritt 2.11 kann der zweite Sensor (außerhalb des Schranks) ein Xiaomi
MiThermometer 2 (LYWSD03MMC) sein, wie bei Pi-Ager (zweiter Sensortyp 14). Es braucht
die eigene Firmware von pvvx ("ATC_MiThermometer") mit dem Advertising type **Custom**,
also so, wie es für Pi-Ager eingerichtet ist. Das Thermometer sendet alle paar Sekunden
seine Werte an jeden, der zuhört; es gibt keine Verbindung und kein Koppeln. Darum kann
ein zweiter Pi es mithören, ohne Pi-Ager zu stören.

```toml
[hardware]
external_sensor = true
external_sensor_type = "mithermometer"
mithermometer = "ATC_800BF3"   # Name wie im Pi-Ager-Webinterface, oder die Bluetooth-Adresse
```

```sh
reifeos sensor --watch   # wartet bis 15 s auf das erste Paket, zeigt Batterie, Empfang und Alter
```

`reifeos sensor` geht auch, während der Dienst läuft: BlueZ, der Bluetooth-Dienst des
Systems, reicht die Pakete an beide weiter. Der Benutzer braucht Zugriff auf BlueZ
(Gruppe `bluetooth`; für den Dienst trägt `deploy/install.sh` sie ein). Mit
`[simulator] real_mithermometer = true` kommen die Außenwerte des simulierten Schranks
vom echten Thermometer, zum Ausprobieren ohne andere Sensoren.

Ein Paket gilt 120 Sekunden lang, wie Pi-Agers `Mi_Timeout`. Kommt so lange keins (außer
Reichweite, Batterie leer, Bluetooth gestört), liefert der Sensor nichts mehr: Die Werte
bleiben leer, und nach drei leeren Messungen meldet der Kern `sensor_failed` (Warnung),
wie Pi-Ager `Mi_Sensor_failed`. Kommen wieder Pakete, folgt `sensor_recovered`.

Ab wann der Ausfall gemeldet wird, ist seit 0.9.0 eine Einstellung: `mithermometer` mit
`warn_after_min` (1 bis 1440, Standard 2), in der Oberfläche unter „Hardware“, nur für
Admins. Sie wirkt sofort. Die Werte gelten trotzdem höchstens 120 Sekunden, die Regelung
rechnet also nie mit älteren: Zwischen den 120 Sekunden und der eingestellten Zeit sind
sie leer, zählen aber noch nicht als Ausfall (`SensorWaitingError`, eine Zeile im Log).
Steht die Einstellung auf 1 Minute, sind auch die Werte schon nach einer Minute leer.

Nach dem Start des Dienstes hat das Thermometer dieselbe Zeit als Schonzeit, mindestens
aber zwei Minuten: Bis zum ersten Paket bleiben die Werte leer, zählen aber nicht als
Ausfall, außer Bluetooth ist gestört oder das Thermometer sendet in einem anderen
Format. Am Pi Zero 2 W im Schrank kam das erste Paket erst nach etwa zwei Minuten, und
jeder Neustart meldete sonst „Sensor ausgefallen“. Der Scan selbst gibt nie auf: Läuft
BlueZ nicht, ist Bluetooth aus oder fehlt der Adapter, versucht er es nach 2 Sekunden
wieder, dann nach immer längeren Pausen bis zu einer Minute. Kam 60 Sekunden lang kein
Paket, startet er den Scan neu, weil BlueZ nicht meldet, wenn ein eigener Neustart den
Scan beendet hat. Der Feuchte-Offset aus Pi-Ager (`humidity_offset`, Spalte
MiThermometer) gilt wie bei den anderen Sensoren.

Die Umrechnung der Pakete und das Zeitlimit sind aus Pi-Agers `ATC_xxxxxx.py` und
`sensors/pi_ager_cl_sensor_MiThermometer.py` übernommen; die Tests vergleichen sie mit
dem Originalcode (`tests/piager_mithermometer_reference.py`). Bewusst anders als bei
Pi-Ager:

- bleak über BlueZ statt bluepy: Der Scan läuft im Dienst, nicht als eigener Prozess,
  und das letzte Paket bleibt im Speicher statt in der Tabelle `atc_data`. bleak wird
  nur geladen, wenn ein MiThermometer eingestellt ist (einige MB Speicher).
- Die Schonzeit nach dem Start und die einstellbare Zeit bis zur Meldung (siehe oben) gibt
  es in Pi-Ager nicht.
- BlueZ scannt aktiv; passiv geht mit BlueZ nur mit dessen experimentellen Funktionen.
  Das Thermometer antwortet dann zusätzlich auf Anfragen des Pi, was seine Batterie kaum
  belastet.
- Pakete in einem anderen Format (atc1441, BTHome, Xiaomi) werden gemeldet, mit dem
  Hinweis auf „Custom“. Pi-Ager rechnet sie in falsche Werte um.
- Die Warnung kommt nach drei leeren Messungen, also etwa 30 Sekunden nach dem
  Zeitlimit; Pi-Ager meldet sofort. Direkt nach dem Start des Dienstes ist die erste
  Messung leer, bis das erste Paket da ist (eine Zeile im Log, keine Warnung).
- Die Batteriespannung steht in der Messung des Sensors (`reifeos sensor`), die
  Oberfläche zeigt sie ab Phase 3; Pi-Ager schreibt sie in `current_values`.

## Regelung

Der Dienst regelt Temperatur und Feuchte wie Pi-Ager: fünf Betriebsarten (Kühlen,
Kühlen mit Befeuchtung, Heizen mit Befeuchtung, Automatik mit Befeuchtung, Automatik mit
Be- und Entfeuchtung), Hysteresen, Offsets und Verzögerungen nach Solltemperatur aus den
Pi-Ager-Tabellen, die Befeuchter-Sperre nach der Kühlung, der Nachlauf des Entfeuchters
und der Vergleich der absoluten Feuchte innen und außen vor dem Einschalten der Abluft.
Die Umluft läuft mit Kühlung, Heizung und Befeuchter. Die Feuchte-Offsets der
Klimasensoren rechnet der Kern auf jede Messung auf.

Dazu kommt die Zeitsteuerung, ebenfalls wie bei Pi-Ager (seit Schritt 2.4):

- Umluft und Abluft laufen im Takt: `on_s` Sekunden an, `off_s` Sekunden Pause.
  `off_s = 0` heißt immer an, `on_s = 0` immer aus. Der Takt kommt zur Regelung dazu.
- UV-Licht und Licht: aus, im Takt (beginnt beim Start mit „an“) oder täglich ab einer
  Uhrzeit für eine Dauer.
- Das UV-Licht lässt sich pausieren (Pi-Agers Knopf „UV-Licht aus“), und auf Wunsch läuft
  die Umluft mit, solange es an ist.

Und der Schutz des Kompressors, auch wie bei Pi-Ager (seit Schritt 2.5):

- **Einschaltverzögerung:** Hat die Regelung den Kompressor ausgeschaltet, bleibt er
  `compressor_delay_s` Sekunden aus (Pi-Ager `delay_cooler`, üblich 60 s), damit sich der
  Druck im Kältekreis ausgleicht.
- **Abtauen:** Liegt der Sollwert unter `temperature_limit`, taut der Schrank alle
  `cycle_hours` Stunden ab: Kühlung aus, Heizung an, Umluft nach Einstellung, bis es
  `temperature_offset` Grad wärmer ist als der Sollwert. Solange regelt die Regelung
  Kühlung, Heizung und Umluft nicht, auch der Umluft-Timer hat Pause. Beginn und Ende
  stehen als Ereignis `defrost_started` und `defrost_stopped` im Log.
- **Stromprüfung:** Mit einem Stromsensor an der Zuleitung des Kompressors (Pi-Ager: LEM
  HO 6-P als Fleischfühler 4) merkt der Dienst, wenn der Kompressor nicht dem Relais
  folgt. Ist die Kühlung drei Durchläufe lang an und fließt höchstens `threshold_a`
  Ampere, meldet er den Alarm `compressor_not_running` (Kühlung ausgefallen); ist sie
  drei Durchläufe aus und es fließt mehr, `compressor_not_stopping` (Relais klebt).
  Der Alarm wiederholt sich alle `repeat_min` Minuten. Den Sensor schaltet
  `current_sensor = true` unter `[hardware]` ein; sein Treiber am Raspberry Pi kommt mit
  Schritt 2.8, im Simulator gibt es ihn schon. `compressor_fault = "no_start"` oder
  `"no_stop"` unter `[simulator]` lässt den simulierten Kompressor ausfallen.

Die Einstellungen kommen aus dem Pi-Ager-Import oder über die API (`PATCH /api/settings`,
siehe [API und Login](#api-und-login)); was über die API kommt, gilt sofort. Ohne
Einstellungen bleiben alle Relais aus, und das Log meldet `control_inactive`. Was der
Dienst damit macht und wie man auf dem Pi einzelne Werte ändert (das liest der Dienst
erst beim nächsten Start):

```sh
sudo -u reifeos reifeos climate          # Betriebsart, Sollwerte, Schaltpunkte, Timer, Abtauen
sudo -u reifeos reifeos settings show    # die Einstellungen als JSON
sudo -u reifeos reifeos settings set timers '{"exhaust": {"on_s": 60, "off_s": 120}}'
sudo systemctl restart reifeos           # übernimmt die Änderung
```

`settings set` ändert nur die genannten Werte (`climate`, `timers`, `defrost`,
`compressor_check`, `monitoring`, `mithermometer`, `switch`, `buzzer`, `notifications` oder
`system`), prüft sie wie jede andere Änderung und speichert sie als eigene
ReifeOS-Einstellung, die Vorrang vor dem Pi-Ager-Import hat. Die Zeiten der Timer stehen
in Sekunden, wie bei Pi-Ager.

Auf einem Pi ohne Sensoren lässt sich die Regelung trotzdem an den echten Relais
beobachten: mit `backend = "simulator"` und `gpio_relays = true` unter `[simulator]`
schaltet der Simulator die Relais am GPIO mit.

Die Tests vergleichen die Schaltentscheidungen in jeder Betriebsart, mit laufenden
Timern, beim Abtauen und bei ausgefallenem Kompressor mit Pi-Agers Originalcode, der
dafür unverändert in `tests/piager_reference.py` liegt, samt den gemeldeten Ereignissen.
Bewusst anders als bei Pi-Ager:

- Offsets und Verzögerungen werden für jeden Sollwert neu aus den drei Tabellen
  berechnet, auch die des Entfeuchters. Pi-Ager rechnet diese nur beim Speichern der
  Einstellungsseite um, nicht beim Phasenwechsel einer Reifetabelle, und rundet dort die
  Offsets auf eine Nachkommastelle.
- Pi-Ager 4.0 hat keine Tabellen, nur einzelne Werte. Sie werden zu Tabellen mit einer
  Zeile, die für jeden Sollwert gilt.
- Fällt eine Messung aus, bleiben die Relais, wie sie sind. Nach drei Ausfällen in Folge
  geht der Schrank in den sicheren Zustand, alle Relais aus. Pi-Ager lässt sie stehen.
- Die Takte laufen auf der monotonen Uhr, ein Stellen der Uhrzeit (etwa beim ersten
  Zeitabgleich nach dem Start, der Pi hat keine Batterie-Uhr) verschiebt sie nicht. Nur
  „täglich ab“ richtet sich nach der Uhrzeit. Pi-Ager nimmt für alles die Uhrzeit.
- Die Umluft folgt dem UV-Licht im selben Durchlauf. Bei Pi-Ager setzt ein eigener Thread
  das UV-Relais bis zu 0,4 s später, die Umluft zieht dann einen Durchlauf später nach.
- Wie bei Pi-Ager rechnet die Regelung in ganzen Sekunden (Pi-Ager:
  `int(time.time())`): Startet ein Takt neu, etwa der Abtauzyklus, fällt der Bruchteil
  der Sekunde weg. Mit Bruchteilen wanderte das Abtauen in acht Wochen um eine Minute
  gegen Pi-Ager (gefunden im Vergleichstest, Schritt 2.12).
- Wie bei Pi-Ager prüfen die Timer die Zeit einmal pro Messrunde (alle 10 s). Eine Pause
  der Lüfter dauert deshalb eine Runde länger als eingestellt, der Lauf danach eine Runde
  kürzer. Ein Lichtfenster „täglich ab“, das über Mitternacht geht, wird nach einem
  Neustart nach Mitternacht erst am Abend wieder eingeschaltet.
- Die Einschaltverzögerung läuft auch, wenn der Kompressor ohne die Regelung aus war:
  nach dem Start des Dienstes (er kann bis kurz vorher gelaufen sein, etwa vor einem
  `systemctl restart`) und nach dem sicheren Zustand. Pi-Ager startet sie nur, wenn
  seine Regelung den Kompressor ausschaltet.
- Abtauen und Stromprüfung nehmen die Werte der laufenden Messrunde. Bei Pi-Ager sehen
  beide die der vorigen Runde (das Abtauen läuft vor dem Lesen der Sensoren, der Strom
  kommt aus der Datenbank, bevor die Runde ihn neu schreibt). Ein Abtauen endet dadurch
  eine Runde (10 s) früher.
- Pi-Agers Hauptschalter „Pi-Ager aus“ gibt es seit Schritt 2.10 als Start/Stopp am
  Display und mit `reifeos control` (siehe unten). Wie dort endet angehalten ein
  laufendes Abtauen; beim Start beginnt der Abtauzyklus neu.
- Das Licht von Hand für zehn Minuten gibt es seit Schritt 2.10 mit der Licht-Taste am
  Display, den Schalter am Schrank seit Schritt 2.7 (beides siehe unten).

## Reifeprogramme

Ein Reifeprogramm (Pi-Ager: Reifetabelle) ist eine Folge von Phasen, jede mit einer Dauer
in Stunden. Beginnt eine Phase, stellt sie Betriebsart, beide Sollwerte und die Takte von
Umluft und Abluft ein, wie Pi-Ager (seit Schritt 2.6). Was die Phase offen lässt, bleibt,
wie es in dem Moment eingestellt ist. Die Offsets nach Solltemperatur kommen von selbst
mit. Die Werte werden als Einstellungen gespeichert, wie Pi-Ager sie in seine Config
schreibt, und bleiben nach dem Ende des Programms und nach einem Stopp stehen.

```sh
sudo -u reifeos reifeos program list                       # Programme, Phasen, Dauer
sudo -u reifeos reifeos program show BasicSalami12Tage2    # die Phasen eines Programms
sudo -u reifeos reifeos program start BasicSalami12Tage2   # --phase N --hour N: mittendrin
sudo -u reifeos reifeos program status                     # Phase, Stunde, nächster Wechsel
sudo -u reifeos reifeos program stop                       # die Werte der Phase bleiben
```

Start und Stopp stehen nur in der Datenbank (Tabelle `program_runs`); der Dienst sieht
alle 10 s nach und braucht keinen Neustart, nach einem Start über die API sofort. Jeder Start, Phasenwechsel, Stopp und das Ende
stehen als Ereignis im Log (`program_started`, `program_phase`, `program_stopped`,
`program_finished`, nach einem Neustart `program_resumed`), mit den Werten vorher und
nachher. So ist jeder Sollwert, den eine Phase überschrieben hat, nachvollziehbar. Ändert
man während eines Programms Einstellungen mit `reifeos settings set`, weist der Befehl
darauf hin, dass der nächste Phasenwechsel sie wieder nach dem Programm stellt.

**Ein laufendes Programm ändern** (seit Schritt 4.5, der Editor der Oberfläche): Ein Lauf
hat seine eigene Kopie der Phasen. Ändert man das Programm, das gerade läuft
(`PUT /api/programs/{id}`), bekommt der Lauf die neuen Phasen mit. Er bleibt in seiner
Phase und ihrer Zeit; geänderte Werte der laufenden Phase stellt der Dienst sofort ein
(Ereignis `program_changed`), spätere Phasen gelten ab ihrem Beginn. Ist die laufende
Phase jetzt kürzer, als sie schon läuft, beginnt die nächste. Weniger Phasen als die, in
der es gerade ist, lehnt die API ab (409). Wird ein Programm gelöscht, läuft sein Lauf mit
der Kopie weiter.

**Reifeprotokoll** (seit 0.3.0): `GET /api/program-runs/{id}/report` macht aus einem Lauf
ein PDF: Kennzahlen, Phasen mit Soll und Ist, Diagramme, Laufzeiten der Relais, Messwerte und
Schaltungen je Tag, Ereignisse. Eine eigene Tabelle gibt es dafür nicht, alles kommt aus
Messwerten, Relaiswechseln und Ereignissen; wann eine Phase begann, sagen `program_started`
und `program_phase`. Damit die Regelung davon nichts merkt:

- Die Datenbank rechnet, in kurzen Schritten von höchstens einem Tag; dazwischen kommen
  Programm und Browser an die Reihe. Gezeichnet wird in einem Thread, immer nur ein
  Protokoll zur gleichen Zeit.
- Das PDF schreibt ReifeOS selbst (`report/pdf.py`), ohne zusätzliche Bibliothek. 55 Tage aus
  einem echten Pi-Ager-Verlauf (66.000 Messwerte) brauchen auf dem PC 0,3 s und werden 82 kB
  groß, mit allen 3.800 Schaltungen 0,4 s und 183 kB.
- Relais zählen bei einem Neustart des Dienstes als aus, nach einem Stromausfall ab dem
  letzten Messwert davor. Das Gewicht ist der mittlere Wert einer Stunde, damit ein kurz
  abgenommenes Stück nicht stört.
- „Soll“ in der Tabelle der Phasen ist der Wert des Programms, außer jemand hat ihn während
  der Phase verstellt: Dann steht dort, was wirklich eingestellt war.
- Das PDF gibt es auf Deutsch und Englisch (seit 0.16.0, `lang=de` oder `lang=en`), samt
  Dateiname, Zahlen und Daten. Die Oberfläche fordert es in der Sprache an, in der sie gerade
  steht. Name, Beschreibung und Kommentare des Programms stehen da, wie sie eingegeben wurden.

Der Dienst speichert die Phase und die Stunden darin, wenn eine Stunde voll ist, und
genau, wenn er stoppt. Nach einem Neustart läuft das Programm dort weiter. Die Zeit, in
der der Dienst nicht lief, zählt wie bei Pi-Ager nicht mit; nach einem Stromausfall
beginnt die angefangene Stunde von vorn. Phasen und Stunden außerhalb des Programms
heißen die letzte Phase und ihre letzte Stunde, wie bei Pi-Ager. Beim Start prüft
`program start`, ob alle Phasen zu den Einstellungen passen (etwa Feuchte bis 95 %).

Die Tests lassen Pi-Agers Reifetabellen-Thread, der unverändert in
`tests/piager_agingtable_reference.py` liegt, und ReifeOS dieselben Programme laufen:
Start am Anfang und mittendrin, Stopp, Stromausfall mit Neustart. Phasenwechsel,
geschriebene Werte, Phase und Stunde müssen gleich sein. Bewusst anders:

- Die Zeit läuft auf der monotonen Uhr statt der Uhrzeit, und eine Phase beginnt genau,
  wenn die vorige ihre Stunden hat, nicht erst bei der nächsten Prüfung (Pi-Ager prüft
  jede Sekunde, der Unterschied ist höchstens eine Sekunde pro Phase).
- Pi-Ager schneidet die Nachkommastellen der Phasenwerte ab, seine Tabellen kennen aber
  ohnehin nur ganze Zahlen. ReifeOS behält sie.
- Ein Fehler in Pi-Ager: Steht eine Phase auf Betriebsart 0 (Kühlen), schreibt Pi-Ager
  ihre Werte und bricht dann ab (ein Log-Text fehlt in dieser Betriebsart); das Programm
  bleibt in dieser Phase stehen, bis Pi-Ager neu startet. ReifeOS läuft weiter.
- Läuft beim Import ein Programm in Pi-Ager, setzt ReifeOS es in derselben Phase und
  Stunde fort.

## Fleischfühler und Stromsensor

Bis zu vier Fleischfühler hängen wie bei Pi-Ager an einem MCP3204, einem Wandler mit 12
Bit am SPI-Bus 1 (Chip-Select an GPIO 16, `dtoverlay=spi1-1cs,cs0_pin=16`). Jeder Fühler
ist ein NTC, der mit 47 kΩ einen Spannungsteiler bildet; aus dem Widerstand rechnet
ReifeOS mit drei Koeffizienten je Fühlertyp die Temperatur aus (Steinhart-Hart). Kanal 4
kann statt eines Fühlers einen Stromwandler von LEM (HO 6-P) in der Zuleitung des
Kompressors messen, für die Stromprüfung aus Schritt 2.5.

```sh
sudo -u reifeos reifeos probes              # alle vier Kanäle einmal ablesen
sudo -u reifeos reifeos probes --watch [2]  # alle 2 s, bis Ctrl+C
reifeos probes types                        # die Fühlertypen mit ihren Nummern
sudo -u reifeos reifeos probes set 1 Fantast    # Fühlertyp von Kanal 1 speichern
sudo -u reifeos reifeos probes set 4 18         # Kanal 4: Stromwandler LEM-HO6P-AC
sudo -u reifeos reifeos probes set 2 0          # Kanal 2: kein Fühler
```

`probes` zeigt je Kanal den Rohwert (0 bis 4095), den Widerstand und die Temperatur, auf
Kanal 4 mit Stromwandler den Strom. Ein Rohwert unter 15 oder über 4080 heißt wie bei
Pi-Ager "nicht eingesteckt". Der Befehl liest direkt am Bus, auch wenn der Dienst mit
dem Simulator läuft oder selbst gerade liest (Zugriff über `/dev/spidev1.0`, Gruppe
`spi`). Die Fühlertypen sind die 19 von Pi-Ager (Tabelle `meat_sensortypes`). Welcher
an welchem Kanal steckt, steht als Kalibrierung `meat_probe_1` bis `meat_probe_4` in
der Datenbank; der Import übernimmt das aus Pi-Ager (`meat1_sensortype` ...), sonst
setzt es `probes set`. Der Dienst liest die Typen beim Start.

In der Konfiguration sagt `meat_probes`, wie viele Fühler ab Kanal 1 stecken, und
`current_sensor = true`, dass Kanal 4 den Strom misst (dann höchstens drei Fühler). Ein
Fühler ohne Typ zeigt nichts an, der Dienst sagt das beim Start im Log. Ohne
gespeicherten Typ gilt auf Kanal 4 der LEM-HO6P-AC, den Pi-Agers Stromprüfung voraussetzt.
Der Strom steht in der Datenbank in einer eigenen Spalte (`compressor_current`), der
Verlaufsimport ordnet Pi-Agers vierten Fühler dort ein, wenn er ein Stromwandler war.

Umgerechnet wird genau wie in Pi-Ager (`pi_ager_mcp3204.py`), auch mit 273 statt 273,15
für Kelvin; die Tests vergleichen jede Umrechnung mit Pi-Agers Originalcode, der dafür
unverändert in `tests/piager_mcp3204_reference.py` liegt. Bewusst anders:

- Den SPI-Bus spricht ReifeOS direkt über den Kernel an (`hardware/spi.py`), ohne das
  Paket `spidev`, wie schon den I2C-Bus.
- Fühlertyp und Belegung stehen als Kalibrierung statt in `config`; die Werte sind
  dieselben.
- Der Strom hat in der Datenbank eine eigene Spalte statt `temperature_meat4`.

## Waagen

Bis zu zwei Waagen, wie bei Pi-Ager je eine Wägezelle mit einem HX711 (24-Bit-Wandler)
an zwei GPIOs: Waage 1 mit Daten an GPIO 5 (Pin 29) und Takt an GPIO 6 (Pin 31), Waage 2
mit Daten an GPIO 10 (Pin 19) und Takt an GPIO 9 (Pin 21). Wie viele es sind, sagt
`scales` unter `[hardware]`.

```sh
sudo -u reifeos reifeos scale                      # einmal ablesen
sudo -u reifeos reifeos scale --watch [2]          # alle 2 s, bis Ctrl+C
sudo -u reifeos reifeos scale tare 1               # was dranhängt, gilt als Null
sudo -u reifeos reifeos scale calibrate 1 500      # mit einem Gewicht von 500 g
```

Das Gewicht ist wie bei Pi-Ager `Rohwert / Referenzwert - Nullpunkt`, gefiltert über die
letzten 20 Lesungen: ohne die kleinste und die größte, dann der Mittelwert derer, die
höchstens eine Standardabweichung vom Mittel liegen. Der Dienst nimmt bei jeder Messung
(alle 10 s) eine neue Lesung dazu. Referenzwert und Nullpunkt stehen als Kalibrierung
`scale_1` und `scale_2` in der Datenbank; der Import übernimmt sie aus Pi-Agers Tabellen
`scale1_settings` und `scale2_settings`, sonst setzt sie `scale calibrate`. Der Dienst
liest sie beim Start. Im laufenden Betrieb tariert und kalibriert man über die API
(`/api/calibrations/scales/N/...`), das gilt sofort.

`scale calibrate` geht vor wie Pi-Agers Assistent: eine Messung mit der leeren Waage,
eine mit dem bekannten Gewicht, daraus der Referenzwert, dann die Tara mit der wieder
leeren Waage. Der Befehl sagt jeweils, wann das Gewicht auf- und abzunehmen ist. Jeder
Schritt nimmt 20 frische Lesungen; eine Lesung dauert, bis der HX711 nach dem Aufwachen
bereit ist, bis zu einer halben Sekunde. Die Befehle sprechen den HX711 direkt an. Läuft
der Dienst mit echter Hardware, gehören ihm die GPIOs, dann vorher
`sudo systemctl stop reifeos`; danach übernimmt er die neue Kalibrierung beim Start.

Gelesen und gefiltert wird genau wie in Pi-Ager (`pi_ager_cl_sensor_hx711.py`,
`pi_ager_cl_scale.py`): Takt für Takt mit libgpiod, nach jeder Lesung schläft der HX711,
und ein Takt, der 100 µs oder länger dauert, macht die Lesung ungültig. Die Tests
vergleichen Bits, Filter, Tara und Kalibrierung mit Pi-Agers Originalcode
(`tests/piager_hx711_reference.py`) an einem nachgebildeten HX711. Bewusst anders:

- Scheitert eine Lesung elfmal, meldet der Dienst einen Fehler. Pi-Ager liest dann 0,
  die Waage zeigt also minus den Nullpunkt an.
- Ist der HX711 nach einer halben Sekunde nicht bereit (nicht angeschlossen), ist das
  sofort ein Fehler. Pi-Ager liest die Bits trotzdem. Dafür hat die Datenleitung den
  internen Pull-up.
- Eine neue Lesung bei jeder Messung des Dienstes (alle 10 s) statt alle 2 s. Die 20
  Lesungen im Filter decken so gut drei Minuten ab statt 40 s.
- Das Gewicht wird mit den anderen Messwerten gespeichert (`store_interval_s`), nicht in
  Pi-Agers eigenem Takt (`saving_period`).

### Zielgewicht und wann es erreicht ist (ab 0.19.0)

Zu jeder Waage lässt sich ein Zielgewicht eingeben, in Gramm oder als Verlust in Prozent.
Daraus und aus dem Gewichtsverlauf rechnet ReifeOS vor, wann es voraussichtlich erreicht ist
([`weight_goals.py`](src/reifeos/weight_goals.py)).

- **Rechenweg:** Das Wasser muss von innen nach außen, und der Weg wird mit der Zeit länger. Der
  Verlust wächst deshalb mit der Wurzel der Zeit, nicht mit der Zeit selbst (Diffusion). Die
  Vorhersage legt eine Gerade über die Wurzel der Hängezeit durch die letzten drei Tage und
  sieht nach, wo sie das Ziel trifft.
- **Wie genau:** Geprüft an den vier Stücken, die eine Pi-Ager-Datenbank gewogen hat (240 g bis
  5,3 kg, 14 bis 39 % Verlust). An jedem halben Tag wurde nach jedem späteren Gewicht gefragt.
  In der Mitte lag das Datum um 14 % der noch verbleibenden Zeit daneben, in vier von fünf
  Fällen um höchstens 30 %. Eine Gerade über die Zeit selbst lag um 33 % daneben und war fast
  immer zu früh. Die Spanne „Wahrscheinlich zwischen …“ reicht von 80 bis 140 % der
  verbleibenden Zeit, darin lagen vier von fünf der echten Daten.
- **Die ersten zwei Tage** gibt es kein Datum: Am Anfang trocknet vor allem die Oberfläche. Der
  erste Tag zählt nie mit.
- **Weiter als ein Jahr** voraus nennt ReifeOS kein Datum, ebenso wenn das Gewicht nicht sinkt.
- **Seit wann das Stück hängt,** findet ReifeOS im Gewichtsverlauf. Ein Wert je Stunde (der
  Median) genügt; Zeiten mit leerer Waage (unter 20 g) zählen nicht, kurz abnehmen stört also
  nicht. Ändert sich das Gewicht schneller, als Trocknen erklären kann, hängt ein anderes Stück
  dort. Dann verlangt ReifeOS ein neues Zielgewicht, statt falsch weiterzurechnen.
- **Aufwand:** Gerechnet wird nur, wenn eine Oberfläche danach fragt, höchstens alle zehn
  Minuten. Gelesen wird in Stücken von sieben Tagen, damit andere Abfragen dazwischenkommen.
  Gespeichert ist nur das Ziel (Einstellung `weight_goals`), nie die Vorhersage.
- **Nachricht** (ab 0.20.0): Ist ein Ziel erreicht, gibt es einmal das Ereignis
  `weight_goal_reached`, auch über einen Neustart hinweg (`weight_goals_told` merkt sich, wofür es
  schon kam). Der Dienst sieht alle zehn Minuten nach und rechnet nur, wenn in den letzten sechs
  Stunden ein Gewicht bis zum Ziel herunter war. Das Gewicht der laufenden Stunde zählt erst,
  wenn die nächste es bestätigt. War das Ziel beim Eingeben schon erreicht, kommt keine
  Nachricht. Beim Update schaltet die Migration 0010 sie für alle Kanäle ein, die schon ein
  anderes Ereignis melden.

## Überwachung, Schalter und Summer

Seit Schritt 2.7 wacht der Dienst über den Schrank, wie Pi-Ager. Jede Meldung landet als
Ereignis in der Datenbank (Tabelle `events`, die letzten zeigt `reifeos events`) und im
Log (`journalctl -u reifeos | grep -E "Event|Ereignis"`); Benachrichtigungen per Mail, Pushover oder
Telegram kommen später dazu.

- **Grenzwerte:** Liegt das Mittel der Temperatur (Pi-Ager: die letzten 40 Minuten, eine
  Messung pro Minute) unter `temperature_low` oder über `temperature_high`, meldet der
  Dienst den Alarm `temperature_low` oder `temperature_high`. Wieder gemeldet wird erst,
  wenn die Temperatur zwischendurch um `temperature_hysteresis` zurück war.
- **Befeuchter:** Mit `humidifier_check` meldet er die Warnung `humidifier_failure`, wenn
  das Mittel der Feuchte `humidifier_check_delay_min` Minuten lang mehr als
  `humidifier_check_tolerance` Prozent unter dem Sollwert bleibt, und danach in diesem
  Abstand wieder. In Betriebsart 0 (Kühlen, ohne Befeuchter) ruht die Prüfung.
- **USV und Netzwächter:** Ein Signal der USV an GPIO 11 (Pin 23) meldet einen schwachen
  Akku (`ups_battery_low`, nach drei gleichen Lesungen, wie Pi-Ager), ein Netzwächter an
  GPIO 26 (Pin 37) den Stromausfall (`power_failed`), beide auch das Ende
  (`ups_battery_ok`, `power_restored`). Mit `shutdown_on_battery_low` fährt der Pi bei
  schwachem Akku nach 3 Sekunden herunter.
- **Schalter:** Ein Schalter an GPIO 22 (Pin 15), meist ein Türkontakt, schaltet das Licht
  ein und das UV-Licht aus: `light` und `uv` sagen, ob das gilt, solange er `open` oder
  `closed` ist (`none`: gar nicht). Was die Regelung für Licht und UV-Licht will, gilt
  sonst weiter. Jeder Wechsel ist ein Ereignis (`switch_closed`, `switch_opened`).
- **Summer:** Ein Piezo an GPIO 13 (Pin 33) spielt bei den Ereignissen, die unter
  `buzzer.events` stehen, eine Tonfolge (Pi-Ager: `short` und `long`).

Alle Eingänge sind aktiv bei 0 V, wie bei Pi-Ager: Schalter geschlossen, Akku schwach und
Strom weg heißen, der Eingang liegt an Masse. Die Einstellungen stehen unter
`monitoring`, `switch` und `buzzer`, der Import übernimmt sie aus Pi-Ager. Fehlen sie,
gelten die Werte eines neuen Pi-Ager: Grenzwerte 0 °C und 35 °C, keine
Befeuchterprüfung, kein Herunterfahren, der Schalter schaltet nichts, der Summer bleibt
still.

```sh
sudo -u reifeos reifeos climate                  # zeigt auch Überwachung, Schalter, Summer
sudo -u reifeos reifeos events [--limit 50]      # die letzten Ereignisse
sudo -u reifeos reifeos settings set monitoring '{"temperature_high": 20}'
reifeos inputs [--watch]                         # Schalter, USV, Netzwächter ablesen
reifeos buzzer [short]                           # eine Tonfolge spielen
sudo -u reifeos reifeos simulate switch closed   # im Simulator: Schalter zu
```

`inputs` und `buzzer` lesen und schalten die GPIOs direkt, zum Verdrahten; läuft der
Dienst mit echter Hardware, vorher `sudo systemctl stop reifeos`. Mit dem Simulator
schaltet `reifeos simulate` Schalter (`switch open|closed`), USV-Akku
(`battery ok|low`), Stromversorgung (`power ok|failed`), einen Befeuchter ohne Wirkung
(`humidifier ok|broken`) und den Kompressor (`compressor config|ok|no_start|no_stop`)
um, während der Dienst läuft; `reset` stellt alles zurück. So lässt sich jeder Alarm ohne
die Teile auslösen. Der Simulator übernimmt es in unter einer Sekunde, ganz ohne
Neustart (Datei `simulator.json` im Datenverzeichnis). Mit `gpio_relays = true` summt
auch der echte Summer mit.

Herunterfahren darf der Dienst als Benutzer `reifeos` nicht selbst. Er legt dafür die
Datei `/run/reifeos/poweroff` an, und die systemd-Einheit
[`reifeos-poweroff.path`](deploy/reifeos-poweroff.path) fährt den Pi herunter. Im
Simulator steht stattdessen nur ein Hinweis im Log.

Die Tests vergleichen Grenzwerte, Mittelwerte, Befeuchterprüfung, USV, Netzwächter und
Schalter mit Pi-Agers Originalcode, der dafür unverändert in
`tests/piager_monitoring_reference.py` liegt, und lösen im simulierten Schrank jeden
Alarm einmal aus. Bewusst anders als bei Pi-Ager:

- Schalter, USV und Netzwächter werden auch gelesen, wenn der Klimasensor ausfällt. Bei
  Pi-Ager läuft die ganze Überwachung nur nach einer gültigen Messung; ohne Sensor
  merkt er weder Stromausfall noch schwachen Akku.
- Der Summer spielt in einer eigenen Aufgabe. Bei Pi-Ager wartet die Hauptschleife, bis
  eine Tonfolge zu Ende ist (die lange dauert 24 Sekunden), und regelt so lange nicht.
- Die Eingänge haben den internen Pull-up-Widerstand des Pi. Ein offener Eingang heißt
  damit Schalter offen, Akku gut, Strom da. Pi-Ager setzt keinen, ein nicht
  angeschlossener Eingang kann dort zufällig schalten.
- Im sicheren Zustand bleiben alle Relais aus, auch das Licht bei offenem Schalter.
- Herunterfahren über systemd statt mit `shutdown -h now` als root.

## Display, Start/Stopp und Licht-Taste

Seit Schritt 2.10 spricht der Dienst mit Pi-Agers Nextion-Touch-Display. Was es zeigt,
hängt von der Firmware im Display ab: Mit Pi-Agers Firmware sind es dieselben Seiten und
Tasten wie bei Pi-Ager (dieser Abschnitt), mit der von ReifeOS die eigenen Seiten (nächster
Abschnitt). Es hängt an der UART des Pi
(`display_port`, Standard `/dev/serial0`: GPIO 14 an RX des Displays, GPIO 15 an TX) und
braucht 5 V. Eingeschaltet wird es mit `display = true` unter `[hardware]`. Der Dienst
sucht es zuerst mit `display_baudrate` (Standard 9600), dann wie Pi-Ager auf allen
anderen Geschwindigkeiten. Fehlt es beim Start, versucht er es jede Minute wieder.

Mit Pi-Agers Firmware zeigt das Display wie bei Pi-Ager die Mittelwerte von Temperatur und Feuchte (Pi-Agers
`temperature_avg`, 40 Minuten), Sollwerte, Betriebsart, Relais, den zweiten Sensor,
Fleischfühler, Waagen, Modell, Version, WLAN und IP-Adresse, alle 3 Sekunden neu. Nach
60 Sekunden ohne Berührung schläft es. Die Tasten:

- **Licht:** Licht für 10 Minuten an, ein zweiter Druck macht es früher aus. Das gilt
  auch bei angehaltener Regelung; der Schalter wirkt weiter, im sicheren Zustand bleibt
  alles aus.
- **Start/Stopp** (Seite mit den Sollwerten): hält die Regelung an oder startet sie.
  Angehalten bleiben die Relais aus, ein laufendes Reifeprogramm hält mit an. Licht-Taste
  und Schalter wirken weiter, Schalter, USV und Netzwächter werden weiter überwacht. Das
  steht in der Datenbank und gilt auch nach einem Neustart. Beim Start beginnt die
  Regelung neu wie beim Start des Dienstes, mit der Einschaltverzögerung des Kompressors.
- **Speichern** (Seite mit den Sollwerten): Temperatur (-11 bis 70 °C), Feuchte (0 bis
  95 %) und Betriebsart (0 bis 4) gelten sofort, werden gespeichert und stehen als
  Ereignis `settings_changed` mit alten und neuen Werten im Protokoll. Während ein
  Reifeprogramm läuft, geht das nicht, wie bei Pi-Ager.
- **Aussehen:** wechselt zwischen Kühlschrank und Steak.

```sh
reifeos display [--watch]                      # Display suchen, Modell und Seite zeigen, Tasten verfolgen
sudo -u reifeos reifeos control [start|stop]   # Regelung anzeigen, anhalten, starten
```

`reifeos display` braucht den Anschluss für sich: läuft der Dienst mit Display, vorher
`sudo systemctl stop reifeos`, sonst meldet der Befehl "belegt". Der Benutzer braucht die
Gruppe `dialout` (der Benutzer `pi` hat sie). `reifeos control` wirkt wie die Taste; der
laufende Dienst übernimmt es innerhalb von 10 Sekunden. Mit `[simulator] real_display =
true` zeigt das echte Display den simulierten Schrank, zum Ausprobieren ohne Sensoren.

Protokoll, Seiten und Tasten sind aus Pi-Agers `pi_ager_nextion/` und
`pi_ager_cl_nextion.py` übernommen. Die Tests vergleichen beide mit Pi-Agers
Originalcode (`tests/piager_nextion_reference.py`): das Protokoll an einem
nachgebildeten Display, die Seiten Taste für Taste und mit zufälligen Folgen von
Berührungen. Bewusst anders als bei Pi-Ager:

- Fehlt ein Wert (Sensor ausgefallen, nicht eingebaut), steht `--.-` da. Pi-Agers
  Display-Thread bleibt dann stehen.
- Die Feuchte lässt sich bis 95 % einstellen wie in den Einstellungen, nicht bis 99 %.
- Berührungen warten in einer Schlange, statt dass die neueste die vorige ersetzt, und
  eine Taste, die scheitert, beendet nicht die Bearbeitung aller weiteren.
- Die Info-Seite zeigt das Modell, das das Display selbst meldet, nicht den
  eingestellten Typ.
- WLAN-Name und IP-Adresse werden alle 15 Sekunden gelesen statt alle 3; fehlt
  `iwgetid`, kommt der WLAN-Name von `iw`.
- Ohne Display beim Start sucht der Dienst es jede Minute wieder; Pi-Ager erst beim
  nächsten Start.
- Eine falsche Antwort auf `connect` gilt als keine Antwort, ein Display, das auf
  `get sleep` nicht antwortet, als nicht verbunden (Pi-Ager verbindet sich dann immer
  wieder neu), und ein belegter Anschluss oder fehlende Rechte beenden die Suche sofort.
- Späte Antworten beim Verbinden: Kommt auf `connect` zuerst eine falsche Antwort, wartet
  der Dienst noch auf `comok`, statt gleich die zweite Form von `connect` zu schicken, und
  ging das Verbinden nicht glatt, lässt er Antworten, die noch unterwegs sind, erst
  ankommen. Lehnt das Display `bkcmd=3` ab, kommt ein zweiter Versuch, danach gilt es als
  nicht verbunden. Pi-Ager bricht in beiden Fällen ab. Das Display am Schrank antwortet
  nach dem Aufwecken so spät, dass jede Antwort einen Befehl zu spät kam und `bkcmd=3`
  die Antwort auf das zweite `connect` bekam (0x1A, 23.12.2026).
- Scheitert das Verbinden, ist der Anschluss danach wieder frei, und der Dienst versucht es
  nach jedem Fehler des Displays jede Minute wieder.
- Angehalten misst und speichert der Dienst weiter, und die Mittelwerte laufen mit;
  Pi-Ager misst angehalten gar nicht. Das Display zeigt dann wie bei Pi-Ager `--.-` für
  Temperatur und Feuchte.

### Eigene Seiten von ReifeOS

Ein Nextion-Display führt nur aus, was in seiner Firmware (`.tft`) steht, und das Programm,
das solche Dateien baut, gibt es nur für Windows. ReifeOS kommt ohne aus: Es nimmt Pi-Agers
`pi-ager.tft`, tauscht darin zwei große, unbenutzte Bilder gegen fünf eigene mit allen
Buchstaben, Symbolen und Tasten (`display_data/`), dazu das Startbild, und rechnet
die Prüfsummen neu (`display_firmware.py`, das Format steht dort). Alles andere bleibt, auch
Pi-Agers Seiten: Das Display geht mit dieser Datei weiter an einem Pi-Ager. Das klappt für
die Modelle mit K (Enhanced) und T (Basic) im Namen; bei F (Discovery) sind die Bilder
gepackt, da bleibt es bei Pi-Agers Seiten.

Auf dem Display ist dann nur eine leere Seite zu sehen, und den Rest macht der Dienst:

- Er zeichnet mit zwei Befehlen, `fill` (Rechteck) und `xpic` (Stück aus einem Bild), und
  schickt nur, was sich geändert hat (`display_canvas.py`). Das Aussehen steckt damit in
  ReifeOS und ändert sich mit einem Update, ohne neue Firmware.
- Er bekommt gemeldet, wo jemand hintippt (`sendxy`), und entscheidet, was das heißt
  (`display_pages.py`).
- Er schaltet das Display dunkel (`dim`). Die erste Berührung macht es nur wieder hell.
- Er stellt auf 115200 Baud, dieselbe Geschwindigkeit wie beim Aufspielen. Eine Seite
  braucht etwa 100 Befehle.

In der Oberfläche heißen die beiden „ReifeOS“ und „Classic Pi-Ager“. Welche im Display
steckt, erkennt der Dienst an einem Text darin (`values.theme.txt`). Passt die Version der
Bilder nicht zum Dienst, zeigt er Pi-Agers Seiten und die Oberfläche bittet, neu
aufzuspielen.

| Seite | Inhalt |
| --- | --- |
| Start | Temperatur und Feuchte groß, Sollwerte, Relais, Programm mit Tag und Fortschritt; angehalten steht das statt des Programms da |
| Werte | Waagen, Kerntemperaturen, Raum, absolute Feuchte; mehr als fünf Zeilen auf weiteren Schirmen |
| Regelung | Sollwerte und Betriebsart mit „Speichern“ (nicht, solange ein Programm läuft), Anhalten mit Rückfrage und Starten |
| Mehr | Adresse der Oberfläche mit QR-Code, WLAN, Version, wann es dunkel wird |

Die Licht-Taste ist überall und wirkt wie bei Pi-Ager. Ein Problem (Klimasensor antwortet
nicht, zu warm, zu kalt, Stromausfall) deckt die Seite rot zu und macht das Display hell, bis
es bestätigt oder vorbei ist; danach bleibt es als rote Zeile auf der Startseite.

Das Display ist entweder ganz hell oder dunkel, eine Helligkeit zum Einstellen gibt es nicht:
Mit `dim=75` meldete das NX3224K028 im Schrank nur noch Berührungen am rechten Rand, mit
`dim=100` alle (23.12.2026). Damit ließ sich das Display selbst nicht wieder hell stellen.

Die Tests zeichnen alle Seiten auf einem nachgebildeten Display (`tests/nextion_screen.py`)
und prüfen, dass nach jeder Änderung genau das zu sehen ist, was ein Neuzeichnen ergäbe. Die
Umwandlung prüfen sie mit einer nachgebildeten Datei und mit Pi-Agers echten für NX3224K024,
K028, T024 und T028 (`tests/test_piager_files.py`): Die nachgerechneten Prüfsummen stimmen.

## Webcam

Seit Schritt 3.6 nimmt der Dienst Standbilder mit einer USB-Webcam auf, wie Pi-Agers
Webcam-Seite. Pi-Ager ruft dafür per sudo `fswebcam --fps 30 -r 640x480 -S 20` auf, ein
mitgeliefertes 32-Bit-Programm, und legt das Bild unter `/var/www/images/webcam/` ab.
ReifeOS spricht die Webcam selbst über die Kamera-Schnittstelle von Linux (V4L2) an, ohne
weiteres Programm und ohne Bild auf der Karte: Bei jeder Anfrage öffnet es die Webcam,
stellt wie fswebcam 30 Bilder pro Sekunde ein (im Dunkeln wird sie von selbst langsamer),
lässt sie wie Pi-Ager 20 Bilder lang Licht und Farbe einstellen (höchstens 5 Sekunden),
nimmt das nächste und schließt sie wieder, nachdem es ihr den Bildspeicher zurückgegeben
hat. Auf ein Bild wartet es wie fswebcam höchstens 10 Sekunden. Ist die Webcam gerade belegt,
fragt es 5 Sekunden lang alle halbe Sekunde wieder: Am Schrank meldete ein zweites Bild gleich
nach dem ersten „belegt“, kurz danach ging es wieder. Das Bild kommt als JPEG direkt von der Webcam
(MJPEG, das können fast alle USB-Webcams), der Pi muss nichts umrechnen. Fehlen darin die
Huffman-Tabellen, wie bei vielen Webcams, setzt ReifeOS die Standardtabellen ein, damit
jedes Programm das Bild zeigt. Fragen mehrere Browser gleichzeitig, bekommen alle dasselbe
Bild.

```toml
[hardware]
camera = true
# camera_device = "/dev/video0"   # ohne: die erste Webcam mit JPEG-Bildern
# camera_width = 640              # Größe wie bei Pi-Ager, die Webcam nimmt die nächste, die sie kann
# camera_height = 480
```

Ohne `camera_device` nimmt der Dienst das erste Videogerät, das JPEG liefert; die eigenen
Videogeräte des Pi (Codec, ISP, Kameraanschluss) tun das nicht. Die Geräte danach öffnet er
gar nicht erst. Bei mehreren Webcams hilft
ein fester Name aus `/dev/v4l/by-id/`. Der Dienst braucht die Gruppe `video` (macht
`install.sh`).

```sh
reifeos camera --list      # Videogeräte mit ihren Bildformaten
reifeos camera bild.jpg    # ein Bild mit den Werten aus [hardware] aufnehmen und speichern
```

`reifeos camera` geht auch, während der Dienst läuft. Trifft es den Augenblick, in dem er
ein Bild für den Browser aufnimmt, wartet es bis zu 5 Sekunden, danach meldet es "wird
gerade von einem anderen Programm benutzt". Mit
`[simulator] real_camera = true` kommen die Bilder im Simulator von der echten Webcam,
sonst zeigt er ein festes Bild. Eine Kamera am Kameraanschluss des Pi (Flachbandkabel)
geht so nicht, Pi-Ager unterstützt sie ebenfalls nicht.

### Timelapse

Seit 0.5.0 nimmt der Dienst auf Wunsch in festen Abständen ein Bild auf, damit daraus ein
Video der Reifung wird (`timelapse.py`):

- **Aufnahme:** Eine zur gleichen Zeit. Läuft beim Start ein Reifeprogramm, gehört sie dazu
  und endet mit ihm, sonst läuft sie, bis sie jemand beendet. Mit der Einstellung
  `with_program` beginnt sie bei jedem Programm von selbst; wer sie dann von Hand beendet, hat
  für diesen Lauf Ruhe.
- **Abstand:** `interval_min`, 1 bis 1440 Minuten (Standard 60), gezählt vom Start an. Das
  erste Bild kommt sofort. Nach einem Neustart geht es im selben Takt weiter.
- **Licht:** Zwei Sekunden vor dem Bild geht das Licht an und danach wieder so, wie es
  Zeitsteuerung, Licht-Taste und Schalter wollen: War es an, bleibt es an. Im Verlauf der
  Schaltungen steht als Grund `timelapse`. Jedes Bild kostet zwei Schaltungen des
  Lichtrelais, darum warnt die Oberfläche unter 15 Minuten. Im sicheren Zustand gibt es kein
  Licht und kein Bild.
- **Regelung:** Sie läuft weiter, während die Webcam arbeitet. Die Webcam liefert fertige
  JPEG-Bilder, der Pi rechnet nichts um.
- **Fehler:** Kommt kein Bild, versucht es der Dienst noch zweimal im Abstand von einer Minute
  und wartet dann auf den nächsten Zeitpunkt. Beim ersten Mal gibt es das Ereignis
  `timelapse_failed`, das sich als Nachricht verschicken lässt. Sind auf der Karte weniger als
  1 GB frei, pausiert die Aufnahme, damit Datenbank und Backup Platz haben.
- **Ablage:** `timelapse/<Nummer>/<Bild>.jpg` im Datenordner, was darüber bekannt ist, in der
  Datenbank. 28 Tage mit einem Bild pro Stunde sind 672 Bilder, bei 50 kB je Bild 34 MB. Im
  Backup der Daten sind die Bilder nicht.
- **Video:** Das macht der Browser (siehe [frontend/README.md](../frontend/README.md)), der Pi
  gibt nur die Bilder her.

## API und Login

Seit Schritt 3.1 hat der Dienst eine Web-Schnittstelle: FastAPI, ausgeliefert von uvicorn
im selben Prozess wie Messen und Regeln. Auf ihr bauen die Oberfläche (Phase 4) und alles
andere auf, was von außen auf den Schrank zugreift. Alle Endpunkte stehen mit Beschreibung
auf der Seite `http://reifeos-test.local:8080/api/docs`, maschinenlesbar unter
`/api/openapi.json`. Die Seite lädt ihre Skripte von cdn.jsdelivr.net, der Browser braucht
dafür Internet.

| Endpunkt | ohne Login | Aufgabe |
| --- | --- | --- |
| `GET /api/auth` | ja | ist ein Passwort gesetzt, braucht die Anmeldung einen Namen, wer ist in diesem Browser angemeldet und mit welcher Rolle? |
| `POST /api/auth/setup` | ja | Passwort beim ersten Start setzen (Benutzer „admin“) und anmelden; danach 409 |
| `POST /api/auth/login` | ja | anmelden mit `password` und, ab dem zweiten Benutzer, `name`; setzt das Sitzungs-Cookie |
| `POST /api/auth/logout` | nein | abmelden |
| `PUT /api/auth/password` | nein | eigenes Passwort ändern, meldet die eigenen anderen Browser ab |
| `GET /api/users` | nein | alle Benutzer mit Rolle und letzter Anmeldung (nur Admin, wie die drei folgenden) |
| `POST /api/users` | nein | Benutzer anlegen: `name`, `role` (`viewer`, `user`, `admin`), `password` |
| `PATCH /api/users/{user_id}` | nein | Name, Rolle oder Passwort ändern |
| `DELETE /api/users/{user_id}` | nein | Benutzer löschen |
| `GET /api/system` | nein | Version, Hardware, Start des Dienstes |
| `GET /api/system/hardware` | nein | Abschnitt `[hardware]` der Konfiguration (mit Standardwerten), Pfad der Datei, Klimasensor-Typen mit Adressen |
| `PUT /api/system/hardware` | nein | Verbaute Komponenten ändern (Sensoren, Fühler, Waagen, Display, Webcam); der Systemhelfer schreibt sie und startet den Dienst neu |
| `PUT /api/system/demo` | nein | Demo-Modus ein- (`enabled: true`) oder ausschalten; der Systemhelfer schreibt es und startet den Dienst neu |
| `GET /api/system/hardware/change` | nein | Ergebnis der letzten Änderung: läuft der Dienst mit den neuen Komponenten, oder gelten die alten wieder? |

**Anmeldung:** Es gibt kein Standardpasswort. Beim ersten Start setzt man eins mit
`POST /api/auth/setup` (auf der Doku-Seite mit „Try it out“) oder auf dem Pi mit
`sudo -u reifeos reifeos password`; es braucht mindestens 8 Zeichen und gehört dem ersten
Benutzer „admin“. Solange keins gesetzt ist, meldet das Log das beim Start. Gibt es nur einen
Benutzer, reicht zum Anmelden das Passwort, ab dem zweiten braucht es auch den Namen (Groß-
und Kleinschreibung sind egal). `reifeos password` setzt das Passwort auch neu, wenn das alte
vergessen ist, und meldet den Benutzer dabei überall ab. Bei mehreren Benutzern gehört der
Name dazu: `sudo -u reifeos reifeos password Anna`.

- Der Login gibt dem Browser das Cookie `reifeos_session`: 32 Zufallsbytes, `HttpOnly`
  (kein Skript kommt daran), `SameSite=Strict` (andere Webseiten können keine Anfragen
  damit schicken), über https auch `Secure`. Es gilt `session_days` (Standard 30) Tage
  nach dem letzten Aufruf.
- Ohne gültige Sitzung antwortet jeder Endpunkt mit 401 und dem Grund „nicht
  angemeldet“, außer den dreien, mit denen man sich anmeldet. Ein Test geht dafür alle
  Endpunkte durch, auch die, die noch dazukommen
  ([`tests/test_api_auth.py`](tests/test_api_auth.py)).
- Mit gültiger Sitzung, aber ohne die nötige Rolle, gibt es 403 mit dem Grund (siehe
  [Benutzer und Rollen](#benutzer-und-rollen)).
- Einen falschen Namen und ein falsches Passwort beantwortet der Dienst gleich und gleich
  langsam: Von außen ist nicht zu erkennen, welche Benutzer es gibt.
- Nach fünf falschen Passwörtern in Folge muss die Adresse eine Minute warten (429),
  nach jedem weiteren doppelt so lange, höchstens 15 Minuten. Das gilt auch für das
  bisherige Passwort beim Ändern. Eine richtige Anmeldung löscht nur die Fehlversuche
  desselben Benutzers. Jede Sperre ist ein Ereignis `login_blocked`.
- Gespeichert wird nur der Argon2id-Hash des Passworts (19 MiB, zwei Durchläufe) und von
  jeder Sitzung nur der SHA-256 ihres Tokens: Eine Kopie der Datenbank lässt niemanden
  hinein. Hashes rechnet der Dienst einzeln in einem eigenen Thread, die Regelung läuft
  dabei weiter.
- Ereignisse: `password_set` (gesetzt oder geändert), `login_blocked`, `api_unavailable`
  (der Port ist belegt; der Dienst versucht es alle 30 Sekunden wieder und regelt weiter),
  `user_added`, `user_changed`, `user_removed` (mit dem Namen des Admins).

### Benutzer und Rollen

Seit 0.6.0 hat jeder Benutzer eine Rolle. Jede darf alles, was die vorige darf:

| Rolle | darf |
| --- | --- |
| Viewer (`viewer`) | zusehen: Messwerte, Verlauf, Programme, Reifeprotokolle, Ereignisse, Webcam, Timelapse; das eigene Passwort ändern |
| User (`user`) | den Schrank bedienen: anhalten und starten, Regelung und Sollwerte, Reifeprogramme, Licht, Tara, Zielgewicht, Ereignisse bestätigen, Timelapse aufnehmen und löschen |
| Admin (`admin`) | alles, auch Hardware, Waagen kalibrieren, Fühlertypen und Feuchte-Korrektur, Schalter, Summer, Benachrichtigungen, System, Backup, Protokoll und Benutzer |

- Welcher Endpunkt welche Rolle braucht, steht an einer Stelle:
  [`api/permissions.py`](src/reifeos/api/permissions.py). Der Dienst prüft das vor jedem Aufruf,
  nicht nur die Oberfläche. Was dort nicht steht, darf nur ein Admin; ein neuer Endpunkt ist also
  nie aus Versehen offen. Ein Test ruft jeden Endpunkt mit jeder Rolle auf
  ([`tests/test_api_users.py`](tests/test_api_users.py)).
- `PATCH /api/settings` darf ein User, aber nicht die Abschnitte `mithermometer`, `switch`,
  `buzzer`, `notifications` und `system`.
- Eine neue Rolle gilt sofort. Ein neues Passwort von einem Admin und das Löschen melden den
  Benutzer sofort überall ab, auch in offenen Live-Verbindungen.
- Niemand sperrt alle aus: Die eigene Rolle und das eigene Konto kann nur ein anderer Admin
  ändern oder löschen, und der letzte Admin bleibt Admin.
- Beim Update wird aus dem bisherigen Passwort der Benutzer „admin“. Angemeldete Browser bleiben
  angemeldet.
- Höchstens 50 Benutzer mit je 20 angemeldeten Browsern, Namen bis 32 Zeichen.
- Das Display am Schrank kennt keine Benutzer. Wer davor steht, bedient es wie bisher.

### Betrieb und Einstellungen (Schritt 3.2)

| Endpunkt | Aufgabe |
| --- | --- |
| `GET /api/status` | Messwerte (aktuell und die Mittel wie am Display), Sollwerte, Relais, Störungen, Eingänge, laufendes Programm |
| `PUT /api/control` | Regelung starten oder anhalten (`{"running": false}`), wie am Display |
| `PUT /api/control/light` | Licht von Hand ein oder der Zeitsteuerung zurückgeben |
| `GET /api/settings` | alle Einstellungen, wie sie gelten, mit Herkunft und Problemen |
| `PATCH /api/settings` | Einstellungen ändern, mehrere auf einmal |
| `GET`, `POST /api/programs` | Reifeprogramme auflisten, anlegen |
| `GET`, `PUT`, `DELETE /api/programs/{id}` | ein Programm lesen, ändern, löschen |
| `GET`, `POST`, `DELETE /api/program-run` | laufendes (oder letztes) Programm mit Phase und Restzeit, starten, anhalten |
| `GET /api/program-runs` | alle Läufe, der neueste zuerst, seitenweise (`before`) |
| `GET /api/program-runs/{id}/report` | Reifeprotokoll des Laufs als PDF, mit `switchings=true` samt jeder einzelnen Schaltung (0.3.0), mit `lang=en` auf Englisch (0.16.0) |
| `GET /api/calibrations` | Feuchte-Korrekturen, Fühlertypen, Waagen |
| `GET /api/calibrations/probe-types` | die Fühlertypen wie Pi-Ager |
| `PUT /api/calibrations/humidity/{sensor}` | Feuchte von `climate` oder `climate_external` korrigieren |
| `PUT /api/calibrations/probes/{kanal}` | Fühlertyp eines Kanals |
| `PUT /api/calibrations/scales/{n}` | Referenzwert und Nullpunkt einer Waage eintragen |
| `POST /api/calibrations/scales/{n}/tare` | Waage tarieren |
| `POST /api/calibrations/scales/{n}/calibrate` | Waage mit bekanntem Gewicht kalibrieren (nach der Tara mit leerer Waage) |
| `GET /api/weight-goals` | die Zielgewichte der Waagen, wann sie voraussichtlich erreicht sind, und die Kurve dorthin (0.19.0) |
| `GET /api/weight-goals/{n}/start` | seit wann das Stück an der Waage hängt und was es da wog |
| `PUT`, `DELETE /api/weight-goals/{n}` | Zielgewicht einer Waage setzen, entfernen |
| `GET /api/history/measurements` | Messwerte für Diagramme, höchstens `points` Werte je Reihe |
| `GET /api/history/relays` | je Relais der Anteil eingeschaltet, ebenso ausgedünnt |
| `GET /api/events` | Ereignisse, die neuesten zuerst, seitenweise (`before`), `open=true` nur ungesehene; `message` auf Deutsch, `message_en` auf Englisch |
| `POST /api/events/{id}/acknowledge`, `POST /api/events/acknowledge` | eins oder alle als gesehen markieren |
| `GET /api/events/export` | alle Ereignisse als CSV-Datei, die neuesten zuerst (Schritt 4.7), mit `lang=en` auf Englisch |

- **Einstellungen ändern:** `PATCH /api/settings` nimmt je Einstellung ein Objekt, das in
  die gespeicherte gemischt wird (JSON Merge Patch): `{"climate": {"setpoint_temperature":
  14}}` ändert nur den Sollwert, `null` entfernt einen Wert (dann gilt sein Standard),
  Listen wie die Offset-Tabellen werden ganz ersetzt. Alles wird geprüft und in **einer**
  Transaktion gespeichert, sonst nichts: Ein ungültiger Wert gibt 422 mit dem Grund
  (`timers.light.mode: ...`), ein Fehler der Datenbank 500, und in beiden Fällen ist nichts
  geändert, auch nicht im laufenden Dienst. Erst nach dem Speichern übernehmen Regelung,
  Überwachung, Schalter und Summer die Werte, ohne Neustart. Das Ereignis
  `settings_changed` nennt alte und neue Werte. Läuft ein Reifeprogramm, sagt die Antwort,
  dass sein nächster Phasenwechsel Betriebsart, Sollwerte und Lüfterzeiten wieder setzt.
  Mit `"program_phase": true` (seit Schritt 4.5) speichert der Dienst geänderte
  Betriebsart, Sollwerte und Lüfterzeiten in derselben Transaktion auch in der laufenden
  Phase des Programms und seines Laufs, so bleiben sie auch nach einem Neustart. Ohne
  laufendes Programm gibt das 422, ebenso über 60 °C (mehr nimmt eine Phase nicht).
- **Gleichzeitig:** Eine Änderung über die API und ein Phasenwechsel lesen, speichern und
  übergeben die Einstellungen nacheinander (eine Sperre), so überschreibt keiner den
  anderen. Geschrieben wird ohnehin nur über die eine schreibende Verbindung der
  Datenbank; ein Lasttest ([`tests/test_api_load.py`](tests/test_api_load.py)) lässt den
  ganzen Dienst alle 50 ms messen und speichern, während fünf Browser drei Sekunden lang
  Einstellungen und Programme speichern: Jeder Messwert und jede Änderung kommt an.
- **Kalibrierungen** gelten sofort: Feuchte-Korrekturen, Fühlertypen (am Pi, im Simulator
  nur gespeichert) und Waagen. Kalibrieren geht in zwei Schritten wie Pi-Agers Assistent:
  leere Waage tarieren, dann innerhalb von 15 Minuten das Gewicht auflegen und
  `calibrate` mit seinem Gewicht schicken. Der Nullpunkt wird dabei auf den neuen
  Referenzwert umgerechnet, das spart die zweite Tara ohne Gewicht. Ereignis:
  `calibration_changed`.
- **Verlauf:** Die Diagramm-Endpunkte geben Spalten (`ts`, `temperature`, ...), wie sie
  Diagramm-Bibliotheken nehmen. Ohne Angaben die letzten 24 Stunden in 500 Werten. Der Pi
  mittelt in der Datenbank je gleich langem Abschnitt (`bucket_s`); Abschnitte ohne
  Messung fehlen, damit eine Lücke sichtbar bleibt. Für die Relais zählt er, wie viel jedes
  Abschnitts sie an waren (0 bis 1), und liest die Schaltvorgänge dabei einzeln.
  Seit Schritt 4.4 speichert jeder Messwert auch den Sollwert (`setpoint_temperature`,
  `setpoint_humidity`) und ob der Schrank gerade abtaut (`defrosting`, 1 oder 0, im Mittel
  eines Abschnitts also der Anteil). Ältere Messungen und der Verlauf aus Pi-Ager haben
  diese Werte nicht (`null`).
- Start und Stopp über die API stehen im Ereignis als „im Browser“.
- **Ereignisse als Datei** (Schritt 4.7): `GET /api/events/export` schickt alle Ereignisse
  als `reifeos-ereignisse-JJJJ-MM-TT.csv` (UTF-8 mit BOM, damit auch Excel die Umlaute erkennt, Kopfzeile `Zeit,Schwere,Art,Meldung,Gesehen`,
  Zeiten in der Zeitzone des Pi). Die Datei entsteht beim Senden, je 500 Ereignisse auf
  einmal aus der Datenbank; der Dienst hält nie alle im Speicher. Meldungen, die mit `=`,
  `+`, `-` oder `@` beginnen, bekommen ein `'` davor, damit eine Tabellenkalkulation sie
  nicht als Formel ausführt. Start und Ende des Dienstes stehen seit 4.7 mit Text in den
  Ereignissen; ältere Einträge benennt die Oberfläche selbst. Mit `?lang=en` heißt die Datei
  `reifeos-events-JJJJ-MM-TT.csv`, Kopfzeile, Schwere und Meldungen sind englisch.

### Texte auf Englisch

Der Dienst schreibt jedes Ereignis als fertigen deutschen Satz in die Datenbank, und dabei
bleibt es. Für die englische Oberfläche übersetzt er beim Ausliefern:
`message_en` steht neben `message`, in `GET /api/events` und bei jedem neuen Ereignis über
`/api/live`. So sind auch Ereignisse aus der Zeit vor 0.14.0 auf Englisch zu lesen, und die
Sprache wechselt ohne neue Abfrage.

Seit 0.15.0 gilt das für alles, was der Dienst der Oberfläche sagt:

| Antwort | Deutsch | Englisch |
| --- | --- | --- |
| Fehler | `detail` | `detail_en` |
| ungültige Werte (422, `detail` ist eine Liste) | `msg` je Eintrag | `msg_en` je Eintrag |
| Stand und Ergebnis von WLAN, Backup, Update, Display-Firmware, Komponenten und Timelapse | `message`, `problem`, `check_error` | dasselbe mit `_en` |
| unbrauchbare Einstellungen (`GET /api/settings`) | `problems` | `problems_en` |

Bei [Benachrichtigungen](#benachrichtigungen-und-mqtt-schritt-34) und im Protokoll des Dienstes
(Journal) ist kein Browser dabei, der eine Sprache hätte. Für beide gilt seit 0.18.0 die
**Systemsprache**: `{"system": {"language": "en"}}` in `PATCH /api/settings`, ohne Angabe `de`.
Eine Änderung gilt sofort, was schon im Journal steht, bleibt. Die Migration 0009 übernimmt, was
in 0.15.0 und 0.16.0 unter `notifications.language` stand.

- Wie bei gettext ist der deutsche Text der Schlüssel. `translate_en.py` enthält zu jedem
  Ereignis (`EVENTS`, nach Art sortiert) und zu jedem anderen Text (`PHRASES`) den englischen,
  mit Platzhaltern für Namen, Zahlen und Daten. `translate.py` setzt die Werte ein und schreibt
  dabei `1,5` als `1.5` und `24.12.2026` als `Dec 24, 2026`.
- Eigene Namen (Programme, Benutzer, Dateien) und Fehlertexte, die von Python oder vom
  System kommen, bleiben, wie sie sind. Wofür es keine Übersetzung gibt, das steht auf
  Deutsch da; es fehlt nie ein Ereignis oder ein Grund. Die Kommandozeile ist immer deutsch.
- Zeilen fürs Journal stehen im Code auf Englisch, das Deutsche dazu in `logtexts.py`.
  `logsetup.py` setzt beim Schreiben die Systemsprache ein, auch für die Teile einer Zeile, die
  selbst Texte des Dienstes sind (Ereignisse, Gründe). Zeilen aus Bibliotheken (uvicorn, bleak)
  und Tracebacks bleiben englisch. `reifeos-update` und `reifeos-restore` lesen die Sprache
  aus der Datenbank, der Systemhelfer bekommt sie mit jeder Anfrage des Dienstes.
  `tests/test_logtexts.py` schlägt fehl, wenn einer Zeile das Deutsche fehlt.
- `tests/test_translate.py` liest alle Texte aus dem Code und schlägt fehl, wenn einer keine
  Übersetzung hat.

### Weitere Sprachen (0.21.0)

Weitere Sprachen lädt ein Admin als Datei hoch ([`docs/sprachdatei.md`](../docs/sprachdatei.md)),
der Code steht in `languages/`.

| Endpunkt | Aufgabe |
| --- | --- |
| `GET /api/languages` | die hochgeladenen Sprachen mit der Zahl ihrer Übersetzungen, ohne Anmeldung |
| `GET /api/languages/{code}/interface` | ihre Texte für die Oberfläche, ohne Anmeldung |
| `GET /api/languages/{code}/file?name=&missing=` | die Sprachdatei, für eine neue Sprache die leere Vorlage; `missing=true`: nur was fehlt |
| `PUT /api/languages` | eine Sprachdatei hochladen, ganz oder in Teilen, sie ist der Inhalt der Anfrage |
| `DELETE /api/languages/{code}` | eine Sprache löschen; 409, solange sie die Systemsprache ist |

- **Welche Texte es gibt**, weiß `languages/catalog.py`: Die des Dienstes stehen in
  `translate_en.py` und `report/words.py`, die der Oberfläche schreibt `npm run build` nach
  `texts.json` neben die Oberfläche. Ohne gebaute Oberfläche gibt es keine Sprachdateien (503).
- **Welche Sprache eine Seite hat**, steht im Cookie `reifeos_language`. Bei einer hochgeladenen
  steht in den Feldern mit `_en` ihr Text statt des englischen (`api/page_language.py`). So bleibt
  es bei zwei Sprachen je Antwort, und `/api/live` und Downloads wissen es auch.
- **Im Speicher** sind nur die Übersetzungen der Texte des Dienstes. Die der Oberfläche liest er
  aus der Tabelle `languages`, wenn eine Seite geöffnet wird.

### Live-Daten (Schritt 3.3)

Pi-Agers Seiten fragen den Pi mit sechs Timern alle 5 bis 10 Sekunden ab: Werte, Status,
Reifeprogramm, Uhrzeit und zwei Diagramme. Hier öffnet der Browser einen WebSocket,
`ws://reifeos-test.local:8080/api/live`, und der Dienst schickt, was sich geändert hat,
sobald es sich geändert hat. Jede Nachricht ist JSON mit `type` und `data`:

| `type` | wann | `data` |
| --- | --- | --- |
| `status` | sofort nach dem Verbinden, dann bei jeder Änderung: jede Messrunde, jedes Relais, Schalter und USV, Licht-Taste, Einstellungen, Programme, Störungen | wie `GET /api/status`; ein unveränderter Status kommt nicht noch einmal |
| `event` | jedes neue Ereignis | wie ein Eintrag von `GET /api/events` (`id` ist `null`, wenn die Datenbank es nicht speichern konnte) |
| `measurement` | jeder gespeicherte Messwert (alle `store_interval_s`) | eine Zeile des Verlaufs, um ein Diagramm aus `GET /api/history/measurements` fortzusetzen |
| `account` | sofort nach dem Verbinden, dann wenn der angemeldete Benutzer einen neuen Namen oder eine neue Rolle hat | `id`, `name` und `role`, wie `user` in `GET /api/auth` |

- Ausprobieren: angemeldet `http://reifeos-test.local:8080/api/live/view` öffnen. Die
  Seite zeigt den Status, färbt jede Änderung kurz gelb und listet die Nachrichten. Sie ist
  ein Behelf, bis die Oberfläche in Phase 4 kommt.
- **Anmeldung** wie überall mit dem Sitzungs-Cookie, das der Browser mitschickt. Ohne
  gültige Sitzung schließt der Dienst die Verbindung sofort mit Code **4401** und dem Grund
  „nicht angemeldet“ (einen WebSocket kann man nicht mit 401 ablehnen, das sähe der Browser
  nicht), ebenso später, wenn die Sitzung endet: sofort beim Abmelden, bei einem neuen
  Passwort und wenn der Benutzer gelöscht wird, sonst geprüft jede Minute. Jede Rolle darf
  zusehen, die Verbindung schickt nur, was auch ein Viewer sehen darf. Eine offene Verbindung zählt als Benutzung der Sitzung.
- **Fremde Seiten** können sich nicht verbinden: Der Browser schickt beim WebSocket immer
  `Origin` mit, und passt der nicht zur Adresse des Pi, gibt es HTTP 403. Programme ohne
  `Origin` (ein Skript) brauchen trotzdem das Cookie.
- **Niemand wartet auf einen Browser:** Ereignisse und Messwerte stehen für jeden Browser
  in einer eigenen Warteschlange (höchstens 100), vom Status nur ein Merker; den Status
  liest der Dienst erst, wenn er sendet. Wer weiter zurückfällt oder 10 Sekunden lang
  nichts abnimmt, wird mit Code **1013** getrennt und verbindet sich neu. uvicorn prüft
  alle 20 Sekunden mit einem Ping, ob der Browser noch da ist. Höchstens 20 Browser
  gleichzeitig, der nächste bekommt 1013. Beim Neustart des Dienstes kommt Code 1012.
- Der Browser schickt nichts, was er schickt, wird ignoriert (höchstens 4 kB je Nachricht).
- WebSocket über [wsproto](https://github.com/python-hyper/wsproto) (24 kB, reines Python,
  baut wie die HTTP-Seite auf h11 auf), ohne Kompression (`permessage-deflate` kostet etwa
  300 kB je Browser, im LAN bringt sie nichts). Speicher am PC: ohne Verbindung wie vorher,
  mit einer etwa 0,6 MB mehr.

### Benachrichtigungen und MQTT (Schritt 3.4)

Der Dienst meldet Ereignisse per E-Mail, Pushover, Telegram, WhatsApp und
[Browser-Push](#browser-push) und schickt alle Werte und Ereignisse an einen MQTT-Broker.

**Zugangsdaten** stehen nicht in der Datenbank (Pi-Ager: im Klartext, nur das
Mail-Passwort verschlüsselt, mit dem Schlüssel auf derselben Karte), sondern in
`/var/lib/reifeos/credentials.json`, lesbar nur für den Benutzer `reifeos` (0600). Eine
Kopie der Datenbank enthält also keine, und der Pi-Ager-Import übernimmt keine. Die Datei
wird immer ganz neu geschrieben und dann umbenannt, ein Stromausfall lässt die alte oder
die neue zurück. Eingetragen wird über die API:

| Endpunkt | wofür |
| --- | --- |
| `GET /api/notifications` | eingerichtete Kanäle; Passwort, Token und Key als `***` |
| `PUT /api/notifications/{kanal}` | Kanal einrichten oder ändern: `email`, `pushover`, `telegram`, `openwa`, `mqtt`; `***` behält das Gespeicherte |
| `DELETE /api/notifications/{kanal}` | Kanal entfernen (`webpush`: alle Geräte) |
| `POST /api/notifications/{kanal}/test` | Testnachricht, sofort und ohne Wiederholung: 204 vom Server angenommen, 409 nicht eingerichtet, 502 mit dem Grund |

- **E-Mail:** `host`, `port` (587), `security` (`ssl`, `starttls`, `none`; ohne Angabe wie
  Pi-Ager nach dem Port: 465 SSL, 587 STARTTLS), `username` und `password` (ohne: keine
  Anmeldung), `sender` (sonst der Benutzername), `recipients` (bis zu 10, je eine Mail).
- **Pushover:** `user_key`, `api_token`. Alarme kommen mit Priorität 1.
- **Telegram:** `bot_token` (von @BotFather), `chat_id` (Zahl, eine Gruppe negativ, oder
  `@kanal`).
- **WhatsApp über [OpenWA](https://github.com/rmyndharis/OpenWA)** (selbst betriebenes
  Gateway): `url` (`http://192.168.1.100:2785`), `api_key`, `session` (ID oder Name),
  `chat_id` (Nummer mit Ländervorwahl, `+49 151 123-45678`; eine Gruppen-ID mit
  `"group": true`; oder eine ganze Chat-ID mit `@`). Dieselben Werte und Regeln wie im
  ioBroker-Adapter für OpenWA.
- **MQTT:** `host`, `port` (1883), `tls`, `username`, `password`, `topic` (Anfang aller
  Topics, sonst der Hostname wie bei Pi-Ager), `interval_s` (10).

**Welche Ereignisse wohin gehen**, ist eine Einstellung wie die anderen: `notifications`
in `GET`/`PATCH /api/settings`, etwa
`{"notifications": {"events": {"power_failed": ["email", "pushover"]}}}`. Was sich melden
lässt und mit welchem Betreff, steht in `GET /api/notifications` unter `events`. Ein
neuer Pi-Ager meldet nichts; der Import übernimmt die Auswahl aus
`config_messenger_event` (nur aktive Zeilen) und `config_messenger_exception`. Pi-Ager
meldet eine Ausnahme und hält dann an; in ReifeOS gehen ein interner Fehler
(`task_crashed`), ein ausgefallener Sensor und der sichere Zustand an die Kanäle aller
aktiven Ausnahme-Zeilen.

**Die Sprache der Nachrichten** ist die [Systemsprache](#texte-auf-englisch) (`system.language`).
Sie gilt für Betreff, Text und Datum auf allen Kanälen, für die
Testnachricht und bei MQTT für `message` in `<prefix>/event`. Die Namen der Ereignisse
(`power_failed`) und die Topics bleiben, wie sie sind.

**Zustellung:** Pi-Ager schickt aus der Regelschleife und wartet auf jeden Server, ein
Fehler steht nur im Log. Hier hat jeder Kanal eine eigene Warteschlange (höchstens 20),
ein langsamer Mailserver hält weder die Regelung noch die anderen Kanäle auf. Geht eine
Nachricht nicht durch, versucht der Dienst es nach 30 Sekunden und nach 5 Minuten noch
einmal (OpenWA bekommt dabei denselben `Idempotency-Key`, damit nichts doppelt ankommt),
danach nennt das Ereignis `notification_failed` den Grund. Betreff
`ReifeOS <Hostname>: <Ereignis>`, darunter der Text und die Uhrzeit.

**MQTT** mit Pi-Agers Topics, damit vorhandene Auswertungen (ioBroker, Home Assistant)
weiter funktionieren: alle `interval_s` Sekunden `<prefix>/status/<wert>` mit Pi-Agers
Namen (`status_piager`, `temperature_avg`, `humidity_avg`, `humidity_abs_avg`,
`sensor_extern_*`, `temperature_meat1` bis `4`, `status_heater`,
`status_cooling_compressor`, `status_humidifier`, `status_exhaust_air`,
`status_circulating_air`, `status_uv`, `status_light`, `status_dehumidifier`, `scale1`,
`scale2`, `pi_switch_state`, `power_monitor_state`, `UPS_battery_state`) und
`<prefix>/status/event` mit der Art jedes Ereignisses, nicht nur der gewählten. Neu sind
`<prefix>/event` mit dem ganzen Ereignis als JSON und `<prefix>/status/online` (`1` oder
`0`, vom Broker behalten, auch als letzter Wille). Pi-Ager verbindet sich für jede Runde
neu; hier bleibt die Verbindung offen, und paho-mqtt verbindet sich selbst wieder.
Ereignisse hebt es solange auf (QoS 1, höchstens 100). Die Testnachricht geht an
`<prefix>/test` und gilt als angekommen, wenn der Broker sie bestätigt.

- Ist die Datei für andere lesbar (etwa von Hand hineinkopiert), macht der Dienst sie beim
  Start privat und schreibt das ins Log. Ist sie kaputt, läuft er ohne Benachrichtigungen
  weiter und meldet `credentials_unreadable`.
- Speicher am PC (Schritt 3.4): ohne Kanäle 58,6 MB (nach 3.3: 58,1), mit MQTT verbunden 60,8 MB
  (paho-mqtt mit eigenem Thread). Die Mail- und HTTP-Module (etwa 1 MB) lädt der Dienst
  erst, wenn eine Nachricht hinausgeht.

### Browser-Push

Seit 0.2.0 kommen Nachrichten auch direkt in den Browser, am Handy wie am Computer, selbst wenn
ReifeOS dort geschlossen ist (Web Push). Ein Konto braucht es nicht: Der Browser holt sich bei
seinem Hersteller (Apple, Google, Mozilla, Microsoft) eine Adresse und gibt sie ReifeOS, und
der Dienst schickt die Nachrichten dorthin. Der Pi braucht dafür Internet.

- **Voraussetzung ist HTTPS**, also ein [Reverse-Proxy](#über-https-mit-einem-reverse-proxy)
  vor dem Pi: Browser erlauben Push nur dort. iPhone und iPad können es ab iOS 16.4 und nur in
  der App vom Home-Bildschirm. Die Oberfläche sagt, was fehlt.
- **Verschlüsselt bis ins Gerät** (RFC 8291): Der Push-Dienst sieht, dass und wann eine
  Nachricht kommt, nicht, was darin steht. Als Absender bekommt er einen eigenen Schlüssel
  dieses ReifeOS (VAPID, RFC 8292) und als Kontakt die https-Adresse, unter der das Gerät
  ReifeOS geöffnet hat; ohne eine echte Adresse lehnt Apple ab.
- Schlüssel und Geräte stehen wie die anderen Zugangsdaten in `credentials.json`. Die
  Adressen der Geräte zeigt die API nicht, nur Name, Hersteller und Datum. Höchstens 20.
- **Zustellung** wie bei den anderen Kanälen, mit Wiederholung nur für die Geräte, die die
  Nachricht noch nicht haben. Ist ein Gerät aus, hebt der Push-Dienst sie 24 Stunden auf.
  Meldet er, dass es ein Gerät nicht mehr gibt (Erlaubnis entzogen, App gelöscht), streicht
  der Dienst es aus der Liste, und das Ereignis `push_device_gone` nennt es.

| Endpunkt | wofür |
| --- | --- |
| `POST /api/notifications/webpush/key` | öffentlicher Schlüssel für `pushManager.subscribe`; beim ersten Mal entsteht das Paar |
| `POST /api/notifications/webpush/devices` | Gerät einschalten: `name`, `origin` und was der Browser bekommen hat (`endpoint`, `p256dh`, `auth`) |
| `PUT /api/notifications/webpush/devices/{id}` | neue Adresse eines Geräts, vom Service Worker |
| `DELETE /api/notifications/webpush/devices/{id}` | Gerät ausschalten |

Der Inhalt ist JSON in der Form des „Declarative Web Push“: Safari ab iOS 18.4 und macOS 15.5
zeigt ihn selbst an, sonst tut es der Service Worker (`frontend/public/sw.js`).

Verschlüsselt wird mit [cryptography](https://cryptography.io/), in einem eigenen kurzen
Prozess je Nachricht (`notify/webpush_crypto.py`): Im Dienst geladen bliebe die Bibliothek
dauerhaft dort und kostete etwa 13 MB (am PC gemessen), ein Fünftel des ganzen Dienstes. Für
Macs mit Intel-Prozessor gibt es sie nur bis Version 48, dort nimmt uv diese.

### Systemhelfer: Netzwerk, Uhr, Neustart, Backup, Display-Firmware (Schritt 3.5)

Manches darf nur root: WLAN einrichten, die Uhr stellen, den Pi neu starten, eine
Freigabe im Netz einhängen. Pi-Ager erlaubt dafür dem Webserver per sudo ein Skript, das
seine Eingaben ungeprüft an die Shell gibt. In ReifeOS hat der Dienst weder sudo noch
Root-Rechte (seine Unit hat `NoNewPrivileges=yes`, sudo ginge also gar nicht). Diese
Aufgaben erledigt ein eigener kleiner Helfer, `reifeos-helper` (`src/reifeos/helper/`):

- Er läuft als root, startet erst bei der ersten Anfrage über den Socket
  `/run/reifeos-helper.sock` (systemd, [`deploy/reifeos-helper.socket`](deploy/reifeos-helper.socket))
  und beendet sich nach 60 s ohne Anfrage. Öffnen dürfen den Socket nur root und die
  Gruppe `reifeos`; der Helfer prüft zusätzlich, wer fragt.
- Er kennt nur feste Aktionen und prüft jede Eingabe selbst (WLAN-Name, Passwort, Land,
  Zeitzone, Freigabe, Mount-Optionen aus einer festen Liste). Programme startet er ohne
  Shell; Passwörter stehen nie auf einer Befehlszeile, sondern in den Profilen von
  NetworkManager (nur für root lesbar) oder gehen direkt an den Kernel (SMB). Dateien bekommt er als offenen Dateideskriptor,
  nie als Pfad.
- Immer nur eine Änderung zugleich. Was die Verbindung kappt (WLAN wechseln, Hotspot,
  Neustart), beantwortet er zuerst und tut es dann.
- [`deploy/reifeos-helper.service`](deploy/reifeos-helper.service) gibt ihm nur die
  Fähigkeiten, die er braucht (einhängen, WLAN-Land, Port unter 1024 für NFS), das
  Dateisystem nur lesend außer den NetworkManager-Profilen und dem, was `raspi-config`
  für das WLAN-Land schreibt. Die Freigabe ist nur für ihn eingehängt.

Ohne Helfer (am PC mit dem Simulator) antworten die Endpunkte mit 503. Fehler des Systems
kommen als 502 mit dem Grund, ungültige Eingaben als 422, „geht gerade nicht“ als 409.

| Endpunkt | wofür |
| --- | --- |
| `GET /api/system/network` | WLAN, Hotspot, Ethernet, gespeicherte WLANs, WLAN-Land, letzter Wechsel |
| `POST /api/system/network/scan` | WLANs in der Nähe (nicht, während der Hotspot läuft) |
| `PUT /api/system/network/wifi` | mit einem WLAN verbinden: `ssid`, `password`, `country` (`DE`), `hidden` |
| `DELETE /api/system/network/wifi/{name}` | gespeichertes WLAN vergessen |
| `PUT /api/system/network/hotspot` | Name und Passwort des Hotspots |
| `POST /api/system/network/hotspot/start`, `.../stop` | Hotspot ein und aus |
| `GET`, `PUT /api/system/time` | Uhrzeit (Unix-Sekunden), nur ohne Zeit aus dem Internet |
| `GET /api/system/time/zones`, `PUT /api/system/time/zone` | Zeitzone |
| `POST /api/system/reboot`, `POST /api/system/poweroff` | Neustart, Herunterfahren (nach 2 s) |
| `GET`, `PUT`, `POST /api/system/backup` | Backup einrichten, Stand, jetzt sichern |
| `POST /api/system/backup/check` | Verbindung zur Freigabe prüfen, ohne zu sichern |
| `GET /api/system/restore` | Backup einspielen: was bereitliegt, wie weit es ist, wie das letzte Mal ausging |
| `GET /api/system/restore/files` | die Backups auf der Freigabe, das neueste zuerst |
| `POST /api/system/restore/fetch` | eines davon holen und prüfen: `name`, `bytes` aus der Liste |
| `PUT /api/system/restore/upload?name=...` | eine Datei aus dem Browser prüfen, sie ist der Inhalt der Anfrage |
| `DELETE /api/system/restore` | das geprüfte Backup verwerfen |
| `POST /api/system/restore` | das geprüfte Backup einspielen: `config` (auch die Konfiguration übernehmen) |
| `PUT /api/system/hardware`, `GET .../hardware/change` | Verbaute Komponenten in `/etc/reifeos/reifeos.toml` (Schritt 4.6) |
| `GET`, `PUT /api/display/firmware` | Display-Firmware aufspielen, Fortschritt |
| `GET /api/system/log` | die letzten Zeilen aus dem Journal des Dienstes oder des Helfers (Schritt 4.7) |

**WLAN wechseln** antwortet sofort mit 202, denn die Verbindung, über die die Antwort
käme, ist danach vielleicht weg. Eine Sekunde später schaltet NetworkManager um und wartet
bis 45 s. Klappt es nicht (falsches Passwort, nicht in Reichweite), stellt der Helfer das
alte Profil wieder her und verbindet sich wie vorher. Das Ergebnis steht danach unter
`last_change` in `GET /api/system/network`.

**Hotspot:** Der Pi macht ein eigenes WLAN auf (WPA2, Kanal 6) und ist darin unter
`10.42.0.1` zu erreichen, etwa um ihn ohne Heimnetz einzurichten. Pi-Ager betreibt dafür ein
zweites, virtuelles WLAN-Gerät neben dem normalen, mit Wachhund-Skripten, weil das
wackelig läuft. Hier verlässt der Pi für den Hotspot sein WLAN (`stop` oder ein Neustart
bringen es zurück). Dass er den Hotspot von selbst öffnet, wenn kein WLAN erreichbar ist,
und eine Anmeldeseite darin kommen mit der Inbetriebnahme (Phase 5).

**Uhr:** Der Pi hat keine Uhr mit Batterie. Ohne Internet kann der Browser seine Zeit
schicken (`{"time": 1766400000}`); solange die Uhr über das Internet gestellt wird, lehnt
der Helfer das ab (409).

**Backup** (entschieden am 22.12.2026: nur die Daten, im laufenden Betrieb): eine Datei
`<Name>_JJJJ-MM-TT-HHMMSS.tar.gz` auf einer NFS- oder SMB-Freigabe mit einer geprüften Kopie der
Datenbank (SQLite-Backup, die Regelung läuft weiter), der Konfiguration
`/etc/reifeos/reifeos.toml`, den Zugangsdaten `credentials.json` und einer kleinen
Beschreibung (`manifest.json`). Weil die Zugangsdaten mit drin sind, sollte die Freigabe
nicht für alle im Netz lesbar sein. Pi-Ager kopiert dagegen die ganze SD-Karte mit `dd` und
hält dafür stundenlang die Regelung an. Einstellungen in `PUT /api/system/backup`: `protocol`
(`nfs` oder `smb`), `share` (`192.168.1.10:/volume1/backup` oder `//192.168.1.10/backup`), `options` (Standard `soft`; `nosuid,nodev,noexec` gelten
immer, ohne `nfsvers` NFS-Version 3 wie bei Pi-Ager), `name` (sonst `ReifeOS-<Hostname>`),
`keep` (3: so viele automatische Backups bleiben, ältere löscht der Helfer). Der Pi-Ager-Import übernimmt
die Freigabe aus `config_nfs_backup`. Die Archivdatei entsteht zuerst im Datenordner und
wird danach gelöscht; dafür prüft der Dienst vorher den freien Platz. Auf der Freigabe heißt
sie bis zum Schluss `.<Name>.part` und wird erst umbenannt, wenn sie ganz angekommen ist.
Das Ergebnis kommt als Ereignis `backup_finished` oder `backup_failed` und lässt sich wie
jedes andere melden.

**Automatisches Backup** (0.11.0): Mit `auto_days` (1 bis 365, `null`: aus) sichert der Dienst von
selbst alle so viele Tage um `auto_at` (`HH:MM`, Uhrzeit des Pi, Standard `03:00`). Wann das nächste
fällig ist, steht in der Einstellung `backup_plan` und in der API als `next_auto_at`; `backup_plan.py`
rechnet es aus, `Backup.keep_schedule` sieht alle 30 Sekunden nach. Das erste kommt beim nächsten Mal
zu der Uhrzeit, danach zählen die Tage ab dem letzten gelungenen automatischen Backup. Ein
gescheitertes versucht der Dienst am nächsten Tag wieder, eines, das ausfiel, weil der Pi aus war,
fünf Minuten nach dem Start (dann stehen Netz und Uhr). Geänderte Einstellungen lösen nie sofort ein
Backup aus, und ein Backup von Hand verschiebt den Plan nicht. Der Dateiname endet auf
`_auto.tar.gz`. Das `_auto` steht hinter der Uhrzeit, damit kein selbst gewählter Name so aussehen
kann.

**Alte Backups löschen** (0.11.1): Nach einem automatischen Backup löscht der Helfer die ältesten
Dateien `<Name>_JJJJ-MM-TT-HHMMSS_auto.tar.gz`, bis `keep` übrig sind. Dateien ohne `_auto` zählen
nicht mit und bleiben immer liegen, also alles, was von Hand entstand, und alle Backups von vor
0.11.0. Ein Backup von Hand löscht nichts.

**Prüfung der Verbindung** (0.10.1): Bevor die Archivdatei entsteht, hängt der Helfer die Freigabe
ein, schreibt eine kleine Datei `.<Name>.test`, löscht sie wieder und hängt aus. Klappt das nicht,
endet das Backup sofort mit dem Grund, und auf dem Pi wurde nichts gepackt. `POST
/api/system/backup/check` macht dasselbe allein, für die Seite nach dem *Speichern*. Die Antwort ist
immer 200 mit `ok` und `message`: Dass das NAS gerade aus ist, ist ein Ergebnis und kein Fehler der
Anfrage. Gespeichert bleiben die Einstellungen in jedem Fall. Ist das NAS aus, dauert die Antwort
bei SMB und NFS 3 etwa 10 bis 15 Sekunden (mit `retry=0` probiert `mount.nfs` es nur einmal),
bei NFS 4 bis zu 45.

**Freigabe mit Benutzer und Passwort** (0.10.0): NFS kennt keine Anmeldung mit Passwort, das NAS
vertraut der Adresse des Pi. SMB, die normale Freigabe von NAS und Windows, verlangt `user` (bei
Bedarf `DOMÄNE\Name`) und `password`. Beides steht in `credentials.json` im Abschnitt `backup`,
nicht in der Datenbank; die API zeigt das Passwort als `***`, zurückgeschickt bleibt es erhalten.
SMB spricht der Linux-Kernel selbst (Modul `cifs`). Der Helfer ruft dafür `mount(2)` direkt auf
(`helper/smb.py`) statt `mount.cifs`: Das spart das Paket `cifs-utils` und zwei weitere
Root-Fähigkeiten, und das Passwort steht weder in einer Datei für `mount.cifs` noch auf einer
Befehlszeile. SMB 1 geht nicht, es ist unsicher; das NAS braucht mindestens 2.1. Geprüft ist das
mit dem echten Helfer samt Unit gegen Samba 4.22 in einer virtuellen Maschine (Kernel 6.17).

**Backup einspielen** (0.17.0, `restore/`): Das Backup kommt von der Freigabe oder als Datei aus
dem Browser. Ersetzt wird erst etwas, wenn es geprüft ist und ein Admin es bestätigt.

1. **Holen:** Der Helfer hängt die Freigabe nur lesend ein und schreibt die Datei in einen
   Dateideskriptor des Dienstes, oder der Browser schickt sie. Sie landet in
   `<data_dir>/restore/`, nie im Speicher.
2. **Prüfen**, während die Regelung weiterläuft: Der Dienst packt nur die vier bekannten Dateien
   aus (`reifeos.sqlite3`, `reifeos.toml`, `credentials.json`, `manifest.json`), prüft die
   Datenbank und bringt sie auf den Stand der laufenden Version. Ein Backup aus einer neueren
   Version lehnt er ab, ebenso eines ohne Benutzer mit Passwort: Danach käme niemand mehr hinein.
   Die Seite zeigt, was darin ist.
3. **Tauschen:** Der Helfer startet die systemd-Unit `reifeos-restore` (Logs:
   `journalctl -u reifeos-restore`). Sie hält den Dienst an (alle Relais aus), legt die bisherigen
   Daten nach `restore/before/`, die aus dem Backup an ihre Stelle und startet den Dienst wieder.
4. **Nachsehen:** Läuft er 30 s ohne Neustart und antwortet die API, ist es fertig. Sonst kommen
   die Daten von vorher zurück, und das Ereignis „Backup nicht eingespielt“ sagt warum.

Was nicht aus dem Backup kommt: Timelapses (die Bilder sind in keinem Backup, also bleiben die auf
dem Pi samt ihrer Liste), Anmeldungen (alle müssen sich neu anmelden) und der Plan für das nächste
automatische Backup. Fehlen im Backup die Zugangsdaten, bleiben die auf dem Pi. Die Konfiguration
`reifeos.toml` kommt nur mit, wenn man es wählt. Eine, die `data_dir` oder die Quelle der Updates
ändert, nimmt ReifeOS nicht an, denn der Tausch läuft als root.

Die Daten von vorher bleiben bis zum nächsten Einspielen liegen. Von Hand zurück:

```sh
sudo systemctl stop reifeos
sudo -u reifeos reifeos restore undo
sudo systemctl start reifeos
```

Eine übernommene Konfiguration nimmt das nicht zurück, die alte liegt als `reifeos.toml.bak`
daneben. Einspielen geht nur auf einem Pi, auf dem ReifeOS installiert ist; am PC lässt sich ein
Backup nur prüfen.

**Verbaute Komponenten** (entschieden am 22.12.2026: im Browser änderbar): `PUT
/api/system/hardware` nimmt die geänderten Schlüssel aus `[hardware]` (`sensor_type`,
`sensor_address`, `external_sensor`, `external_sensor_type`, `external_sensor_address`,
`mithermometer`, `meat_probes`, `current_sensor`, `scales`, `display`, `camera`; `null` setzt
Adressen und das MiThermometer auf den Standard zurück). Der Dienst prüft sie wie beim Start
(422 mit dem Grund) und gibt sie an den Helfer. Der schreibt nur diese Schlüssel in
`/etc/reifeos/reifeos.toml`, lässt Kommentare und alle anderen Abschnitte stehen und liest das
Ergebnis zur Kontrolle noch einmal ein. Sieht die Datei anders aus als erwartet (etwa
`[hardware]` als Inline-Tabelle), bleibt sie unverändert und die Antwort bittet, sie von Hand
zu ändern. Die alte Fassung liegt danach als `reifeos.toml.bak` daneben. Eine Sekunde nach
der Antwort (202) startet der Helfer den Dienst neu. Läuft er mit den neuen Teilen nicht an,
holt der Helfer den Grund aus dem Journal, stellt die alte Datei wieder her und startet
erneut. Das Ergebnis steht unter `GET /api/system/hardware/change`. Läuft der Dienst mit einer
anderen Datei (`--config`), antwortet die API mit 409, denn der Helfer kennt nur die eine.
Damit der Helfer `/etc/reifeos` schreiben darf, steht es in `deploy/reifeos-helper.service`
unter `ReadWritePaths`.

**Demo-Modus** (0.22.0): `PUT /api/system/demo` mit `{"enabled": true}` setzt `demo = true` unter
`[hardware]`, auf demselben Weg wie die Komponenten. Der Dienst läuft dann mit dem simulierten
Schrank, egal was unter `backend` steht, und lässt die echten GPIOs in Ruhe, auch mit
`gpio_relays = true`. Die Relais bleiben so, wie der Dienst sie beim Beenden hinterlässt: aus. Das
Display am Schrank zeigt „ReifeOS ist beendet“.

Die Demo hat ihre eigenen Daten in `<data_dir>/demo` (`Settings.state_dir`, `reifeos/demo.py`). Beim
ersten Start ist das eine Kopie der Datenbank ohne Messwerte, Relaiswechsel, Ereignisse,
Programmläufe, Timelapse und Zielgewichte; Anmeldungen gelten also weiter. Eine neue Tabelle wird
mitkopiert, außer sie steht in `demo.HISTORY`. Ist die Regelung noch nicht eingerichtet, bekommt die
Demo die Vorgaben (Automatik, 20 °C, 80 %). Zugangsdaten kopiert sie nicht, darum geht aus der
Demo keine Nachricht hinaus. Sie übersteht einen Neustart. Startet der Dienst wieder ohne `demo`,
löscht er den Ordner, aber erst, wenn die echte Hardware da ist. Scheitert das, stellt der Helfer
die Demo wieder her. Backup, Einspielen, Update und das Ändern der Komponenten lehnt die API so
lange mit 409 ab. Befehle wie `reifeos settings` arbeiten mit den Daten der Demo und sagen das dazu.

Mit `backend = "simulator"` in der Konfiguration (PC, Test-Pi) läuft der Simulator ohne eigene
Daten. `{"enabled": false}` stellt dann auf `backend = "raspberry_pi"` um, und die Daten bleiben.

**Protokoll** (Schritt 4.7, ersetzt Pi-Agers Seite „Logs“): `GET
/api/system/log?unit=reifeos&lines=200` liefert die letzten Zeilen aus dem Journal, wie
`journalctl -u reifeos -n 200 -o short-iso`. `unit=helper` nimmt die des Helfers,
`warnings=true` nur Warnungen und Fehler, `lines` geht bis 500. Der Dienst darf das Journal
selbst nicht lesen (sein Benutzer ist in keiner der Gruppen dafür), darum fragt er den
Helfer (Aktion `log.read`). Der kennt nur diese beiden Units und feste Schalter für
`journalctl`. Passen die Zeilen nicht in eine Antwort des Helfers (64 KiB), kommen die
neuesten, die passen, mit `truncated: true`.

**Display-Firmware** braucht keinen Helfer: Der Dienst besitzt die serielle Schnittstelle
ohnehin. `POST /api/display/firmware?look=reifeos` („ReifeOS“) oder `?look=original`
(„Classic Pi-Ager“) spielt die Firmware auf, die zum Modell passt, das das Display meldet.
ReifeOS bringt dafür Pi-Agers Dateien für alle sechs Modelle mit, gepackt in
`display_data/pi-ager/` (Herkunft, Prüfsummen und Lizenz stehen dort im
[README](src/reifeos/display_data/pi-ager/README.md)). Was es für das Display gibt, steht
unter `looks`, wessen Seiten es gerade zeigt, unter `look`.

Eine eigene Datei geht mit `PUT /api/display/firmware`: als Inhalt der Anfrage eine `.tft`
für das Modell des Displays oder eine `.zip` mit genau einer `.tft` wie Pi-Agers
`pi-ager.zip`, höchstens 16 MB. Sie geht unverändert aufs Display; mit `?look=reifeos` baut
der Dienst vorher die Seiten von ReifeOS ein, wenn es Pi-Agers Datei ist. Mit curl:
`curl -b cookies.txt -T pi-ager.tft http://reifeos-test.local:8080/api/display/firmware`.

Die Übertragung ist die von Pi-Ager (`whmi-wri`, 115200 Baud, 4096 Bytes je Bestätigung);
die Seiten des Displays warten so lange, danach sucht der Dienst das Display wieder und
zeigt die Hauptseite. Fortschritt unter `sent`/`total`, Ergebnis als Ereignis
`display_firmware_finished` oder `display_firmware_failed`.

### Webcam (Schritt 3.6)

| Endpunkt | Inhalt |
|---|---|
| `GET /api/camera` | ein aktuelles Bild als JPEG (etwa eine Sekunde); 503 ohne Webcam, 502 mit dem Grund, wenn sie keins liefert |

| `GET /api/timelapses` | Timelapse (0.5.0): Einstellungen, die laufende Aufnahme mit dem nächsten Zeitpunkt und dem letzten Problem, alle Timelapses, freier Platz |
| `POST /api/timelapses` | Aufnahme starten, `{"name": "Coppa"}` (leer: Name des Programms oder Datum); 409, wenn schon eine läuft, 503 ohne Webcam |
| `PUT /api/timelapses/settings` | `{"interval_min": 60, "with_program": false}` |
| `POST /api/timelapses/{id}/stop` | Aufnahme beenden, die Bilder bleiben |
| `DELETE /api/timelapses/{id}` | mit allen Bildern löschen; 409, solange sie läuft |
| `GET /api/timelapses/{id}/pictures` | Nummer, Zeitpunkt und Größe jedes Bildes |
| `GET /api/timelapses/{id}/pictures/{nummer}` | ein Bild als JPEG; es ändert sich nie, der Browser darf es behalten |

Der Browser zeigt es mit `<img src="/api/camera">`; jede Anfrage nimmt ein neues Bild auf
(`Cache-Control: no-store`). Mit curl:
`curl -b cookies.txt -o bild.jpg http://reifeos-test.local:8080/api/camera`.

Eingestellt wird die API unter `[api]` in der Konfiguration: `enabled`, `host`
(Standard `0.0.0.0`, also aus dem ganzen Netz; `127.0.0.1` nur vom Pi selbst), `port`
(Standard 8080), `session_days` und `trusted_proxies` (siehe
[Über HTTPS mit einem Reverse-Proxy](#über-https-mit-einem-reverse-proxy)). Der Dienst
bleibt bei Port 8080 und http; Port 80 bräuchte zusätzliche Rechte, und HTTPS macht besser
ein Proxy davor, der sich um die Zertifikate kümmert (entschieden am 22.12.2026). Speicher: FastAPI, uvicorn und Argon2 brauchen
zusammen etwa 15 MB, ein Login kurz 19 MiB für den Hash. Damit der Dienst diesen Speicher
danach wieder abgibt, setzt `deploy/reifeos.service` `MALLOC_MMAP_THRESHOLD_` (sonst
bleibt er nach ein paar Anmeldungen etwa 20 MB größer).

## Oberfläche

Seit Schritt 4.1 liefert der Dienst auch die Weboberfläche aus `frontend/` aus, unter
derselben Adresse wie die API: `http://reifeos-test.local:8080/`. Sie steckt fertig gebaut
im Python-Paket (`reifeos/web`, von `npm run build`), der Pi braucht dafür kein Node.js.
`deploy/deploy.sh` baut sie vor jedem Aufspielen. Fehlt sie im Paket, läuft die API
trotzdem, und `/` sagt, wie man sie baut.

- Jeder Pfad außerhalb von `/api`, der keine Datei ist (`/login`, später `/settings`),
  bekommt die Seite der App; ein unbekannter Pfad unter `/api` bleibt ein 404.
- Dateien unter `/assets/` tragen eine Prüfsumme im Namen und bleiben ein Jahr im Browser;
  die Seite selbst prüft der Browser jedes Mal, so ist nach einem Update sofort alles neu.
- Größere Dateien liegen gzip-gepackt daneben und gehen so an den Browser; der Pi packt
  nichts selbst.
- Die Seite kommt mit einer Content-Security-Policy: Skripte, Styles und Verbindungen nur
  vom Pi selbst.

`[api] web_dir` nimmt eine andere gebaute Oberfläche, etwa zum Ausprobieren. Die Typen der
API für die Oberfläche kommen aus ihrer OpenAPI-Beschreibung:
`uv run python -m reifeos.api.openapi` (oder `npm run api` im Ordner `frontend`).

### Über HTTPS mit einem Reverse-Proxy

Der Dienst selbst spricht nur http. Für HTTPS, etwa um ReifeOS von unterwegs zu erreichen
oder als App aufs Handy zu legen, kommt ein Reverse-Proxy davor, zum Beispiel Nginx Proxy
Manager (NPM). Der Proxy hält das Zertifikat und reicht die Anfragen über http im Heimnetz
an den Pi weiter. Im Heimnetz bleibt `http://<name-des-pi>.local:8080/` daneben nutzbar
(mit eigener Anmeldung, Cookies gelten je Adresse).

In NPM unter „Proxy Hosts“ → „Add Proxy Host“:

1. **Details:** „Domain Names“ der Name, unter dem ReifeOS erreichbar sein soll
   (`reifeos.example.de`), „Scheme“ `http`, „Forward Hostname / IP“ die feste IP-Adresse
   des Pi (am Router reservieren; `.local`-Namen löst NPM im Docker meist nicht auf),
   „Forward Port“ `8080`. **„Websockets Support“ einschalten**, sonst bleiben die
   Live-Werte bei „Keine Verbindung zum Pi“. „Block Common Exploits“ darf an sein.
2. **SSL:** „Request a new SSL Certificate“ (Let's Encrypt), „Force SSL“ und „HTTP/2
   Support“ an.
3. Speichern und `https://reifeos.example.de/` öffnen: Anmeldung, Live-Werte in der
   Übersicht und Ereignisse sollten wie im Heimnetz gehen.

Dann dem Dienst sagen, dass er dem Proxy trauen darf:

```toml
[api]
trusted_proxies = ["192.168.1.5"]   # Adresse, von der NPM den Pi erreicht
```

Welche Adresse das ist, steht nach einer Anmeldung über den Proxy im Log:
`journalctl -u reifeos | grep -E "Login of|Anmeldung von"` zeigt ohne diese Einstellung die Adresse des
Proxys statt der des Browsers. Ein Netz geht auch (`"172.16.0.0/12"`). Danach den Dienst
neu starten (`sudo systemctl restart reifeos`). Erst damit

- zählt die Login-Sperre (fünf falsche Passwörter) je Browser statt für alle zusammen, die
  über den Proxy kommen, und das Log nennt die richtige Adresse;
- bekommt das Sitzungs-Cookie `Secure` (nur über HTTPS).

Ohne die Einstellung geht alles andere trotzdem. Kopfzeilen wie `X-Forwarded-For` nimmt
der Dienst nur von diesen Adressen und vom Pi selbst an; jeder andere könnte damit sonst
eine falsche Adresse vortäuschen und die Login-Sperre umgehen. Den WebSocket für die
Live-Werte nimmt der Dienst nur von Seiten unter derselben Adresse an; hinter einem Proxy
auf einem anderen Port erkennt er die eigene Seite an `X-Forwarded-Proto`, das NPM
mitschickt.

Ein Backup als Datei einspielen („System“ > „Backup einspielen“) geht über den Proxy nur, wenn er
so große Anfragen durchlässt. In nginx sind das mit `client_max_body_size` ohne eigenen Wert 1 MB,
in NPM lässt sich der Wert unter „Advanced“ setzen. Direkt unter der Adresse des Pi geht es immer.

## Aufbau

| Modul | Aufgabe |
| --- | --- |
| `config.py` | Konfiguration aus TOML-Datei und `REIFEOS_*`-Variablen |
| `service.py` | Dienst: Signale, systemd-Meldungen, Watchdog, startet den Kern |
| `api/` | Web-Schnittstelle: FastAPI-App (`app.py`), Login und Sitzungen (`auth.py`), welche Rolle ein Endpunkt braucht (`permissions.py`), Benutzer (`users.py`), Systeminfo (`system.py`), Status und Start/Stopp (`operation.py`), Einstellungen (`settings.py`), Reifeprogramme (`programs.py`), Reifeprotokolle (`reports.py`), Kalibrierungen (`calibrations.py`), Zielgewichte (`weight_goals.py`), Verlauf und Ereignisse (`history.py`), Live-Daten per WebSocket mit Testseite (`live.py`, `live_view.html`), Zugangsdaten und Testnachricht der Benachrichtigungen (`notifications.py`), Netzwerk (`network.py`), Uhr, Neustart und Herunterfahren (`system.py`), Backup (`backup.py`) und Einspielen (`restore.py`), Display-Firmware (`display.py`), Webcam-Bild (`camera.py`), Timelapse (`timelapses.py`), uvicorn als Aufgabe des Kerns (`server.py`), die Oberfläche ausliefern (`web.py`), die OpenAPI-Beschreibung für die Oberfläche (`openapi.py`) |
| `translate.py` | Ereignisse, Nachrichten und Fehler in anderen Sprachen: findet zum deutschen Text den englischen in `translate_en.py` oder den aus einer Sprachdatei |
| `languages/` | Weitere Sprachen: welche Texte es gibt (`catalog.py`), Sprachdatei schreiben und prüfen (`file.py`), hochladen und ausliefern (`service.py`) |
| `logsetup.py` | Protokoll im Journal oder Terminal, in der Systemsprache; das Deutsche zu jeder Zeile steht in `logtexts.py` |
| `passwords.py` | Passwortregeln, Argon2-Hash, Sitzungstokens; `reifeos password` steht in `cli.py` |
| `core/` | Kern mit überwachten Aufgaben: Messen, Regeln, Speichern, Eingänge lesen (und vom Dienst Reifeprogramm und Summer); Ereignisprotokoll; sicherer Zustand bei Sensorausfall; was sich ändert, für die Live-Daten (`feed.py`) |
| `control/` | Regelung, Timer, Abtauen, Stromprüfung, Reifeprogramme, Überwachung und Schalter aus Pi-Ager als reine Funktionen (`climate.py`, `timers.py`, `defrost.py`, `compressor_check.py`, `program.py`, `monitoring.py`, `switch.py`), ihre Einstellungen und deren Übernahme aus Pi-Ager (`settings.py`, `monitoring_settings.py`), die Strategie für den Kern, der Programmlauf im Dienst (`program_runner.py`), Summer und Herunterfahren (`alarms.py`), Änderungen als JSON für `reifeos settings` und die API (`edit.py`), `reifeos climate` und `reifeos program` |
| `hardware/` | Schnittstellen zur Hardware, der simulierte Schrank und seine Steuerdatei (`simulator_control.py`), Relais, Eingänge und Summer am GPIO (`gpio.py`), die Klimasensoren am I2C-Bus (`climate.py`, `i2c.py`), Fleischfühler und Stromsensor am MCP3204 (`mcp3204.py`, `spi.py`), die Waagen (`hx711.py`), das Nextion-Protokoll an der seriellen Schnittstelle (`nextion.py`, `serial.py`), das MiThermometer über Bluetooth (`mithermometer.py`), die USB-Webcam über V4L2 (`v4l2.py`, `webcam.py`) |
| `notify/` | Benachrichtigungen und MQTT: Kanäle und ihre Zugangsdaten (`channels.py`), die Datei dafür (`credentials.py`), Betreff und Text (`routing.py`), Senden per E-Mail, Pushover, Telegram, OpenWA (`send.py`), Browser-Push (`webpush.py`, verschlüsselt in einem eigenen Prozess: `webpush_crypto.py`), MQTT mit Pi-Agers Topics (`mqtt.py`), Warteschlangen und Wiederholungen im Dienst (`notifier.py`) |
| `display.py` | Display: Verbindung, welche Seiten zur Firmware passen; Seiten und Tasten wie Pi-Ager |
| `display_pages.py` | eigene Seiten auf dem Display; `display_canvas.py` zeichnet sie, `qr.py` den QR-Code |
| `report/` | Reifeprotokoll: Inhalt aus der Datenbank (`data.py`), Aufbau der Seiten (`layout.py`), Texte, Zahlen und Daten auf Deutsch und Englisch (`words.py`), PDF schreiben (`pdf.py`), Schrift Archivo mit Lizenz (`fonts/`) |
| `display_firmware.py` | baut das eigene Aussehen in Pi-Agers `pi-ager.tft` ein; Buchstaben und Symbole aus `display_data/` (`display_sheets.py`) |
| `helper/` | `reifeos-helper`, der Systemhelfer als root: Socket und Aktionen (`server.py`), Protokoll (`protocol.py`), Prüfung aller Eingaben (`checks.py`), WLAN und Hotspot über NetworkManager (`network.py`), Uhr und Neustart (`timedate.py`), Backup auf die Freigabe und von dort holen (`backup.py`), das Einspielen starten (`restore.py`), SMB einhängen (`smb.py`); dazu der Client für den Dienst (`client.py`) |
| `backup.py` | Backup der Daten: Kopie der Datenbank, Archiv, Übergabe an den Helfer, von Hand oder automatisch |
| `backup_plan.py` | Wann das nächste automatische Backup fällig ist |
| `restore/` | Backup einspielen: holen und prüfen im Dienst (`service.py`), auspacken (`archive.py`), Datenbank prüfen und auf den Stand bringen (`staged.py`), der Ablauf als root in eigener Unit (`job.py`), der Tausch der Dateien und der Weg zurück (`swap.py`), `reifeos restore` (`cli.py`) |
| `weight_goals.py` | Zielgewicht je Waage: seit wann das Stück hängt und wann es das Ziel voraussichtlich erreicht |
| `timelapse.py` | Timelapse: in festen Abständen Licht an, Bild aufnehmen, ablegen; beginnt und endet mit dem Reifeprogramm |
| `firmware.py` | Display-Firmware aufspielen: die passende von ReifeOS oder eine aus dem Browser |
| `piager_files.py` | Pi-Agers Display-Firmware für jedes Modell, aus `display_data/pi-ager/` |
| `cabinet.py` | was Display und API vom Dienst sehen und ändern dürfen: Werte, Licht, Start/Stopp (`control/operation.py`), Sollwerte, Einstellungen und Kalibrierungen im laufenden Betrieb |
| `displaytest.py` | `reifeos display`: Display suchen und Tasten verfolgen (`reifeos control` steht in `cli.py`) |
| `piager_import.py` | `reifeos import-piager`: Übernahme aus einer Kopie der Pi-Ager-Datenbank |
| `piager_compare.py` | `reifeos compare-piager`: Vergleich der Regelung mit Pi-Agers Aufzeichnung (Freigabe 1) |
| `relaytest.py` | `reifeos relay`: Relais von Hand schalten |
| `sensortest.py` | `reifeos sensor`: Klimasensoren ablesen, auch das MiThermometer |
| `probetest.py` | `reifeos probes`: Fleischfühler und Stromsensor ablesen, Fühlertypen einstellen |
| `scaletest.py` | `reifeos scale`: Waagen ablesen, tarieren und kalibrieren |
| `cameratest.py` | `reifeos camera`: Webcam suchen und ein Bild aufnehmen |
| `iotest.py` | `reifeos simulate`, `reifeos inputs` und `reifeos buzzer` (`reifeos events` steht in `cli.py`) |
| `db/` | SQLite-Zugriff, Migrationen und die Tabellenfunktionen |

**Sicherer Zustand:** Fällt der Klimasensor des Schranks dreimal in Folge aus (Fehler
oder Zeitüberschreitung) oder kommen keine Messungen mehr an, schaltet der Kern alle
Relais aus, meldet einen Alarm und regelt erst wieder, wenn der Sensor liefert. Der
Dienst läuft dabei weiter, und die Überwachung von Schalter, USV und Netzwächter auch.

## Import aus Pi-Ager

Übernimmt Reifeprogramme, Einstellungen, Kalibrierungen und den Verlauf aus einer Kopie
der Pi-Ager-Datenbank (wie man sie zieht: [Einrichtung, Schritt 0.3](../docs/einrichtung.md)).
Die Kopie wird nur gelesen. Zugangsdaten (Mail, Pushover, Telegram, MQTT, NFS) werden
bewusst nicht übernommen.

```sh
# am PC, in eine Entwicklungsdatenbank
uv run reifeos -c reifeos.dev.toml import-piager ~/ReifeOS-Daten/pi-ager-2026-12-21.sqlite3

# auf dem Pi: Dienst vorher stoppen
sudo systemctl stop reifeos
sudo -u reifeos reifeos -c /etc/reifeos/reifeos.toml import-piager kopie.sqlite3
sudo systemctl start reifeos
```

Der Verlauf wird nur in eine Datenbank ohne eigenen Verlauf übernommen; sonst mit
`--no-history` nur Programme, Einstellungen und Kalibrierungen. Ein fehlgeschlagener
Import ändert nichts. Die Pi-Ager-Einstellungen liegen unverändert unter `piager.*`.
Was ReifeOS davon schon nutzt, ordnet der Import gleich den eigenen Einstellungen zu,
seit Schritt 2.3 die Regelung und die Feuchte-Offsets der Klimasensoren, seit Schritt 2.4
die Timer, seit Schritt 2.5 Einschaltverzögerung, Abtauen und Stromprüfung, seit
Schritt 2.7 Überwachung, Schalter und Summer (welche Ereignisse eine Tonfolge spielen,
steht bei Pi-Ager unter den Benachrichtigungen, Spalte „Alarm“). Ob das
UV-Licht pausiert ist, steht bei Pi-Ager nicht in den Einstellungen, sondern in
`current_values` (`status_uv_manual`); der Import nimmt diesen Wert mit. Fehlt er, etwa
in einem Import von vor Schritt 2.4, bleibt das UV-Licht aus. Lief in Pi-Ager gerade eine
Reifetabelle, setzt ReifeOS sie in derselben Phase und Stunde fort (seit Schritt 2.6);
ein Programm, das in ReifeOS lief, wird dabei angehalten.

## Vergleich mit Pi-Ager (Freigabe 1)

Spielt die Messwerte aus einer Kopie der Pi-Ager-Datenbank in die ReifeOS-Regelung ein,
mit den Einstellungen aus derselben Kopie, und vergleicht die Schaltentscheidungen mit
Pi-Agers aufgezeichneten Relaiswechseln. Die Kopie wird nur gelesen, Dienst und
ReifeOS-Datenbank werden nicht gebraucht.

```sh
uv run reifeos compare-piager ~/ReifeOS-Daten/pi-ager-2026-12-22.sqlite3
uv run reifeos compare-piager kopie.sqlite3 --from 2026-11-01 --to "2026-11-15 12:00" --all
```

Ohne `--from` beginnt der Vergleich beim letzten Start von Pi-Ager oder der letzten
Änderung seiner Einstellungen. Pi-Ager regelt etwa alle 6 s, zeichnet aber nur alle 72 s
einen Messwert auf; dazwischen verbindet der Vergleich die Werte linear und lässt die
Regelung wie Pi-Ager zwölfmal je Messwert entscheiden. Bleiben die Relais länger als
150 s (`--tolerance`) verschieden, ist das eine Abweichung. Jede wird darauf geprüft, ob
Pi-Ager einen Wert zwischen zwei Aufzeichnungen gesehen hat: Schaltet ReifeOS mit Werten,
die höchstens 0,05 K und 0,5 % daneben liegen, genauso, ist sie durch das Messraster
erklärt. Der Rückgabewert ist 1, wenn eine Abweichung nicht erklärt ist. Vorgehen und
Ergebnis mit Thorstens Schrank: [Vergleichstest](../docs/vergleichstest.md).
