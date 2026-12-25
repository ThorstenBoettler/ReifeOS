# Datenbank

[Technische Dokumentation](README.md) › Datenbank

Alles, was ReifeOS sich merkt, steht in einer SQLite-Datei: `/var/lib/reifeos/reifeos.sqlite3`. Sie
hat 13 Tabellen in fünf Gruppen.

![Datenbankmodell: 13 Tabellen mit allen Spalten und den Bezügen zwischen ihnen](bilder/datenbankmodell.svg)

`PK` ist der Primärschlüssel, `FK` ein Bezug auf eine andere Tabelle. Bei „wird mit gelöscht“
verschwinden die Zeilen mit dem Eintrag, zu dem sie gehören. Bei „Bezug wird leer“ bleiben sie stehen:
Ein gelöschtes Programm nimmt also nicht die Geschichte seiner Läufe mit.

## Grundregeln

- **Ein Schreiber.** Alle Änderungen laufen über eine einzige Verbindung in einem eigenen Thread. So
  streiten sich nie zwei um die Datei, und kein Speichern geht verloren.
- **Ganz oder gar nicht.** Jede Änderung ist eine Transaktion. Geht etwas schief, wird alles
  zurückgerollt, und der Aufrufer erfährt den Grund.
- **Lesen stört nicht.** Gelesen wird über eine zweite Verbindung, die nur lesen darf. Im WAL-Modus
  sehen Leser immer einen vollständigen Stand, auch während geschrieben wird.
- **Stromausfall.** Er kann die letzten Sekunden kosten, aber die Datei nicht beschädigen
  (`synchronous = NORMAL`).
- **Strenge Typen.** Alle Tabellen sind `STRICT`, erlaubte Werte prüft die Datenbank selbst mit.

| Einheit | gespeichert als |
| --- | --- |
| Zeit | Sekunden seit 1970 in UTC (`ts`, `…_at`) |
| Temperatur, Feuchte | °C, % relative Feuchte |
| Gewicht, Strom | Gramm, Ampere |
| JSON | Text, die Datenbank prüft, dass er gültig ist |

In den Tabellen unten heißt „leer“, dass die Spalte `NULL` sein darf.

## Einstellungen

### settings

Eine Zeile je Einstellung.

| Spalte | Bedeutung |
| --- | --- |
| `key` | Name der Einstellung |
| `value` | Wert als JSON |
| `updated_at` | zuletzt geändert |

| Schlüssel | Inhalt |
| --- | --- |
| `climate` | Betriebsart, Sollwerte, Hysteresen, Verzögerungen und die drei Tabellen der [Regelung](regelung.md) |
| `timers` | Takte von Umluft und Abluft, Zeiten von Licht und UV-Licht |
| `defrost`, `compressor_check` | Abtauen, Stromprüfung des Kompressors |
| `monitoring`, `mithermometer` | Grenzwerte und Prüfungen, ab wann der Ausfall des Bluetooth-Sensors gemeldet wird |
| `switch`, `buzzer` | was der Schalter bewirkt, Tonfolgen des Summers |
| `notifications` | welches Ereignis an welchen Kanal geht |
| `system` | Systemsprache |
| `running` | ob die Regelung läuft oder angehalten ist |
| `display` | nach welcher Zeit das Display dunkel wird |
| `backup`, `backup_plan` | Freigabe und Zeitplan, wann das nächste automatische Backup kommt |
| `timelapse`, `timelapse_skip_run` | Abstand der Bilder; Lauf, dessen Aufnahme jemand von Hand beendet hat |
| `weight_goals`, `weight_goals_told` | Zielgewichte; für welche die Nachricht schon kam |
| `update_announced`, `update_reported`, `restore_reported` | welche Version, welches Update und welches Einspielen schon gemeldet sind |
| `piager.*` | die Einstellungen von Pi-Ager, wie der Import sie vorfand |

Eine eigene Einstellung hat Vorrang vor der aus Pi-Ager. Fehlt beides, gelten die Vorgaben. Einstellungen
der Regelung prüft [`control/settings.py`](../../backend/src/reifeos/control/settings.py), die der
Überwachung [`monitoring_settings.py`](../../backend/src/reifeos/control/monitoring_settings.py).

### calibrations

Eine Zeile je Gerät, das man einstellen muss.

| Spalte | Bedeutung |
| --- | --- |
| `device` | Gerät, siehe unten |
| `value` | Werte als JSON |
| `updated_at` | zuletzt geändert |

| Gerät | Werte |
| --- | --- |
| `climate`, `climate_external` | Feuchte-Offset des Klimasensors (`humidity_offset`) |
| `meat_probe_1` bis `meat_probe_4` | Fühlertyp mit seinen Koeffizienten |
| `scale_1`, `scale_2` | Referenzwert (`referenceunit`) und Nullpunkt (`offset`) der Waage |

### languages

