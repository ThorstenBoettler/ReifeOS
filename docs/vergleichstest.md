# Vergleichstest mit Pi-Ager (Freigabe 1, Schritt 2.12)

Bevor ReifeOS einen echten Schrank schalten darf, muss es in diesem Schrank dieselben
Entscheidungen treffen wie Pi-Ager. Die Kopie der Pi-Ager-Datenbank enthält alles, was
man dafür braucht: die Messwerte (`all_sensors`) und jeden Relaiswechsel
(`cooling_compressor_status`, `heater_status` und so weiter). `reifeos compare-piager`
spielt die Messwerte in die ReifeOS-Regelung ein, mit den Einstellungen aus derselben
Kopie, und vergleicht die Relais, die ReifeOS schaltet, mit denen, die Pi-Ager geschaltet
hat.

## So wird der Test gemacht

1. Eine frische Kopie der Pi-Ager-Datenbank ziehen, wie in
   [Einrichtung, Schritt 0.3](einrichtung.md#03-kopie-der-pi-ager-datenbank). Sie bleibt
   auf dem Mac, Zugangsdaten müssen dafür nicht entfernt werden: Der Vergleich liest nur
   Einstellungen, Messwerte und Relaiswechsel.
2. Im Ordner `backend/` den Vergleich starten (Datum im Dateinamen anpassen):

   ```sh
   uv run reifeos compare-piager ~/ReifeOS-Daten/pi-ager-2026-12-22.sqlite3
   ```

   Am Mac dauern acht Wochen Aufzeichnung etwa 15 Sekunden, auf dem Pi einige Minuten.
   Der Dienst und die ReifeOS-Datenbank werden nicht gebraucht, die Kopie wird nicht
   verändert.
3. Bestanden ist der Test, wenn die Zeile „Abweichungen“ mit `0 nicht erklärt` endet
   (dann ist auch der Rückgabewert 0).

Ohne weitere Angaben vergleicht das Werkzeug den Zeitraum seit dem letzten Start von
Pi-Ager oder der letzten Änderung seiner Einstellungen, je nachdem, was später war: Nur
dann gelten durchgehend die Einstellungen, die in der Kopie stehen. Mit `--from` und
`--to` lässt sich ein anderer Zeitraum wählen (`--from 2026-11-01 --to "2026-11-15 12:00"`),
das Werkzeug warnt dann, wenn die Einstellungen in diesem Zeitraum andere waren. `--all`
zeigt jede Abweichung einzeln.

## Wie der Vergleich arbeitet

- **Im Takt von Pi-Ager.** Pi-Ager regelt etwa alle 6 Sekunden, schreibt aber nur jede
  zwölfte Messung in die Datenbank (`save_temperature_humidity_loops`), also alle 72 s.
  Jeden Relaiswechsel schreibt es sofort. Der Vergleich lässt die Regelung ebenfalls
  zwölfmal je Messwert entscheiden; die Werte dazwischen verbindet er linear.
- **Wie im Schrank.** Die Relais folgen den Entscheidungen von ReifeOS, Abtauen und
  Einschaltverzögerung laufen ab dem Start von Pi-Ager. Eine Lücke von mehr als fünf
  Minuten in der Aufzeichnung heißt, dass Pi-Ager nicht lief; danach beginnt die
  Regelung neu, wie Pi-Ager nach einem Neustart.
- **Zeitversetzt.** Sind die Relais verschieden, wartet der Vergleich bis zu 150 s
  (zwei Messwerte). Sind sie dann wieder gleich, war es nur ein Versatz: Die
  verbundenen Werte erreichen einen Schaltpunkt etwas früher oder später als die
  echten. Das Werkzeug zählt diese Fälle mit der mittleren Verschiebung.
- **Abweichung.** Bleiben die Relais länger verschieden, ist das eine Abweichung.
- **Messraster.** Jede Abweichung wird darauf geprüft, ob Pi-Ager einen Wert gesehen hat,
  der zwischen zwei Aufzeichnungen lag. Dafür lässt der Vergleich die Regelung ab einem
  der beiden Messwerte vor der Abweichung noch einmal laufen, mit Werten, die höchstens
  0,05 K und 0,5 % von der Aufzeichnung abweichen (so stark streuen die aufgezeichneten
  Werte von Messung zu Messung). Schaltet ReifeOS dann genau wie Pi-Ager, ist die
  Abweichung durch das Messraster erklärt, und der Vergleich läuft mit diesem Lauf
  weiter. Sonst gilt sie als nicht erklärt: ReifeOS übernimmt die Relais von Pi-Ager,
  und die Abweichung dauert, bis beide wieder gleich schalten.
- **Nicht verglichen** wird das Licht, das auch der Türschalter und die Licht-Taste
  schalten (beides ist nicht aufgezeichnet), und das UV-Licht, wenn der Türschalter es
  ausschaltet. Die Feuchte-Offsets sind in den aufgezeichneten Werten schon enthalten.
  Was der Kern bei einem Sensorausfall macht (nach drei Ausfällen alles aus), gehört
  nicht zur Regelung und wird nicht nachgespielt; ein Messwert ohne Wert lässt die
  Relais stehen, wie bei Pi-Ager.

Wie empfindlich das ist, zeigt ein Gegenversuch mit Thorstens Kopie: Mit einem um
0,1 K falschen Schaltpunkt der Kühlung meldet der Vergleich in zehn Tagen 16 nicht
erklärte Abweichungen, mit 0,3 K sind es 321.

## Ergebnis mit Thorstens Schrank (Freigabe 1, 22.12.2026)

Abnahmelauf mit einer frischen Kopie vom 22.12.2026, Pi-Ager 4.0.0 build 0220 bookworm.
Zeitraum 26.10.2026 17:20 bis 22.12.2026 02:13 (56 Tage 8 h, 67.706 Messwerte).
Einstellungen: Kühlen auf 7,0 °C, Kühlung ein ab 8,0 °C und aus bei 7,0 °C, danach
mindestens 60 s aus; Abtauen alle 6 h bis 11,0 °C mit Umluft; Umluft immer an, Abluft aus,
UV-Licht pausiert. Alle Zeiten hier sind deutsche Zeit, wie sie das Werkzeug ausgibt.

| Relais      | Schaltungen Pi-Ager | Schaltungen ReifeOS | gleicher Zustand | Abweichungen |
| ----------- | ------------------: | ------------------: | ---------------: | -----------: |
| Kühlung     |               2.068 |               2.071 |           99,1 % |          165 |
| Heizung     |                 450 |                 450 |           99,4 % |          158 |
| Befeuchter  |                   0 |                   0 |          100,0 % |            0 |
| Entfeuchter |                   0 |                   0 |          100,0 % |            0 |
| Umluft      |                   0 |                   0 |          100,0 % |            0 |
| Abluft      |                   0 |                   0 |          100,0 % |            0 |

Alle 165 Abweichungen sind durch das Messraster erklärt, keine ist offen: 158 Enden
eines Abtauens, 6-mal das Einschalten und 1-mal das Ausschalten der Kühlung. Daneben
schalten Kühlung und Heizung 1.754-mal zeitversetzt, im Mittel um 9 bis 22 s, höchstens
um 78 s.

Die einzelnen Fälle sind mit der Kopie vom 21.12.2026 untersucht (bis 21.12.2026 01:56,
66.490 Messwerte, keine Lücke, 221 Abtauvorgänge). Dort waren es 163 Abweichungen, zwei
Abtau-Enden weniger als im Abnahmelauf:

- **156-mal das Ende eines Abtauens.** Gegen Ende steigt die Temperatur nur noch um
  etwa 0,01 K je Messung. Pi-Ager hat 11,00 °C zwischen zwei Aufzeichnungen gemessen,
  die Aufzeichnung zeigt höchstens 10,99 °C. Bei den anderen 65 der 221 Abtauvorgänge
  hat eine Aufzeichnung die 11,00 °C erwischt, dort endet das Abtauen in ReifeOS
  höchstens einen Messwert später.
- **6-mal das Einschalten der Kühlung** bei 7,96 bis 7,98 °C in der Aufzeichnung, Pi-Ager
  hat dazwischen 8,00 °C gesehen.
- **1-mal das Ausschalten der Kühlung** am 19.11.2026 um 11:12: Pi-Ager hat 7,00 °C
  gemessen, sechs Sekunden nach einer Aufzeichnung von 7,03 °C. Im selben Moment ging
  die Tür auf (das Licht ging an), die nächste Aufzeichnung zeigt 7,60 °C.

Das Abtauen beginnt in ReifeOS über die ganzen acht Wochen meist einen Durchlauf (6 s)
nach Pi-Ager, höchstens 18 s, ohne zu wandern.

## Behoben: Pi-Ager rechnet in ganzen Sekunden

Der erste Lauf zeigte, dass das Abtauen in ReifeOS gegenüber Pi-Ager wandert: anfangs um
einen Durchlauf versetzt, nach acht Wochen um 66 s. Pi-Ager nimmt für alle Zeiten der Regelung
`int(time.time())`, ganze Sekunden. Startet ein Takt neu, etwa der Abtauzyklus nach
sechs Stunden, fällt dabei jedes Mal der Bruchteil der Sekunde weg; ReifeOS rechnete mit
Bruchteilen und lag so je Zyklus im Schnitt etwa eine Viertelsekunde später. Seit diesem
Schritt rechnet die Regelung wie Pi-Ager in ganzen Sekunden (Abtauen, Umluft und Abluft,
Licht und UV-Licht, Einschaltverzögerung, Befeuchter-Sperre, Nachlauf des Entfeuchters).
Nur die Wiederholung der Kompressor-Alarme nimmt wie bei Pi-Ager die genaue Zeit. Ein
neuer Referenztest lässt die Regelung zu beliebigen Bruchteilen von Sekunden laufen und
vergleicht sie mit Pi-Agers Originalcode; mit der alten Rechnung schlug er in 14 von 20
Läufen fehl.

## Gewollte Abweichungen

Diese Unterschiede zu Pi-Ager sind Absicht und in der
[Beschreibung der Regelung](../backend/README.md#regelung) begründet. Im Vergleich zeigen
sich die ersten beiden nur als kleiner Versatz, 60 s beim Start und ein Durchlauf am Ende
eines Abtauens:

- Die Einschaltverzögerung des Kompressors läuft auch nach dem Start des Dienstes und
  nach dem sicheren Zustand.
- Abtauen und Stromprüfung nehmen die Werte der laufenden Messrunde, Pi-Ager die der
  vorigen. Ein Abtauen endet dadurch einen Durchlauf früher.
- Nach drei ausgefallenen Messungen in Folge geht der Schrank in den sicheren Zustand,
  Pi-Ager lässt die Relais stehen.
- Die Takte laufen auf der monotonen Uhr, ein Stellen der Uhrzeit verschiebt sie nicht.
- Offsets und Verzögerungen werden für jeden Sollwert neu aus den Tabellen berechnet.

## Was dieser Vergleich nicht abdeckt

Thorstens Schrank kühlt seit dem 26.10.2026 ohne Befeuchter, Entfeuchter, Abluft und
Reifeprogramm. Die übrigen Betriebsarten, die Befeuchtung, Entfeuchtung und Abluft, die
Timer mit Takt, die Reifeprogramme, die Überwachung und der Schalter sind nicht in der
Aufzeichnung. Sie prüfen die Referenztests der Schritte 2.3 bis 2.7 gegen Pi-Agers
Originalcode, mit Zufallsläufen über alle Betriebsarten und Einstellungen. Einen
Zeitraum mit anderen Einstellungen kann man mit `--from` und `--to` nachträglich
vergleichen, solange in der Kopie die Einstellungen dieses Zeitraums stehen.
