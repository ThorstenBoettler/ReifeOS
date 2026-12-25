# Benachrichtigungen

ReifeOS meldet sich, wenn etwas nicht stimmt oder fertig ist. Ohne eingerichteten Kanal steht
das nur unter [Ereignisse](../nutzer/ereignisse.md).

![Kanäle und welche Ereignisse wohin gehen](../bilder/benachrichtigungen.webp)

## So geht es

1. Oben bei „Kanäle“ einen Weg **einrichten**.
2. **„Test senden“** und nachsehen, ob die Nachricht ankommt.
3. Unten bei **„Welche Ereignisse wohin“** ankreuzen, was dieser Kanal bekommt, und speichern.
   Ohne Kreuz kommt nichts an.

Passwörter und Schlüssel bleiben auf dem Pi. Die Seite zeigt sie nicht wieder an.

## Die Kanäle

| Kanal | Was du brauchst |
| --- | --- |
| **Browser-Push** | Nachrichten direkt auf Handy oder Computer, ohne Konto. Braucht eine https-Adresse, siehe unten. |
| **E-Mail** | Den Postausgangsserver deines Anbieters, Benutzername und Passwort, bis zu zehn Empfänger |
| **Pushover** | User Key und API-Token von [pushover.net](https://pushover.net) |
| **Telegram** | Einen eigenen Bot (über @BotFather) und die ID des Chats |
| **WhatsApp** | Einen eigenen Server mit [OpenWA](https://github.com/rmyndharis/OpenWA) |
| **MQTT** | Einen Broker, zum Beispiel für ioBroker oder Home Assistant |

<img src="../bilder/email.webp" alt="E-Mail einrichten" width="380">

**E-Mail:** Viele Anbieter verlangen für fremde Programme ein eigenes App-Passwort. Klappt die
Anmeldung mit dem normalen Passwort nicht, dort danach suchen.

**Browser-Push:** Jedes Gerät schaltet man auf dem Gerät selbst ein, über „Einrichten“ und „Hier
einschalten“. Zwei Bedingungen kommen vom Browser und lassen sich nicht umgehen:

- ReifeOS muss über eine https-Adresse geöffnet sein, siehe [Zugriff von
  unterwegs](fernzugriff.md).
- Auf iPhone und iPad geht es nur in der App vom Home-Bildschirm.

**MQTT** bekommt alle Messwerte und alle Ereignisse, unabhängig von den Kreuzen. Die Topics
heißen wie bei Pi-Ager, vorhandene Auswertungen laufen also weiter.

## Was sich zu melden lohnt

Für den Anfang reichen die Alarme und der Strom:

- Temperatur zu niedrig, Temperatur zu hoch,
- Sensor ausgefallen, Alles aus (sicherer Zustand),
- Kompressor läuft nicht an (nur mit Stromsensor),
- Stromausfall und USV-Batterie schwach (nur mit USV),
- Backup gescheitert.

Dazu nach Geschmack: Nächste Phase, Reifeprogramm beendet, Zielgewicht erreicht, Neue
ReifeOS-Version.

Fällt der Strom oder das Internet ganz aus, kann der Pi nichts mehr schicken. Wer auch dann
Bescheid wissen will, überwacht den Pi von außen, zum Beispiel über MQTT (`…/status/online`).

## Summer

Ein Summer am Schrank kann bei jedem Ereignis piepen, mit einer Tonfolge nach Wahl. „kurz“ und
„lang“ gibt es schon, unter „Tonfolgen des Summers“ lassen sich eigene anlegen.

## Sprache

Nachrichten kommen in der Systemsprache. Die stellt man unter [System](system.md#sprachen) ein.
