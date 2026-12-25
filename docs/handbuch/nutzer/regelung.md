# Regelung

Die Seite „Regelung“ enthält alles, wonach ReifeOS den Schrank steuert. Für den Alltag reicht
[„Sollwerte ändern“ in der Übersicht](uebersicht.md#sollwerte-ändern). Hier geht es um die
Feinheiten. Viewer sehen diese Seite nicht.

<img src="../bilder/regelung.webp" alt="Die Seite „Regelung“ mit einer noch nicht gespeicherten Änderung" width="640">

Was geändert, aber noch nicht gespeichert ist, steht unten in einer Leiste. „Speichern“
übernimmt es sofort, ohne Neustart. „Verwerfen“ holt die alten Werte zurück. Unter jedem Feld,
das eine Erklärung braucht, steht eine.

## Zum ersten Mal einrichten

Auf einem frisch installierten Pi sind alle Geräte aus, bis die Regelung eingerichtet ist. Zu
jedem Abschnitt gibt es dafür den Knopf „Mit Standardwerten einrichten“. Das sind die Werte
eines neuen Pi-Ager: Automatik mit Be- und Entfeuchtung, 20 °C, 80 %.

Bitte danach durchsehen, bevor Ware in den Schrank kommt:

- **UV-Licht und Umluft** laufen nach den Standardwerten dauernd.
- **Grenzwerte** stehen auf 0 °C und 35 °C. Das ist weit weg von jeder Reifung. Besser ein paar
  Grad unter und über dem eigenen Sollwert.

## Betriebsart und Sollwerte

| Betriebsart | Kühlen | Heizen | Befeuchten | Entfeuchten |
| --- | :---: | :---: | :---: | :---: |
| Kühlen | ja | nein | nein | nein |
| Kühlen mit Befeuchtung | ja | nein | ja | nein |
| Heizen mit Befeuchtung | nein | ja | ja | nein |
| Automatik mit Befeuchtung | ja | ja | ja | nein |
| Automatik mit Be- und Entfeuchtung | ja | ja | ja | ja |

Die Solltemperatur geht von -11 bis 70 °C, die Soll-Luftfeuchte von 0 bis 95 %. In der
Betriebsart „Kühlen“ wird die Feuchte nur angezeigt, nicht geregelt.

Läuft ein Reifeprogramm, stellt es Betriebsart, Sollwerte und die Zeiten von Umluft und Abluft
beim nächsten Phasenwechsel wieder nach seinem Plan ein. Beim Speichern lässt sich die Änderung
auch in die laufende Phase übernehmen.

## Umluft und Abluft

Beide Lüfter laufen im Takt: eine Zeit an, eine Zeit Pause. Pause 0 heißt dauernd an, Laufzeit 0
heißt aus.

Die Umluft läuft unabhängig vom Takt immer mit, wenn gekühlt, geheizt oder befeuchtet wird. Die
Abluft springt zusätzlich an, wenn entfeuchtet werden soll.

## Schaltpunkte

Ein Gerät schaltet nicht genau am Sollwert, sondern mit Abstand darüber und darunter. Sonst
würde es ständig an- und ausgehen. Dieser Abstand heißt Hysterese.

Ein Beispiel mit den Standardwerten: Soll 16 °C, Primäre Hysterese 1,6 °C, Kühl-Offset 0,5 °C.
Die Kühlung geht bei 17,3 °C an und bei 15,7 °C wieder aus. Die Hysterese teilt sich also je zur
Hälfte nach oben und unten auf, und der Offset verschiebt beide Punkte.

- **Primäre Hysterese:** für den Kühler, bei „Heizen mit Befeuchtung“ für die Heizung.
- **Sekundäre Hysterese:** für die Heizung in den beiden Automatik-Betriebsarten. Ist es draußen
  kälter als der Sollwert, tauschen Kühler und Heizung die Rollen. Das braucht einen
  Außenfühler.
- **Hysterese Befeuchter und Entfeuchter:** dasselbe für die Feuchte.
- **Offsets je Solltemperatur:** Jeder Schrank kühlt nach und heizt nach. In den Tabellen lässt
  sich das je Solltemperatur ausgleichen. Dort steht auch, wie lange der Befeuchter nach dem
  Kühlen wartet und wie lange der Entfeuchter nachläuft.

Pendelt die Temperatur zu weit, die Primäre Hysterese verkleinern. Schaltet der Kompressor
dadurch zu oft, wieder vergrößern. Immer nur einen Wert ändern und einen Tag lang im
[Verlauf](verlauf.md) ansehen, was passiert.

## Entfeuchten und Außenluft

- **Entfeuchten mit:** nur Abluft, Abluft mit Entfeuchter oder nur Entfeuchter.
- **Außenluft vor dem Lüften prüfen:** Die Abluft läuft nur, wenn die Luft draußen trockener ist
  als im Schrank. Verglichen wird, wie viel Wasser wirklich in der Luft ist, in Gramm je
  Kubikmeter. Das braucht einen Außenfühler.

## Kühlung

Die „Einschaltverzögerung Kühler“ hält den Kompressor nach dem Ausschalten eine Weile aus,
üblich ist eine Minute. Das schont ihn, bitte nicht auf 0 stellen.

**Kompressor prüfen** braucht einen Stromsensor an seiner Zuleitung. ReifeOS meldet dann, wenn
der Kompressor laufen soll, aber keinen Strom zieht, und auch, wenn er läuft, obwohl er aus sein
müsste.

## Abtauen

Unter etwa 8 °C bildet sich Eis am Verdampfer. ReifeOS taut deshalb in festen Abständen ab:
Kühlung aus, Heizung an, bis es im Schrank ein paar Grad wärmer ist als der Sollwert. Standard
ist alle 6 Stunden, bis 4 °C über Soll, und nur bei Sollwerten unter 8 °C.

Im Verlauf sieht man das als regelmäßige Zacken. Das ist normal.

## Licht und UV-Licht

Beide kennen drei Arten: „Aus“, „Im Wechsel“ (eine Zeit an, eine Zeit Pause) und „Täglich ab
Uhrzeit“ für eine bestimmte Dauer. „UV-Licht freigegeben“ schaltet das UV-Licht vorübergehend
ab, ohne die Zeiten zu ändern. Auf Wunsch läuft die Umluft mit, solange es brennt.

UV-Licht schadet Augen und Haut. Ein Türkontakt kann es beim Öffnen ausschalten, siehe
[Schalter](../admin/hardware.md#türschalter).

## Überwachung

| Einstellung | Wirkung |
| --- | --- |
| Temperatur Grenzwert tief und hoch | Darunter oder darüber gibt es Alarm. Verglichen wird der Mittelwert der letzten 40 Minuten, damit eine offene Tür keinen Alarm auslöst. |
| Hysterese der Grenzwerte | So weit muss die Temperatur zurück sein, bevor ein neuer Alarm kommt |
| Befeuchter überwachen | Warnt, wenn die Feuchte zu niedrig bleibt, obwohl befeuchtet wird. Meist ist der Wassertank leer. |
| Raspberry Pi herunterfahren, wenn die Batterie fast leer ist | Nur mit einer USV, die das meldet |

Ein Alarm steht immer unter [Ereignisse](ereignisse.md). Damit er auch aufs Handy kommt, muss
ein Admin die [Benachrichtigungen](../admin/benachrichtigungen.md) einrichten.
