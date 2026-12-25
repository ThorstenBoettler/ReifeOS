# System

Die Seite „System“ kümmert sich um den Pi selbst. Zwei Themen haben eigene Kapitel:
[Backup](backup.md) und [Updates](updates.md).

## WLAN und Hotspot

<img src="../bilder/wlan.webp" alt="WLAN und Hotspot" width="620">

**WLAN wechseln:** „Nach WLANs suchen“, eines antippen, Passwort eingeben, „Verbinden“. Der Pi
wechselt eine Sekunde später, und die Seite verliert kurz die Verbindung. Kommt das neue WLAN
nicht innerhalb von 45 Sekunden zustande, kehrt der Pi in das alte zurück. Ein falsches Passwort
sperrt dich also nicht aus.

**Hotspot:** Das ist ein eigenes WLAN des Pi, für unterwegs oder als Notnagel. Hier legt man
Namen und Passwort fest. Findet der Pi zehn Minuten lang kein Netz, schaltet er ihn von selbst
ein. Dann mit dem Handy verbinden und `http://10.42.0.1` öffnen. Ist fünf Minuten niemand mehr
verbunden, versucht der Pi wieder sein WLAN.

Solange der Hotspot läuft, ist der Pi nicht im normalen WLAN. Backups auf ein NAS und
Nachrichten gehen dann nicht.

**Netzwerkkabel** funktioniert ohne Einstellung, wenn der Pi einen Anschluss dafür hat.

## Uhrzeit

Der Pi hat keine Uhr mit Batterie. Er holt sich die Zeit aus dem Internet. Ohne Internet, etwa
im Hotspot, stellt „Uhr nach diesem Gerät stellen“ sie nach dem Handy. Die Zeitzone wählt man
aus der Liste.

Die Regelung selbst hängt nicht an der Uhrzeit. Nur „Täglich ab Uhrzeit“ beim Licht, der Verlauf
und das automatische Backup brauchen die richtige.

## Sprachen

- **Systemsprache:** In ihr kommen Benachrichtigungen und das Protokoll. Die Sprache der
  Oberfläche wählt davon unabhängig jeder Browser für sich.
- **Weitere Sprachen:** Außer Deutsch und Englisch geht jede Sprache, zu der man eine
  Sprachdatei hochlädt. Sprache wählen, „Vorlage herunterladen“, die Texte übersetzen, von Hand
  oder mit einer KI, und die Datei hochladen. Was noch fehlt, erscheint auf Englisch und lässt
  sich mit „Fehlende Texte“ nachholen. Ausführlich steht das unter [Sprachdatei: ReifeOS in
  weiteren Sprachen](../../sprachdatei.md).

Dieses Handbuch gibt es auf Deutsch und Englisch. Das Display am Schrank spricht nur Deutsch.

## Neustart und Herunterfahren

- **Neu starten** dauert etwa eine Minute. So lange sind alle Geräte aus. Ein laufendes
  Reifeprogramm macht danach weiter.
- **Herunterfahren** vor dem Trennen vom Strom benutzen, sonst kann die SD-Karte Schaden nehmen.
  Danach regelt nichts mehr, bis jemand den Strom aus- und wieder einschaltet.

## Über ReifeOS

Version, Laufzeit und die Beschreibung der Schnittstelle (API) für alle, die ReifeOS mit eigenen
Programmen verbinden wollen.