Sprachen, die ein Admin als [Sprachdatei](../sprachdatei.md) hochgeladen hat. Deutsch und Englisch sind
fest eingebaut und stehen nicht hier.

| Spalte | Bedeutung |
| --- | --- |
| `code` | Kürzel, zum Beispiel `fr` |
| `name` | Name der Sprache in der Auswahl |
| `texts` | Übersetzungen als JSON |
| `changed_at` | zuletzt hochgeladen |

## Reifeprogramme

### programs

| Spalte | Bedeutung |
| --- | --- |
| `id` | Nummer |
| `name` | Name, jeder nur einmal |
| `description` | Beschreibung |
| `created_at`, `updated_at` | angelegt, zuletzt geändert |

### program_phases

Die Phasen eines Programms in ihrer Reihenfolge. Ein leerer Sollwert behält, was vorher galt.

| Spalte | Bedeutung |
| --- | --- |
| `program_id` | das Programm; wird es gelöscht, gehen die Phasen mit |
| `position` | Platz in der Reihenfolge, ab 1 |
| `duration_hours` | Dauer in Stunden, leer bei einer unfertigen Phase |
| `mode` | Betriebsart 0 bis 4, oder leer |
| `temperature`, `humidity` | Sollwerte, oder leer |
| `circulation_duration_s`, `circulation_period_s` | Umluft: Laufzeit und Pause in Sekunden, oder leer |
| `exhaust_duration_s`, `exhaust_period_s` | Abluft: Laufzeit und Pause in Sekunden, oder leer |
| `comment` | Notiz zur Phase |

### program_runs

Jeder Start eines Programms. Höchstens einer davon läuft, das stellt ein Index sicher
(`program_runs_running`).

| Spalte | Bedeutung |
| --- | --- |
| `id` | Nummer des Laufs |
| `program_id` | das Programm; leer, wenn es inzwischen gelöscht ist |
| `program_name` | Name beim Start, bleibt auch nach dem Löschen |
| `phases` | eigene Kopie der Phasen als JSON |
| `start_phase`, `start_hour` | ab welcher Phase und Stunde gestartet wurde |
| `started_at` | Start |
| `phase`, `phase_elapsed_s` | aktuelle Phase und wie lange sie schon läuft |
| `updated_at` | Stand zuletzt gespeichert |
| `ended_at` | Ende, leer solange der Lauf läuft |
| `end_reason` | `finished` zu Ende, `stopped` angehalten, `failed` abgebrochen, sonst leerer Text |

## Verlauf

### measurements

Eine Zeile pro Minute (`store_interval_s`) mit allen Messwerten. Fehlt ein Sensor oder ist er
ausgefallen, bleibt sein Feld leer.

| Spalte | Bedeutung |
| --- | --- |
| `id`, `ts` | Nummer, Zeit der Messung |
| `temperature`, `humidity` | Klimasensor im Schrank |
| `temperature_ext`, `humidity_ext` | Außensensor |
| `meat_1`, `meat_2`, `meat_3`, `meat_4` | Fleischfühler |
| `weight_1`, `weight_2` | Waagen |
| `compressor_current` | Strom des Kompressors |
| `setpoint_temperature`, `setpoint_humidity` | Sollwerte zu dieser Zeit |
| `defrosting` | 1 beim Abtauen, sonst 0 |

Diagramme fragen nicht jede Zeile ab: Die API fasst den Zeitraum zu Mittelwerten zusammen, bevor sie
ihn schickt.

### relay_changes

Eine Zeile, wenn ein Relais schaltet. Der Zustand zu einer Zeit ist der des letzten Eintrags davor.

| Spalte | Bedeutung |
| --- | --- |
| `id`, `ts` | Nummer, Zeit |
| `relay` | `cooling`, `heating`, `humidifier`, `dehumidifier`, `circulation_fan`, `exhaust_fan`, `light`, `uv` |
| `state` | 1 an, 0 aus |
| `reason` | wer geschaltet hat |

Gründe sind `control` (Regelung und Timer), `switch` (Schalter am Schrank), `light_button`,
`timelapse`, `stopped` (Regelung angehalten), `safe_state`, `startup` und `shutdown`.

### events

Alles, was der Betreiber wissen soll. Die Oberfläche zeigt es unter „Ereignisse“.

| Spalte | Bedeutung |
| --- | --- |
| `id`, `ts` | Nummer, Zeit |
| `kind` | Art, zum Beispiel `power_failed` |
| `severity` | `info`, `warning` oder `alarm` |
| `message` | Text auf Deutsch; andere Sprachen übersetzt die API beim Lesen |
| `data` | Einzelheiten als JSON, zum Beispiel alte und neue Sollwerte |
| `acknowledged_at` | wann es jemand als gesehen markiert hat, sonst leer |

## Timelapse

### timelapses

