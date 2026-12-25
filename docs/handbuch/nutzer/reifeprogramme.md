# Reifeprogramme und Reifeprotokolle

Ein Reifeprogramm ist eine Folge von Phasen, zum Beispiel Angären, Umröten, Reifen und Trocknen.
Jede Phase hat eine Dauer, eine Temperatur, eine Luftfeuchte und die Zeiten der Lüfter. ReifeOS
stellt den Schrank zu Beginn jeder Phase von selbst um.

![Ein Reifeprogramm mit fünf Phasen](../bilder/programme.webp)

Links stehen alle Programme, rechts das gewählte mit seinen Phasen. Am Handy kommt erst die
Liste und nach dem Antippen das Programm.

## Ein Programm anlegen

1. „Neues Programm“ wählen, Name und, wenn du magst, eine Beschreibung eintragen, etwa Kaliber
   und Starterkultur.
2. Mit „Phase hinzufügen“ die Phasen anlegen. Ein Klick auf eine Phase öffnet sie.
3. „Speichern“.

![Eine Phase zum Bearbeiten geöffnet](../bilder/phase.webp)

| Feld | Bedeutung |
| --- | --- |
| Phase | Ein Name, der später in der Übersicht und im Protokoll steht |
| Dauer | In Tagen oder Stunden |
| Temperatur, Luftfeuchte | Die Sollwerte dieser Phase |
| Umluft an, Umluft Pause | Wie lange der Umluft-Lüfter läuft und wie lange er dann pausiert |
| Abluft an, Abluft Pause | Dasselbe für den Abluft-Lüfter |
| Betriebsart | Was der Schrank darf: kühlen, heizen, be- und entfeuchten, siehe [Regelung](regelung.md#betriebsart-und-sollwerte) |

Was eine Phase leer lässt („wie davor“), bleibt so, wie es davor eingestellt war. Über das Menü
mit den drei Punkten lässt sich eine Phase verschieben, duplizieren und entfernen.

Ein vorhandenes Programm als Vorlage nehmen: „Duplizieren“ und die Kopie ändern.

## Starten

<img src="../bilder/programm-starten.webp" alt="Der Dialog zum Starten eines Programms" width="400">

„Starten“ fragt, ab welcher Phase und ab welcher Stunde es losgeht. Normalerweise ist das Phase
1, Stunde 1. Hängt die Ware schon eine Weile, steigt man weiter hinten ein.

Es läuft immer nur ein Programm. Startet man ein zweites, endet das erste. Der Dialog sagt das
vorher.

## Während es läuft

- Die [Übersicht](uebersicht.md) zeigt Tag, Phase, nächsten Wechsel und das Ende.
- **Ändern geht auch mittendrin.** Änderungen an der laufenden Phase gelten sofort nach dem
  Speichern, spätere Phasen ab ihrem Beginn. Eine kürzere Dauer beendet die laufende Phase, wenn
  sie damit schon vorbei ist.
- **Neustart und Stromausfall:** Das Programm läuft an derselben Stelle weiter. Zeit, in der der
  Pi aus war, zählt nicht mit.
- **Neu starten ab …** springt in eine andere Phase oder Stunde.
- **Beenden** hört vorzeitig auf. Die zuletzt eingestellten Werte bleiben, die Regelung läuft
  damit weiter. Dasselbe gilt am regulären Ende.

## Weitergeben und übernehmen

„Exportieren“ speichert ein Programm als Datei:

- **ReifeOS-Datei:** mit allem, was dazugehört. Die richtige Wahl für andere mit ReifeOS. Wie
  sie aufgebaut ist, steht unter [ReifeOS-Datei für
  Reifeprogramme](../../reifeprogramm-datei.md).
- **CSV für Pi-Ager:** eine Reifetabelle für Pi-Ager, ohne die Beschreibung.

„Importieren“ liest beides wieder ein, ReifeOS-Dateien wie Reifetabellen aus Pi-Ager. Gibt es
den Namen schon, bekommt das neue Programm den Zusatz „(importiert)“. Vor dem Start lohnt ein
Blick auf die Phasen: Es sind die Werte von jemand anderem.

## Reifeprotokoll

![Die Liste der Reifeprotokolle](../bilder/reifeprotokolle.webp)

Unter „Reifeprotokolle“ steht jeder Reifeprozess, der gelaufen ist oder gerade läuft. „PDF“
erstellt das Protokoll dazu:

- Beginn, Ende, Phasen mit Soll- und Istwerten,
- Diagramme von Temperatur, Feuchte, Gewicht und Fleischfühlern,
- Messwerte und Schaltungen je Tag, Gewichtsverlust und Ereignisse.

![Zwei Seiten aus einem Reifeprotokoll](../bilder/reifeprotokoll.webp)

Läuft das Programm noch, ist es ein Zwischenstand. „Jede einzelne Schaltung anhängen“ schreibt
zusätzlich jedes Ein- und Ausschalten mit Uhrzeit hinein. Das können viele Seiten werden.

Das PDF kommt in der Sprache, in der die Oberfläche gerade steht.
