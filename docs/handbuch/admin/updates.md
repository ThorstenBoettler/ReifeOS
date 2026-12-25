# Updates

Neue Versionen kommen über das Internet direkt auf den Pi, ohne neue SD-Karte.

<img src="../bilder/update.webp" alt="Ein Update steht bereit" width="620">

ReifeOS sieht einmal am Tag nach. Mit „Neue ReifeOS-Version“ unter
[Benachrichtigungen](benachrichtigungen.md) kommt dazu eine Nachricht. Von Hand geht es mit
„Nach Updates suchen“.

## Einspielen

1. Unter „System“ > „Update“ lesen, was neu ist.
2. „Auf … aktualisieren“ und bestätigen.
3. Warten. Zum Schluss lädt sich die Seite neu.

Das Laden und Vorbereiten dauert einige Minuten, die Regelung läuft dabei weiter. Nur beim
Umschalten pausiert sie ein bis zwei Minuten, und alle Geräte sind so lange aus. Ein laufendes
Reifeprogramm macht danach weiter.

**Wenn etwas schiefgeht,** kehrt der Pi von selbst zur alten Version zurück, mit den Daten von
vor dem Update. Unter „Ereignisse“ steht dann „Update zurückgenommen“ und warum.

Ein [Backup](backup.md) vor einem Update ist trotzdem nie verkehrt.

## Auf dem Pi

Wer lieber mit SSH arbeitet oder kein Internet am Schrank hat:

```sh
reifeos update check                    # was ist die neueste Version?
sudo reifeos update install             # einspielen und zusehen
sudo reifeos update install --file reifeos-<Version>-update.tar.gz   # aus einer Datei, ohne Internet
```

Die Datei für den letzten Befehl liegt bei jeder [Version auf
GitHub](https://github.com/ThorstenBoettler/ReifeOS/releases) unter „Assets“.

Updates für das Betriebssystem des Pi gehören nicht dazu. Die kommen wie bei jedem Raspberry Pi
mit `sudo apt update && sudo apt full-upgrade`, am besten, wenn der Schrank leer ist.
