# Regelung

[Technische Dokumentation](README.md) › Regelung

Die Regelung entscheidet nach jeder Messrunde, also alle zehn Sekunden, welche Relais an sein sollen.
Sie ist aus Pi-Ager übernommen und trifft bei gleichen Eingaben dieselben Entscheidungen. Der Code
steht in [`control/`](../../backend/src/reifeos/control), die bewussten Abweichungen stehen im
[Backend-README](../../backend/README.md#regelung).

## Reihenfolge in einem Durchlauf

```mermaid
flowchart TD
    A[neue Messwerte] --> B{Abtauen?}
    B -- ja --> C[Kühlung aus, Heizung an, Umluft nach Einstellung]
    B -- nein --> D[Klimaregelung: Kühlung, Heizung, Umluft]
    C --> E[Klimaregelung: Befeuchter, Entfeuchter, Abluft]
    D --> E
    E --> F[Timer: Umluft, Abluft, Licht, UV-Licht]
    F --> G[Stromprüfung des Kompressors]
    G --> H[Licht-Taste, dann Schalter am Schrank]
    H --> I[geänderte Relais schalten]
    I --> J[Überwachung: Grenzwerte, Befeuchter]
```

## Betriebsarten

| Nr. | Betriebsart | Kühlung | Heizung | Befeuchter | Entfeuchten |
| ---: | --- | :-: | :-: | :-: | :-: |
| 0 | Kühlen | ja | | | |
| 1 | Kühlen mit Befeuchtung | ja | | ja | |
| 2 | Heizen mit Befeuchtung | | ja | ja | |
| 3 | Automatik mit Befeuchtung | ja | ja | ja | |
| 4 | Automatik mit Be- und Entfeuchtung | ja | ja | ja | ja |

Die **Umluft** läuft immer mit, wenn Kühlung, Heizung oder Befeuchter an sind. In Betriebsart 4 wählt
man, womit entfeuchtet wird: nur Abluft, Abluft und Entfeuchter zusammen oder nur Entfeuchter.

## Temperatur

![Kurve der Temperatur zwischen den Schaltpunkten 13,3 °C und 11,7 °C, darunter die Zeiten, in denen die Kühlung läuft](bilder/zweipunktregelung.svg)

Kühlung und Heizung haben je einen Punkt zum Einschalten und einen zum Ausschalten. Dazwischen bleibt
das Relais, wie es ist. Die **Hysterese** ist der Abstand der beiden Punkte, der **Offset** verschiebt
beide zusammen. So gleicht man aus, dass die Temperatur nach dem Abschalten noch weiterläuft.

| Relais | geht an bei | geht aus bei | Beispiel: Sollwert 12 °C, Vorgaben |
| --- | --- | --- | --- |
| Kühlung | Sollwert + Hysterese Kühlung/2 + Offset | Sollwert − Hysterese Kühlung/2 + Offset | an ab 13,3 °C, aus ab 11,7 °C |
| Heizung, Betriebsart 2 | Sollwert − Hysterese Kühlung/2 + Offset | Sollwert + Hysterese Kühlung/2 + Offset | an ab 10,7 °C, aus ab 12,3 °C |
| Heizung, Betriebsart 3 und 4 | Sollwert − Hysterese Heizung/2 + Offset | Sollwert + Hysterese Heizung/2 + Offset, spätestens, wo die Kühlung angeht | an ab 9,0 °C, aus ab 13,3 °C |

- Vorgaben: Hysterese Kühlung 1,6 K, Hysterese Heizung 5 K, Offset 0,5 K für die Kühlung und −0,5 K
  für die Heizung.
- Ist es außerhalb des Schranks höchstens so warm wie der Sollwert, tauschen Kühlung und Heizung in
  Betriebsart 3 und 4 ihre Hysteresen: Dann hat die Heizung die Hauptarbeit und bekommt die enge. Das
  braucht einen Außensensor.
- **Einschaltverzögerung:** Nach dem Ausschalten bleibt der Kompressor mindestens 60 Sekunden aus
  (einstellbar), damit sich der Druck im Kältekreis ausgleicht. Das gilt auch nach jedem Start des
  Dienstes.

## Feuchte

| Gerät | geht an bei | geht aus bei | Beispiel: Sollwerte 12 °C und 80 %, Vorgaben |
| --- | --- | --- | --- |
| Befeuchter | Sollwert − Hysterese/2 + Offset | Sollwert + Hysterese/2 + Offset | an ab 78,5 %, aus ab 81,5 % |
| Entfeuchten (Betriebsart 4) | Sollwert + Hysterese/2 + Offset | Sollwert − Hysterese/2 + Offset | an ab 81 %, aus ab 79 % |

Dazu kommen einige Sonderregeln:

- **Sättigung:** Der Befeuchter schaltet spätestens 1 % unter der höchsten Feuchte ab, die die Luft im
  Schrank erreicht (Vorgabe 93 %).
- **Befeuchter-Sperre:** Während die Kühlung läuft und einige Minuten danach bleibt der Befeuchter aus.
  Sonst würde die Feuchte nur als Eis am Verdampfer landen.
- **Entfeuchter:** Er läuft nie zusammen mit dem Befeuchter und auf Wunsch einige Minuten nach.
- **Außenluft prüfen:** Mit Außensensor vergleicht die Regelung die absolute Feuchte in g/m³. Ist die
  Luft draußen mindestens so feucht wie drinnen, bleibt die Abluft aus, denn sie würde den Schrank nur
  feuchter machen. Erst wenn es draußen um 0,2 g/m³ trockener ist, gibt die Regelung sie wieder frei.

### Tabellen nach Temperatur

Offsets, Sperre und Nachlauf hängen von der Solltemperatur ab. Drei Tabellen legen sie für einige
Temperaturen fest, dazwischen und darüber hinaus rechnet ReifeOS linear. Die Vorgaben:

| Solltemperatur | 2 °C | 6 °C | 10 °C | 14 °C | 18 °C | 22 °C |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Offset Kühlung | 0,5 K | 0,5 K | 0,5 K | 0,5 K | 0,5 K | 0,5 K |
| Offset Heizung | −0,5 K | −0,5 K | −0,5 K | −0,5 K | −0,5 K | −0,5 K |
| Befeuchter: Offset | 9 % | 6 % | 2 % | −2 % | −2 % | −2 % |
| Befeuchter: Sperre nach der Kühlung | 0 min | 0 min | 0 min | 3 min | 4 min | 5 min |
| Entfeuchter: Offset | 0 % | 0 % | 0 % | 0 % | 0 % | 0 % |
| Entfeuchter: Nachlauf | 0 min | 0 min | 0 min | 0 min | 0 min | 0 min |

Welche Schaltpunkte gerade gelten, zeigt auf dem Pi `sudo -u reifeos reifeos climate`.

## Timer

Umluft, Abluft, Licht und UV-Licht haben eine Zeitsteuerung. Sie kommt zur Klimaregelung dazu: Will
einer von beiden ein Gerät an haben, ist es an.

- **Umluft und Abluft** laufen im Takt aus Laufzeit und Pause. Laufzeit 0 heißt immer aus, eine
  Laufzeit ohne Pause immer an. Beim Abtauen ruht der Takt der Umluft.
- **Licht und UV-Licht** sind aus, laufen im Takt oder gehen jeden Tag zu einer Uhrzeit für eine Dauer
  an.
- Das UV-Licht lässt sich pausieren. Auf Wunsch läuft die Umluft mit, solange es an ist.
- Der Schalter am Schrank, meist ein Türkontakt, kann das Licht einschalten und das UV-Licht
  ausschalten, solange er offen oder geschlossen ist.
- Die Licht-Taste am Display hält das Licht zehn Minuten an. Im Browser eingeschaltet bleibt es an, bis
  man es wieder ausschaltet.

Takte laufen auf einer Uhr, die niemand verstellen kann. Nur „täglich ab“ richtet sich nach der
Uhrzeit des Pi.

## Abtauen

Bei tiefen Sollwerten setzt der Verdampfer Eis an. Liegt der Sollwert unter 8 °C, taut der Schrank
deshalb alle sechs Stunden ab: Kühlung aus, Heizung an, Umluft nach Wunsch, bis es 4 K wärmer ist als
der Sollwert. So lange regelt die Klimaregelung diese drei Geräte nicht. Alle Werte lassen sich
einstellen. Beginn und Ende sind Ereignisse (`defrost_started`, `defrost_stopped`).

## Stromprüfung des Kompressors

Mit einem Stromsensor an der Zuleitung merkt ReifeOS, ob der Kompressor dem Relais folgt. Es urteilt
nach drei gleichen Durchläufen:

| Relais | Strom | Alarm | wahrscheinlich |
| --- | --- | --- | --- |
| an | höchstens 1 A | `compressor_not_running` | Kompressor, Anlauf oder Sicherung defekt |
| aus | über 1 A | `compressor_not_stopping` | Relais klebt |

Solange der Fehler anhält, wiederholt sich der Alarm alle 15 Minuten.

## Reifeprogramme

Ein Reifeprogramm besteht aus Phasen. Jede hat eine Dauer in Stunden und kann sieben Werte setzen:
Betriebsart, Temperatur, Feuchte sowie Laufzeit und Pause von Umluft und Abluft. Was eine Phase
nicht nennt, bleibt, wie es ist.

```mermaid
stateDiagram-v2
    [*] --> Läuft: gestartet, ab Phase und Stunde nach Wahl
    Läuft --> Läuft: Phase zu Ende, die nächste setzt ihre Werte
    Läuft --> Beendet: letzte Phase vorbei
    Läuft --> Angehalten: von Hand beendet oder Regelung angehalten
    Läuft --> Abgebrochen: Programm unbrauchbar
    Beendet --> [*]
    Angehalten --> [*]
    Abgebrochen --> [*]
```

- Beim Wechsel schreibt der Dienst die Werte der Phase in die normalen Einstellungen und meldet ein
  Ereignis mit alten und neuen Werten. Nach dem Ende gelten die der letzten Phase weiter.
- Es läuft höchstens ein Programm. Das stellt die Datenbank sicher.
- Der Lauf hat eine eigene Kopie der Phasen. Wer das Programm im Editor ändert, während es läuft,
  ändert auch den Lauf: Er bleibt in derselben Phase mit derselben Zeit.
- Der Stand wird jede Stunde und beim Beenden gespeichert. Nach einem Neustart oder Stromausfall geht
  es dort weiter. Die Zeit, in der der Pi aus war, zählt nicht mit.
- Wer während eines Programms die Sollwerte ändert, kann sie zugleich in die laufende Phase
  schreiben. Sonst überschreibt sie die nächste Phase.

Zum Weitergeben gibt es die [ReifeOS-Datei](../reifeprogramm-datei.md), zu jedem Lauf ein
Reifeprotokoll als PDF.

## Überwachung

| Prüfung | Ereignis | Vorgabe |
| --- | --- | --- |
| Temperatur außerhalb der Grenzen, im Mittel der letzten 40 Minuten | `temperature_low`, `temperature_high` | 0 °C und 35 °C, wieder ab 3 K Abstand |
| Befeuchter ohne Wirkung: Feuchte bleibt zu weit unter dem Sollwert | `humidifier_failure` | aus; sonst 10 % für 10 Minuten |
| USV meldet schwachen Akku, dreimal hintereinander | `ups_battery_low`, `ups_battery_ok` | nur melden, Herunterfahren auf Wunsch |
| Netzwächter meldet Stromausfall | `power_failed`, `power_restored` | immer |
| Schalter bewegt | `switch_opened`, `switch_closed` | immer |
| Sensor ausgefallen | `sensor_failed`, `sensor_recovered` | nach drei Fehlern |
| Zielgewicht einer Waage erreicht | `weight_goal_reached` | einmal je Ziel |

Ist die Regelung angehalten, ruhen die Grenzwerte und die Prüfung des Befeuchters. Zu jedem dieser
Ereignisse lässt sich einstellen, welcher Kanal es meldet und ob der Summer spielt.

## Zielgewicht

Zu jeder Waage lässt sich ein Zielgewicht eingeben. ReifeOS sagt voraus, wann es erreicht ist. Weil
das Wasser einen immer längeren Weg nach außen hat, wächst der Verlust mit der Wurzel der Zeit. Die
Vorhersage legt eine Gerade über diese Wurzel durch die letzten drei Tage. Genauigkeit, Grenzen und
Rechenweg stehen im [Backend-README](../../backend/README.md#waagen).

## Woher wir wissen, dass es stimmt

- **Tests gegen das Original:** Pi-Agers Code liegt unverändert in `backend/tests/piager_*_reference.py`.
  Die Tests füttern beide mit denselben Eingaben, in jeder Betriebsart, mit Timern, beim Abtauen und
  mit defektem Kompressor, und vergleichen jede Entscheidung.
- **Vergleich mit echten Daten:** `reifeos compare-piager` spielt die Aufzeichnung eines Pi-Ager-Schranks
  durch die Regelung und erklärt jeden Unterschied ([Vergleichstest](../vergleichstest.md)).
- **Simulator:** Der [simulierte Schrank](hardware.md#simulator) löst jeden Alarm ohne echte Teile aus.
