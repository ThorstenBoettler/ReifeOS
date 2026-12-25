# Installation

Von der leeren SD-Karte bis zum laufenden Schrank. Einen Linux-Befehl braucht es dafür nicht.

## Was du brauchst

- **Raspberry Pi Zero 2 W.** Dafür ist ReifeOS gebaut. Es läuft auch auf einem Raspberry Pi 4.
- **SD-Karte** ab 16 GB, gern eine Markenkarte: Sie schreibt rund um die Uhr.
- **Netzteil** passend zum Pi.
- **Klimasensor und Relais,** angeschlossen wie unter [Hardware](hardware.md#anschlüsse)
  beschrieben. Wer einen Schrank mit Pi-Ager hat, muss nichts umbauen. Einzige Ausnahme: Die
  alten Klimasensoren DHT11, DHT22 und SHT75 kennt ReifeOS nicht.
- **Computer mit SD-Kartenleser,** Windows, macOS oder Linux.

Steckt im Pi bisher Pi-Ager, nimm eine zweite Karte. Mit der alten kommst du jederzeit zurück.
Mehr dazu unter [Umstieg von Pi-Ager](umstieg-von-pi-ager.md).

## SD-Karte schreiben

Das geht mit dem Raspberry Pi Imager. Eine kleine Datei aus dem Release sagt ihm, wo ReifeOS
liegt. Das eigentliche Image lädt er selbst.

### 1. Imager installieren

Den [Raspberry Pi Imager](https://www.raspberrypi.com/software/) installieren, Version 2 oder
neuer. Unter Windows braucht er Windows 10 (ab Version 1703) oder Windows 11.

### 2. Datei von ReifeOS laden

Auf der [Seite der neuesten
Version](https://github.com/ThorstenBoettler/ReifeOS/releases/latest) unter „Assets“ nur diese
eine Datei herunterladen:

```text
reifeos-<Version>-raspios-arm64.rpi-imager-manifest
```

Das Image daneben (`.img.xz`, über 500 MB) brauchst du nicht.

### 3. Datei doppelklicken

Der Imager öffnet sich und hat ReifeOS in seiner Liste der Betriebssysteme. **Unter Windows geht
das genauso wie unter macOS und Linux:** Der Imager meldet die Dateiendung bei seiner
Installation an.

Öffnet sich nichts oder fragt der Computer nach einem Programm, den Imager von Hand starten und
ihm die Datei zeigen:

1. unten links „Einstellungen“ öffnen,
2. bei „Image Repository“ auf „Bearbeiten“,
3. „Eigene Datei verwenden“ und die heruntergeladene Datei auswählen,
4. „Anwenden & Neu starten“.

### 4. Einstellen und schreiben

1. Als Gerät deinen Pi wählen, als Betriebssystem ReifeOS, als Speicher die SD-Karte. **Alles,
   was auf der Karte ist, wird gelöscht.** Bitte genau hinsehen, dass es die richtige ist.
2. Bei „Anpassung“ eintragen:

   | Feld | Wert |
   | --- | --- |
   | Hostname | Nach Wahl. Ohne Angabe heißt der Pi `reifeos`. |
   | Lokalisierung | Deine Zeitzone, zum Beispiel `Europe/Berlin` |
   | Benutzer | Name und Passwort für den Pi selbst, **nicht** `reifeos`. Diesen Namen braucht der Dienst. |
   | WLAN | Name und Passwort deines WLANs, Land `DE`. Darf auch leer bleiben, siehe [unten](#ohne-wlan-der-einrichtungs-hotspot). |
   | Fernzugriff | SSH einschalten ist praktisch für die [Fehlersuche](hilfe.md), aber nicht nötig |
   | Schnittstellen | **Nichts einschalten.** I2C, SPI und die serielle Schnittstelle stellt ReifeOS selbst ein. Von Hand eingeschaltet, käme sich I2C mit dem Relais der Heizung in die Quere. |

3. „Schreiben“ und bestätigen. Der Imager lädt das Image, schreibt es und prüft es. Das dauert
   ein paar Minuten.

Der Zero 2 W kann nur WLAN mit 2,4 GHz.

## Erster Start

1. Karte in den Pi, Strom an. Beim ersten Mal dauert es ein paar Minuten.
2. Im Browser `http://reifeos.local:8080` öffnen, mit deinem Hostnamen statt `reifeos`, falls du
   einen vergeben hast.
3. Passwort festlegen, mindestens 8 Zeichen. Es gehört dem ersten Benutzer, dem Admin.

Findet der Browser die Adresse nicht, hilft [diese
Liste](hilfe.md#reifeos-ist-nicht-erreichbar).

## Ohne WLAN: der Einrichtungs-Hotspot

Hat der Pi kein WLAN bekommen, macht er nach etwa 90 Sekunden ein eigenes auf. So geht die
Einrichtung komplett mit dem Handy:

1. Am Handy mit dem WLAN **ReifeOS-Einrichtung** verbinden, es hat kein Passwort. Meldet das
   Handy „kein Internet“, trotzdem verbunden bleiben.
2. ReifeOS öffnet sich meist von selbst, wie die Anmeldeseite in einem Hotel. Sonst im Browser
   `http://10.42.0.1` öffnen.
3. Passwort festlegen, dann führt der Assistent durch den Rest.

![Die Einrichtung am Handy: Passwort, Notfall-Hotspot, WLAN, fertig](../bilder/einrichtung.webp)

Der **Notfall-Hotspot** ist ein zweites WLAN mit eigenem Passwort. Er kommt später von selbst,
wenn der Pi zehn Minuten lang kein Netz findet, etwa nach einem neuen Router. Es lohnt sich, ihn
einzurichten. Den offenen Einrichtungs-Hotspot gibt es nach der Einrichtung nicht mehr.

Klappt das WLAN nicht, zum Beispiel wegen eines Tippfehlers im Passwort, ist der
Einrichtungs-Hotspot nach etwa einer Minute wieder da.

## Den Schrank einrichten

Jetzt läuft ReifeOS, weiß aber noch nichts über deinen Schrank. In dieser Reihenfolge geht es am
schnellsten:

1. **[Hardware](hardware.md#verbaute-komponenten):** eintragen, welche Sensoren, Fühler und
   Waagen eingebaut sind, dazu Display und Webcam.
2. **[Regelung](../nutzer/regelung.md#zum-ersten-mal-einrichten):** mit Standardwerten
   einrichten, Betriebsart und Sollwerte anpassen, Licht, UV-Licht und Grenzwerte durchsehen.
3. **Probelauf mit leerem Schrank:** In der [Übersicht](../nutzer/uebersicht.md) zusehen, ob die
   Geräte schalten, wie sie sollen. Am besten einen Tag lang.
4. **[Waagen kalibrieren](waagen-kalibrieren.md),** falls vorhanden.
5. **[Benachrichtigungen](benachrichtigungen.md):** Ein Alarm nützt nur, wenn ihn jemand
   bekommt.
6. **[Backup](backup.md)** auf ein NAS einrichten, wenn du eines hast.
7. **[Benutzer](benutzer.md)** für alle anlegen, die auch hineinschauen oder bedienen sollen.

## Ohne fertiges Image

ReifeOS lässt sich auch auf ein vorhandenes Raspberry Pi OS installieren. Das braucht einen
Computer mit den Entwicklungswerkzeugen und steht in der [Anleitung für
Entwickler](../../einrichtung.md).
