# Hilfe bei Problemen

## ReifeOS ist nicht erreichbar

Der Reihe nach:

1. **Leuchtet der Pi?** Nach dem Einschalten ein paar Minuten warten.
2. **Selbes Netz?** Handy oder Computer müssen im selben WLAN sein wie der Pi, nicht im
   Gäste-WLAN.
3. **Adresse vollständig?** `http://reifeos.local:8080`, mit `http` (ohne s) und `:8080` am
   Ende.
4. **Statt `.local` die Zahlen nehmen.** Die IP-Adresse steht im Router und am
   [Display](../nutzer/display.md) unter „Mehr“.
5. **Hotspot?** Findet der Pi sein WLAN nicht, macht er nach zehn Minuten den Notfall-Hotspot
   auf, wenn einer eingerichtet ist. Vor der ersten Einrichtung heißt er „ReifeOS-Einrichtung“
   und kommt nach 90 Sekunden. Verbinden und `http://10.42.0.1` öffnen.
6. **Strom aus und wieder an.** Ein laufendes Reifeprogramm macht danach weiter.
7. **Monitor und Tastatur** am Pi anschließen und wie unten [im Protokoll
   nachsehen](#das-protokoll).

Der Schrank regelt weiter, auch wenn das WLAN weg ist.

## Passwort vergessen

Ein anderer Admin vergibt unter „Benutzer“ ein neues. Gibt es keinen, geht es auf dem Pi, mit
SSH oder mit Monitor und Tastatur:

```sh
sudo -u reifeos reifeos password
```

Bei mehreren Benutzern den Namen anhängen, zum Beispiel `sudo -u reifeos reifeos password Anna`.
Der Befehl fragt zweimal nach dem neuen Passwort. Einstellungen und Daten bleiben.

## Sicherer Zustand

„Alles aus (sicherer Zustand)“ heißt: Der Klimasensor hat dreimal hintereinander nicht
geantwortet, oder es kommen gar keine Messwerte mehr. Ohne Messwerte kann ReifeOS nicht regeln,
deshalb schaltet es lieber alles ab, als blind weiterzukühlen oder zu heizen.

- Kommen wieder Messwerte, geht es von selbst weiter.
- Kommt es immer wieder: Kabel und Stecker des Sensors prüfen, zum Test ein kurzes Kabel nehmen.
- Nach einem Tausch gegen einen anderen Typ den Sensor unter
  [Hardware](hardware.md#verbaute-komponenten) umstellen.
- Hängt Ware im Schrank, sie so lange anders kühlen.

## Häufige Fragen

| Was du siehst | Woran es meist liegt |
| --- | --- |
| Alle Geräte aus, „Angehalten“ | Jemand hat die Regelung angehalten. In der Übersicht oder am Display „Starten“. |
| Alle Geräte aus, „Keine Einstellungen“ | Die Regelung ist noch nicht [eingerichtet](../nutzer/regelung.md#zum-ersten-mal-einrichten). |
| Gelber Hinweis „Demo-Modus“ | Der [Demo-Modus](hardware.md#demo-modus) läuft, der echte Schrank ist aus. |
| Kühlung geht nicht an, obwohl es zu warm ist | Eine Minute warten, der Kompressor hat eine Pause. Sonst die [Schaltpunkte](../nutzer/regelung.md#schaltpunkte) ansehen: Er schaltet erst über dem Sollwert ein. |
| Temperatur schwankt regelmäßig alle paar Stunden | Das [Abtauen](../nutzer/regelung.md#abtauen). Das ist normal. |
| Sollwerte haben sich von selbst geändert | Ein Reifeprogramm hat die nächste Phase begonnen. Unter „Ereignisse“ steht, wann. |
| Feuchte bleibt zu niedrig | Wassertank des Befeuchters leer, oder die Betriebsart ist „Kühlen“ |
| Feuchte bleibt zu hoch | Betriebsart ohne Entfeuchtung, oder die Luft draußen ist feuchter als im Schrank. Dann hilft nur ein Entfeuchter. |
| Außensensor fällt immer wieder aus | Batterie des MiThermometers oder zu weit weg. [Mehr dazu](hardware.md#mithermometer-als-außensensor) |
| Fleischfühler zeigt nichts | Kein Typ gewählt oder nicht eingesteckt, siehe [Hardware](hardware.md#fleischfühler) |
| Waage zeigt Unsinn | [Kalibrieren](waagen-kalibrieren.md) |
| „Keine Verbindung“ nur über die https-Adresse | Im Proxy fehlt [„Websockets Support“](fernzugriff.md#nginx-proxy-manager) |
| Display bleibt dunkel | Antippen. Sonst Kabel prüfen und unter [Hardware](hardware.md#display) nachsehen, ob es verbunden ist. |

## Das Protokoll

Unter „Ereignisse“ > „Protokoll“ steht, was ReifeOS mitschreibt. „Nur Warnungen und Fehler“
blendet den Rest aus, „Als Datei“ speichert es. Kommt man nicht mehr in die Oberfläche, geht es
auf dem Pi:

```sh
systemctl status reifeos                 # läuft der Dienst?
journalctl -u reifeos -n 100             # die letzten 100 Zeilen
journalctl -u reifeos -p warning         # nur Warnungen und Fehler
```

## Einen Fehler melden

Auf [GitHub unter „Issues“](https://github.com/ThorstenBoettler/ReifeOS/issues). Das hilft bei
der Suche:

- die Version (links unten in der Oberfläche),
- was du getan hast, was du erwartet hast und was stattdessen passiert ist,
- die Uhrzeit und das Protokoll als Datei.

Bitte vor dem Hochladen durchsehen: Im Protokoll können Namen von Benutzern und WLANs und
Adressen aus deinem Netz stehen. Issues sind öffentlich.