| Spalte | Bedeutung |
| --- | --- |
| `id` | Nummer, zugleich Name des Ordners mit den Bildern; wird nie wieder vergeben |
| `name` | Name |
| `run_id` | Programmlauf, mit dem die Aufnahme endet; sonst leer |
| `started_at`, `ended_at` | Beginn und Ende; leer, solange sie läuft |

### timelapse_pictures

Die Bilder selbst liegen als Dateien im Ordner `timelapse/<timelapse_id>/<number>.jpg`.

| Spalte | Bedeutung |
| --- | --- |
| `timelapse_id`, `number` | die Aufnahme, Nummer des Bilds ab 1 |
| `taken_at` | aufgenommen |
| `bytes` | Größe der Datei |

## Benutzer

### users

| Spalte | Bedeutung |
| --- | --- |
| `id` | Nummer |
| `name` | Name, wie eingegeben |
| `name_key` | Name in einheitlicher Schreibweise, damit „Anna“ und „anna“ derselbe Benutzer sind |
| `role` | `viewer`, `user` oder `admin`, siehe [Rollen](sicherheit.md#rollen) |
| `password_hash` | Argon2id-Hash, nie das Passwort |
| `created_at`, `changed_at` | angelegt, Passwort zuletzt geändert |
| `last_login_at` | letzte Anmeldung, leer vor der ersten |

### sessions

Eine Zeile je angemeldetem Browser.

| Spalte | Bedeutung |
| --- | --- |
| `token_hash` | SHA-256 des Tokens im Cookie; das Token selbst steht nirgends |
| `user_id` | der Benutzer; wird er gelöscht, ist er überall abgemeldet |
| `created_at`, `last_used_at` | angemeldet, zuletzt benutzt (auf die Stunde genau) |
| `client` | Kennung des Browsers (User-Agent) |

## Was nicht in der Datenbank steht

| Was | Wo | Warum |
| --- | --- | --- |
| Zugangsdaten für E-Mail, Telegram, MQTT, NAS und Browser-Push | `credentials.json`, nur für den Dienst lesbar | Eine Kopie der Datenbank verrät sie nicht. |
| Konfiguration (Sensoren, Anschlüsse, Port) | `/etc/reifeos/reifeos.toml` | Der Dienst braucht sie, bevor er die Datenbank öffnet. |
| Bilder der Timelapses | `timelapse/` | Sie sind groß und würden jedes Backup aufblähen. |
| WLAN-Passwörter | NetworkManager | gehört dem Betriebssystem, nur root liest sie |
| Protokoll | Journal von systemd | höchstens 64 MB, alte Zeilen fallen von selbst weg |

## Größe

Messwerte sind der größte Posten: 1.440 Zeilen am Tag, gut 500.000 im Jahr. ReifeOS löscht sie nicht
von selbst, denn aus ihnen entstehen Diagramme, Reifeprotokolle und die Vorhersage des Zielgewichts.
Mit 30 Tagen Beispieldaten ist die Datei rund 4 MB groß, ein Jahr braucht also etwa 50 MB.

## Schema ändern

Jede Änderung am Schema ist eine neue Datei `NNNN_name.sql` in
[`db/migrations/`](../../backend/src/reifeos/db/migrations). Der Dienst spielt beim Start alle ein, die
noch fehlen, jede in einer eigenen Transaktion. Die Nummer der letzten steht in
`PRAGMA user_version`.

| Nr. | Änderung |
| ---: | --- |
| 1 | Einstellungen, Programme, Kalibrierungen, Messwerte, Relais, Ereignisse |
| 2 | Programmläufe |
| 3 | Strom des Kompressors in den Messwerten |
| 4 | ein Passwort und Sitzungen |
| 5 | Index für den Relaisverlauf |
| 6 | Sollwerte und Abtauen in den Messwerten |
| 7 | Timelapses |
| 8 | Benutzer mit Rollen statt des einen Passworts |
| 9 | Systemsprache |
| 10 | Nachricht zum Zielgewicht für alle benutzten Kanäle |
| 11 | hochgeladene Sprachen |

- Eine Migration, die einmal auf `main` ist, wird nie mehr geändert.
- Eine Datenbank aus einer neueren Version lehnt der Dienst ab. Zurück geht es nur mit einer
  Sicherung, darum legt jedes [Update](betrieb.md#update) vorher eine an.
- Für eine neue Tabelle entscheidet man, ob der Demo-Modus sie leer beginnt (`HISTORY` in
  [`demo.py`](../../backend/src/reifeos/demo.py)) und ob beim Einspielen eines Backups etwas
  Besonderes gilt ([`restore/swap.py`](../../backend/src/reifeos/restore/swap.py)).
- Danach das Bild neu zeichnen (`uv run python tests/schema_picture.py` im Ordner `backend/`) und die
  Spalten oben ergänzen. Ein Test meldet, was fehlt.

Regeln für den Code stehen unter [Arbeitsweise](../entwicklung.md#datenbank).
