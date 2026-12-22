# Einrichtung von PC und Test-Pi (Phase 0)

Diese Anleitung deckt die Schritte 0.1 bis 0.3 des Umsetzungsplans ab. Sie ist für
einen Mac geschrieben, unter Linux funktionieren die Befehle genauso (statt `brew`
den Paketmanager der Distribution nehmen).

Pi-Ager im Schrank wird dabei **nicht verändert**. In 0.3 wird von dort nur eine
Kopie der Datenbank gelesen.

## 0.1 Entwicklungsumgebung am Mac

Benötigt werden Git, [uv](https://docs.astral.sh/uv/) (verwaltet Python 3.13 und die
Pakete), Node.js in der aktuellen LTS-Version (26) und ein Editor.

```sh
# Homebrew installieren, falls noch nicht vorhanden: https://brew.sh
brew install git uv node gh

uv python install 3.13      # Python 3.13 für ReifeOS, unabhängig vom System-Python
gh auth login               # einmalig bei GitHub anmelden

mkdir -p ~/Projects && cd ~/Projects
gh repo clone ThorstenBoettler/ReifeOS
cd ReifeOS/backend
uv sync                     # legt backend/.venv an
uv run pytest               # muss grün durchlaufen
```

Ab Schritt 4.1 gehört die Oberfläche dazu. Einmal im Ordner `frontend`:

```sh
cd ../frontend
npm ci                      # legt frontend/node_modules an
npm test                    # muss grün durchlaufen
npx playwright install chromium   # Browser für die Browsertests (npm run e2e)
```

`backend/deploy/deploy.sh` baut die Oberfläche dann jedes Mal mit; der Pi braucht kein
Node.js.

**Editor:** PyCharm oder VS Code.

- PyCharm: Ordner `ReifeOS` öffnen und als Interpreter `backend/.venv` wählen.
- VS Code: Erweiterungen *Python*, *Ruff*, *Vue - Official* und *EditorConfig*
  installieren und als Interpreter `backend/.venv` wählen.

**Vue-Probe** (nur zum Testen von Node.js, danach löschen):

```sh
cd /tmp
npm create vue@latest vue-probe      # alle Fragen mit Enter bestätigen
cd vue-probe && npm install && npm run dev
# http://localhost:5173 im Browser öffnen, dann mit Ctrl+C beenden
cd /tmp && rm -rf vue-probe
```

**Fertig, wenn:** `uv run pytest` im Ordner `backend` grün ist und die Vue-Probe im
Browser erscheint.

## 0.2 Raspberry Pi 4 als Test-Pi

**Material:** Raspberry Pi 4, SD-Karte ab 16 GB, Netzteil, der gleiche Klimasensor wie
im Schrank, ein Relaismodul, Steckbrett und Jumper-Kabel. Eine zweite SD-Karte für den
[Testlauf am Schrank](testlauf-schrank.md) (Schritt 4.8) bereitlegen.

> **Sicherheit:** Am Steckbrett nur Kleinspannung. Zum Testen der Relais reichen die
> LEDs auf dem Modul, es wird kein Gerät mit 230 V angeschlossen.

### SD-Karte beschreiben

1. Raspberry Pi Imager installieren: `brew install --cask raspberry-pi-imager`
2. Gerät *Raspberry Pi 4*, Betriebssystem *Raspberry Pi OS (other) → Raspberry Pi OS
   Lite (64-bit)*. Es muss die Ausgabe auf Basis von Debian 13 (Trixie) sein, denn
   ReifeOS braucht Python 3.13; der Imager bietet sie als aktuelle Version an.
3. Bei *Einstellungen bearbeiten*:
   - Hostname `reifeos-test`
   - Benutzername und Passwort nach Wahl, aber **nicht** `reifeos`: Unter diesem Namen
     läuft später der Dienst als eigener Systembenutzer ohne Login. Das
     Installationsskript bricht sonst ab.
   - WLAN mit Land `DE`, Zeitzone `Europe/Berlin`
   - SSH aktivieren, am besten mit deinem öffentlichen Schlüssel
     (`~/.ssh/id_ed25519.pub`, sonst vorher `ssh-keygen -t ed25519`)

### Grundeinrichtung

```sh
ssh <benutzer>@reifeos-test.local

sudo apt update && sudo apt full-upgrade -y
sudo apt install -y i2c-tools sqlite3 git
```

### Busse wie im Schrank einstellen

Pi-Ager benutzt **nicht** die Standard-Busse des Pi, weil GPIO 2/3 und 7 bis 11 mit
Relais und Waage belegt sind. Der Klimasensor hängt an einem eigenen I2C-Bus 3 auf
GPIO 17/27, die Fleischfühler an SPI1, das Display an der UART. Der Test-Pi bekommt
genau dieselbe Einstellung.

**Wichtig:** I2C und SPI daher **nicht** über `raspi-config` einschalten.

