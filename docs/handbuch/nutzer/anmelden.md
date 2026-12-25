# Anmelden und zurechtfinden

## ReifeOS öffnen

Handy oder Computer müssen im selben Netz sein wie der Schrank. Dann im Browser öffnen:

```text
http://reifeos.local:8080
```

`reifeos` ist der Name des Pi. Hat er bei der Installation einen anderen bekommen, steht der
statt `reifeos` in der Adresse. Manche Android-Handys kennen Adressen mit `.local` nicht. Dann
hilft die Adresse aus Zahlen, die der Router anzeigt, zum Beispiel `http://192.168.178.57:8080`.
Steckt im Schrank ein Display, steht sie dort unter „Mehr“, mit einem QR-Code zum
Abfotografieren.

## Anmelden

Gibt es nur einen Benutzer, fragt ReifeOS nur nach dem Passwort. Ab dem zweiten fragt es auch
nach dem Benutzernamen, Groß- und Kleinschreibung sind dabei egal. Die Anmeldung hält 30 Tage
und verlängert sich mit jedem Öffnen.

Nach fünf falschen Passwörtern in Folge muss man eine Minute warten, danach nach jedem weiteren
doppelt so lange, höchstens 15 Minuten. Passwort vergessen? Ein Admin vergibt unter „Benutzer“
ein neues. Ist es das des einzigen Admins, geht es [direkt am
Pi](../admin/hilfe.md#passwort-vergessen).

## Die Seiten

Am Computer stehen alle Seiten links in der Leiste. Am Handy sind die wichtigsten unten, der
Rest steht unter „Mehr“. Die Glocke oben rechts führt zu den Ereignissen.

![ReifeOS am Handy: Übersicht, Verlauf, ein Reifeprogramm und „Mehr“](../bilder/handy.webp)

| Seite | Wofür |
| --- | --- |
| [Übersicht](uebersicht.md) | Der Schrank auf einen Blick |
| [Verlauf](verlauf.md) | Diagramme der letzten Stunde bis zu 30 Tagen |
| [Reifeprogramme](reifeprogramme.md) | Programme und Reifeprotokolle |
| [Waagen](waagen.md) | Gewicht und Zielgewicht |
| [Webcam](webcam.md) | Livebild und Timelapse |
| [Ereignisse](ereignisse.md) | Was passiert ist |
| [Regelung](regelung.md) | Alle Einstellungen der Regelung (User und Admin) |

„Hardware“, „Benachrichtigungen“, „System“ und „Benutzer“ sehen nur Admins. Sie stehen im
[zweiten Teil des Handbuchs](../README.md#für-admins).

## Als App aufs Handy

ReifeOS lässt sich wie eine App auf den Startbildschirm legen:

- **iPhone und iPad:** in Safari auf „Teilen“, dann „Zum Home-Bildschirm“.
- **Android:** in Chrome über das Menü mit den drei Punkten „Zum Startbildschirm hinzufügen“
  oder „App installieren“.

Als richtige App ohne Adresszeile und mit Nachrichten aufs Gerät läuft es nur, wenn ReifeOS über
eine https-Adresse geöffnet ist. Wie man die bekommt, steht unter [Zugriff von
unterwegs](../admin/fernzugriff.md).

## Hell, dunkel und Sprache

Am Computer unten links, am Handy unter „Mehr“:

- **Darstellung:** Hell, Dunkel oder Automatisch. Automatisch richtet sich nach dem Gerät.
- **Sprache:** Deutsch, Englisch und alle Sprachen, die ein Admin dazugeladen hat. Die Wahl gilt
  für diesen Browser. In welcher Sprache Benachrichtigungen kommen, stellt ein Admin unter
  [System](../admin/system.md#sprachen) ein.

## Mein Konto

Ein Klick auf den eigenen Namen (links unten, am Handy unter „Mehr“) öffnet „Mein Konto“. Dort
steht die eigene Rolle, und dort ändert man das eigene Passwort. In anderen Browsern wird man
dabei abgemeldet, in diesem bleibt man angemeldet.

## Das Handbuch in ReifeOS

Dieses Handbuch ist in ReifeOS eingebaut. Am Computer steht „Benutzerhandbuch“ links unten in der
Leiste, am Handy unter „Mehr“. Dort passt es zur installierten Version und ist auch ohne Internet
da, zum Beispiel im Hotspot des Pi. Ist die Oberfläche nicht auf Deutsch gestellt, erscheint es
auf Englisch.

## Was ist neu

Die Versionsnummer links unten, am Handy der Eintrag „Was ist neu“ unter „Mehr“, zeigt, was sich
von Version zu Version geändert hat.
