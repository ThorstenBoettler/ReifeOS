# ReifeOS-Image

Ein fertiges SD-Karten-Image: Raspberry Pi OS Lite (64 Bit) mit vorinstalliertem ReifeOS
(Schritt 5.1). Karte beschreiben, einstecken, einschalten, im Browser das Passwort setzen.

## Wie es gebaut wird

GitHub Actions baut das Image (`.github/workflows/image.yml`), von Hand über
*Actions → Image → Run workflow*, bei jeder Änderung in `image/` und für jede Version: Der
Workflow *Release* (`.github/workflows/release.yml`) ruft ihn zum Tag `v*` auf und legt das
Image mit Prüfsumme und Imager-Datei zum Release. Ein Bau dauert etwa 10 Minuten.

Statt eines eigenen Betriebssystem-Baus mit pi-gen nimmt `build.sh` das offizielle
Raspberry Pi OS Lite und installiert ReifeOS hinein, genau wie `backend/deploy/install.sh`
es auf einem laufenden Pi tut:

- Raspberry Pi OS Lite (64 Bit) laden und die Prüfsumme prüfen. Welche Ausgabe, steht in
  `raspios.conf` (leer = die neueste).
- Das Image um 1 GB vergrößern und in einer chroot-Umgebung `install.sh --image`
  ausführen: Benutzer `reifeos`, Python-Umgebung, Dienste, Protokoll und Hardware-Wächter.
  Gestartet wird dabei nichts, das macht systemd beim ersten Einschalten.
- `config.txt`: dieselben Busse wie Pi-Ager (`config.txt` hier im Ordner), die serielle
  Konsole aus, damit die UART frei fürs Display ist.
- Hostname `reifeos`, der Dienst arbeitet mit echter Hardware statt Simulator. Was im
  Schrank verbaut ist, wird danach im Browser eingestellt (*Hardware → Verbaute
  Komponenten im Reifeschrank*).

Vorteil gegenüber pi-gen: Das Image bleibt so nah an Raspberry Pi OS, wie es geht, und
behält dessen Einrichtung beim ersten Start (cloud-init). Damit stellt der Raspberry Pi
Imager wie gewohnt Benutzer, SSH, WLAN und Zeitzone ein.

Am Linux-PC geht der Bau auch von Hand, als root und mit `qemu-user-binfmt` (bis Debian 12
und Ubuntu 24.04 `qemu-user-static`), `parted`, `e2fsprogs`, `xz-utils` (und `zerofree`,
dann wird das Image kleiner):

```sh
npm --prefix frontend ci && npm --prefix frontend run build
uv build --wheel --out-dir dist backend
uv export --project backend --frozen --no-dev --no-emit-project \
    --format requirements.txt --output-file dist/requirements.txt
sudo image/build.sh dist out
```

## SD-Karte beschreiben

Der Raspberry Pi Imager (ab Version 2) bietet bei einem eigenen Image seine Einstellungen
(Benutzer, WLAN, SSH) nur an, wenn er es über eine `.rpi-imager-manifest`-Datei öffnet.

**Aus einem Release (der normale Weg):**

1. Bei GitHub unter *Releases* die gewünschte Version öffnen und bei *Assets* nur
   `reifeos-<version>-raspios-arm64.rpi-imager-manifest` herunterladen.
2. Die Datei doppelklicken. Der Imager öffnet sich mit ReifeOS in der Liste der
   Betriebssysteme und lädt das Image beim Schreiben selbst aus dem Release (gut 550 MB),
   samt Prüfsumme.

Das Image (`.img.xz`) und seine Prüfsumme (`.img.xz.sha256`) liegen auch einzeln im Release,
zum Archivieren oder für andere Programme.

**Aus einem Bau ohne Release** (*Actions → Image*, zum Beispiel für einen Pull Request):

1. Den Bau öffnen und unten bei *Artifacts* `reifeos-image` laden, die ZIP-Datei auspacken.
   Darin liegen das Image, seine Prüfsumme, die Imager-Datei und `imager-manifest.py`.
2. Im ausgepackten Ordner einmal `python3 imager-manifest.py` ausführen. Das Skript trägt
   den vollen Pfad zum Image in die Imager-Datei ein, ohne ihn findet der Imager es nicht.
3. Die `.rpi-imager-manifest`-Datei doppelklicken.

**Dann, in beiden Fällen:**

1. Gerät wählen (*Raspberry Pi Zero 2 W* im Schrank, *Raspberry Pi 4* als Test-Pi),
   ReifeOS und die SD-Karte. Bei den Einstellungen:
   - Hostname nach Wahl, ohne Angabe heißt der Pi `reifeos`
   - Benutzername und Passwort nach Wahl, aber **nicht** `reifeos`: Unter diesem Namen
     läuft der Dienst als Systembenutzer ohne Login.
   - WLAN mit Land `DE`, Zeitzone `Europe/Berlin`. Das WLAN darf auch fehlen, dann hilft
     der Einrichtungs-Hotspot (unten).
   - SSH nach Bedarf
   - I2C, SPI und die serielle Schnittstelle **nicht** einschalten, falls der Imager sie
     anbietet: Das Image stellt die Busse selbst ein, und der Standard-I2C-Bus läge auf
     GPIO 3, der Heizung.
2. Karte in den Pi, einschalten. Der erste Start dauert ein paar Minuten (die Karte wird
   auf volle Größe gebracht, Benutzer und WLAN eingerichtet), dann ist ReifeOS unter
   `http://<hostname>.local:8080` erreichbar und fragt nach dem Passwort für die
   Oberfläche.

## Ohne WLAN: der Einrichtungs-Hotspot

Findet der Pi 90 Sekunden lang kein Netz und hat ReifeOS noch kein Passwort, öffnet er den
Hotspot „ReifeOS-Einrichtung“ ohne Passwort. Mit dem Handy einwählen: Es zeigt ReifeOS von
selbst an (wie bei einem Hotel-WLAN), sonst `http://10.42.0.1` öffnen. Dort das Passwort
festlegen, danach führt ein Assistent durch den Notfall-Hotspot (mit Passwort, kommt nach
10 Minuten ohne Netz) und das WLAN. Klappt das WLAN nicht, ist der Einrichtungs-Hotspot nach
etwa einer Minute wieder da.

Ist das Passwort gesetzt, kommt der offene Hotspot nicht wieder, nur noch der Notfall-Hotspot.
Abschalten lässt sich beides in `/etc/reifeos/reifeos.toml` mit `[network]`
`auto_hotspot = false`.

## Eine feste Ausgabe von Raspberry Pi OS

Jeder Bau schreibt ins Protokoll, auf welcher Ausgabe er beruht (`==> Grundlage: ...` und
`==> Prüfsumme: ...`), und auf dem Pi steht es in `/etc/reifeos/image`. Für einen festen
Stand beide Werte in `raspios.conf` eintragen. Die Datei für den Imager entsteht nur,
solange diese Ausgabe noch in der Liste des Imager steht (meist die neueste).