```sh
sudo tee -a /boot/firmware/config.txt > /dev/null <<'EOF'

[all]
# ReifeOS-Testaufbau: gleiche Busse wie Pi-Ager im Schrank
dtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=17,i2c_gpio_scl=27
dtoverlay=spi1-1cs,cs0_pin=16
enable_uart=1
dtoverlay=miniuart-bt
# Relais schon beim Einschalten aus (siehe test-am-pi.md, Schritt 2.1)
gpio=3,4,7,8,18,23,24,25=op,dh
# Arbeitsspeicher auf den Stand des Zero 2 W begrenzen
total_mem=512
EOF

# /dev/i2c-3 gibt es nur mit dem Modul i2c-dev (raspi-config würde es sonst laden)
printf '%s\n' "# ReifeOS: /dev/i2c-N für die Klimasensoren" i2c-dev \
    | sudo tee /etc/modules-load.d/reifeos.conf > /dev/null

sudo raspi-config nonint do_serial_cons 1   # serielle Konsole aus, UART bleibt frei fürs Display
sudo reboot
```

### Klimasensor anschließen

Bei ausgeschaltetem Pi, genauso wie im Schrank:

| Sensor | Pi-Pin | Bedeutung            |
| ------ | ------ | -------------------- |
| VCC    | 1      | 3,3 V                |
| GND    | 9      | Masse                |
| SDA    | 11     | GPIO 17 (I2C-Bus 3)  |
| SCL    | 13     | GPIO 27 (I2C-Bus 3)  |

Das Relaismodul wird erst in Schritt 2.1 gebraucht. Wie es angeschlossen und geprüft
wird, steht in [Prüfen am Test-Pi](test-am-pi.md#21-relais-und-gpio).

### Prüfen

```sh
free -m                          # "Mem: total" höchstens 512
ls /dev/i2c-3 /dev/spidev1.0     # beide müssen existieren
i2cdetect -y 3                   # Sensor erscheint, meist bei 44 (SHT) oder 38 (AHT)
```

**Fertig, wenn:** Der Pi ist per SSH erreichbar, `free -m` zeigt höchstens 512 MB, und
`i2cdetect -y 3` zeigt den Sensor.

ReifeOS selbst kommt später mit einem Befehl vom Mac auf den Pi
(`backend/deploy/deploy.sh <benutzer>@reifeos-test.local`, siehe
[Betrieb auf dem Pi](../backend/README.md#betrieb-auf-dem-pi)).

## 0.3 Kopie der Pi-Ager-Datenbank

Pi-Ager speichert alles in `/var/www/config/pi-ager.sqlite3`. Die Kopie entsteht mit
dem `.backup`-Befehl von SQLite: Er liest nur und nimmt auch Daten mit, die noch nicht
in die Hauptdatei geschrieben sind. Pi-Ager läuft dabei normal weiter.

Benutzer und Hostname unten an deinen Schrank anpassen (Pi-Ager-Standard ist `pi`
und `pi-ager`):

```sh
# 1. Auf dem Schrank-Pi die Kopie anlegen
ssh -t pi@pi-ager.local \
  'sudo sqlite3 /var/www/config/pi-ager.sqlite3 ".backup /tmp/pi-ager-kopie.sqlite3" \
   && sudo chmod 644 /tmp/pi-ager-kopie.sqlite3'

# 2. Auf den Mac holen
mkdir -p ~/ReifeOS-Daten
scp pi@pi-ager.local:/tmp/pi-ager-kopie.sqlite3 ~/ReifeOS-Daten/pi-ager-$(date +%F).sqlite3

# 3. Kopie auf dem Schrank-Pi wieder löschen
ssh -t pi@pi-ager.local 'sudo rm /tmp/pi-ager-kopie.sqlite3'
```

Prüfen (SQLite ist auf dem Mac vorinstalliert, Datum im Dateinamen anpassen):

```sh
cd ~/ReifeOS-Daten
sqlite3 pi-ager-2026-12-21.sqlite3 "PRAGMA integrity_check;"
sqlite3 pi-ager-2026-12-21.sqlite3 \
  "SELECT count(*), datetime(min(last_change),'unixepoch'), datetime(max(last_change),'unixepoch') FROM all_sensors;"
```

Die erste Zeile muss `ok` ausgeben, die zweite die Zahl der Messwerte und den
Zeitraum.

Bis zum Vergleichstest in Schritt 2.12 in Pi-Ager bitte **nicht** auf „Statistik
löschen“ drücken, damit möglichst viel Verlauf zusammenkommt.

Die Datei gehört **nicht** ins Repository (`*.sqlite3` ist in `.gitignore`
ausgeschlossen), denn sie enthält Zugangsdaten im Klartext.

### Kopie ohne Zugangsdaten zum Weitergeben

Für den Import (Schritt 1.6) und den Vergleichstest wird eine Kopie gebraucht, die
auch Claude lesen darf. Diese Variante entfernt E-Mail-, Pushover-, Telegram-, MQTT-
und Backup-Zugangsdaten und überschreibt die gelöschten Stellen:

```sh
cd ~/ReifeOS-Daten
cp pi-ager-2026-12-21.sqlite3 pi-ager-ohne-zugangsdaten.sqlite3
sqlite3 pi-ager-ohne-zugangsdaten.sqlite3 "
  DELETE FROM config_email_server;
  DELETE FROM config_email_recipient;
  DELETE FROM config_pushover;
  DELETE FROM config_telegram;
  DELETE FROM config_mqtt;
  DELETE FROM config_nfs_backup;
  VACUUM;"
```

**Fertig, wenn:** Die Kopie liegt auf dem Mac und die Prüfung oben gibt `ok` aus.
