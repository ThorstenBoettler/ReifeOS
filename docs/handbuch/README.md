# Benutzerhandbuch

ReifeOS steuert einen selbstgebauten Reifeschrank: Es hält Temperatur und Luftfeuchte, fährt
Reifeprogramme, wiegt die Ware, zeichnet alles auf und meldet sich, wenn etwas nicht stimmt.
Bedient wird es im Browser, am Computer oder am Handy, und mit dem Display am Schrank.

Das Handbuch hat zwei Teile. Der erste ist für alle, die mit dem Schrank arbeiten. Der zweite
ist für den, der ihn einrichtet und betreut.

![Die Übersicht am Computer](bilder/uebersicht.webp)

## Für Nutzer

| Kapitel | Worum es geht |
| --- | --- |
| [Anmelden und zurechtfinden](nutzer/anmelden.md) | Adresse, Anmeldung, Seiten, ReifeOS als App am Handy, Sprache, Passwort ändern |
| [Übersicht](nutzer/uebersicht.md) | Messwerte und Geräte ablesen, Sollwerte ändern, anhalten und starten |
| [Verlauf](nutzer/verlauf.md) | Diagramme lesen und vergrößern |
| [Reifeprogramme und Reifeprotokolle](nutzer/reifeprogramme.md) | Programme anlegen, starten, ändern, weitergeben und das Protokoll als PDF |
| [Waagen und Zielgewicht](nutzer/waagen.md) | Gewichtsverlust verfolgen, Zielgewicht mit Datum, Tara |
| [Webcam und Timelapse](nutzer/webcam.md) | Livebild, Licht, Zeitraffer der Reifung |
| [Ereignisse](nutzer/ereignisse.md) | Alarme und Meldungen ansehen und abhaken |
| [Regelung](nutzer/regelung.md) | Betriebsarten, Lüfter, Schaltpunkte, Licht, Abtauen, Grenzwerte |
| [Display am Schrank](nutzer/display.md) | Bedienen ohne Handy |

## Für Admins

| Kapitel | Worum es geht |
| --- | --- |
| [Installation](admin/installation.md) | SD-Karte schreiben (Windows, macOS, Linux), erster Start, WLAN, erste Einstellungen |
| [Hardware](admin/hardware.md) | Anschlüsse, verbaute Komponenten, Fühler, Türschalter, Display, Demo-Modus |
| [Waagen kalibrieren](admin/waagen-kalibrieren.md) | Mit einem bekannten Gewicht, in drei Schritten |
| [Benachrichtigungen](admin/benachrichtigungen.md) | Browser-Push, E-Mail, Pushover, Telegram, WhatsApp, MQTT und Summer |
| [System](admin/system.md) | WLAN, Hotspot, Uhrzeit, Sprachen, Neustart |
| [Backup](admin/backup.md) | Auf ein NAS sichern, automatisch oder von Hand, und wieder einspielen |
| [Updates](admin/updates.md) | Neue Versionen im Browser einspielen |
| [Benutzer und Rollen](admin/benutzer.md) | Wer sich anmelden darf und was er darf |
| [Zugriff von unterwegs](admin/fernzugriff.md) | HTTPS über einen Reverse-Proxy |
| [Umstieg von Pi-Ager](admin/umstieg-von-pi-ager.md) | Programme, Einstellungen und Verlauf mitnehmen |
| [Hilfe bei Problemen](admin/hilfe.md) | Passwort vergessen, nicht erreichbar, sicherer Zustand, Fehlersuche |

## Wer was darf

Jeder Benutzer hat eine Rolle. Was die eigene Rolle nicht darf, zeigt ReifeOS gar nicht erst an.

| Rolle | Was sie darf |
| --- | --- |
| **Viewer** | Zusehen: Übersicht, Verlauf, Programme, Protokolle, Waagen, Webcam, Ereignisse |
| **User** | Dazu den Schrank bedienen: anhalten und starten, Regelung und Sollwerte, Reifeprogramme, Licht, Tara, Zielgewicht, Timelapse, Ereignisse abhaken |
| **Admin** | Alles, auch Hardware, Benachrichtigungen, System, Backup, Updates und Benutzer |

Solange es nur einen Benutzer gibt, ist er Admin. Das Display am Schrank fragt nach keinem
Benutzer: Wer davor steht, kann es bedienen.

## Zwei Dinge vorab

- **Dein Schrank, deine Verantwortung.** ReifeOS regelt und meldet, aber es ersetzt nicht den
  Blick in den Schrank. Welche Temperatur, Feuchte und Dauer ein Stück braucht, sagt dein
  Rezept. Die Werte in den Bildern sind Beispiele und keine Empfehlung.
- **230 Volt.** Kühlung, Heizung und Lüfter hängen an Netzspannung. Arbeiten daran gehören in
  die Hände von jemandem, der das gelernt hat.

Wie ReifeOS innen aufgebaut ist, steht nicht hier, sondern in der [Dokumentation des
Projekts](../../README.md).
