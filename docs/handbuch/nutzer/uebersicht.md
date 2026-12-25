# Übersicht

Die Übersicht zeigt den Schrank, wie er gerade ist. Die Werte kommen alle zehn Sekunden neu, die
Seite muss man dafür nicht neu laden.

![Die Übersicht mit Nummern an den Bereichen](../bilder/uebersicht.webp)

1. **Seiten:** Hier wechselt man zu Verlauf, Programmen und Einstellungen.
2. **Zustand:** Läuft die Regelung, und in welcher Betriebsart?
3. **Sollwerte ändern:** Betriebsart, Temperatur und Luftfeuchte.
4. **Anhalten** oder **Starten** der Regelung.
5. **Temperatur und Luftfeuchte** im Schrank, darunter die Sollwerte.
6. **Geräte:** Dunkel hinterlegt heißt eingeschaltet. Kühlung, Heizung, Befeuchter, Entfeuchter,
   Umluft, Abluft, Licht und UV-Licht.
7. **Waagen und Fleischfühler** („Kern 1“ bis „Kern 4“), wenn welche eingebaut sind.
8. **Außenfühler:** Temperatur und Feuchte außerhalb des Schranks, und ob die Luft draußen
   trockener ist als drinnen. Nur dann hilft Lüften beim Entfeuchten.
9. **Reifeprogramm:** Tag, Phase, nächster Wechsel und wann es fertig ist.
10. **Verlauf** der letzten Stunden oder Tage, wie auf der Seite [Verlauf](verlauf.md).

## Der Zustand

| Anzeige | Bedeutung |
| --- | --- |
| Regelung läuft | Alles in Ordnung, ReifeOS regelt. |
| Abtauen | Die Kühlung macht Pause, damit das Eis am Verdampfer schmilzt. Das geht von selbst zu Ende. |
| Angehalten | Jemand hat die Regelung angehalten. Alle Geräte sind aus. |
| Sicherer Zustand | Der Klimasensor liefert nichts mehr. Alle Geräte sind aus, bis er wieder misst. [Was dann zu tun ist](../admin/hilfe.md#sicherer-zustand) |
| Keine Einstellungen | Die Regelung ist noch nicht eingerichtet, siehe [Regelung](regelung.md#zum-ersten-mal-einrichten). |
| Keine Verbindung | Der Browser erreicht den Pi nicht. Der Schrank regelt trotzdem weiter. |

Fällt ein Fühler aus, ist die Batterie der USV schwach oder der Strom weg, steht das als Hinweis
oben auf der Seite.

## Sollwerte ändern

<img src="../bilder/sollwerte.webp" alt="Der Dialog „Sollwerte ändern“" width="400">

„Sollwerte ändern“ öffnet Betriebsart, Temperatur und Luftfeuchte. Neben jedem geänderten Wert
steht der alte. Mit „Übernehmen“ gilt es sofort.

Läuft gerade ein Reifeprogramm, stellt es die Werte beim nächsten Phasenwechsel wieder nach
seinem Plan ein. Der Dialog sagt, wann das ist. Soll die Änderung bleiben, schaltet man „Auch in
Phase … speichern“ ein. Dann steht der neue Wert auch im Programm.

## Anhalten und starten

„Anhalten“ schaltet nach einer Rückfrage alle Geräte aus. Ein laufendes Reifeprogramm hält mit
an und läuft nach dem Start an derselben Stelle weiter. Gemessen und aufgezeichnet wird auch
angehalten. Licht von Hand und der Türschalter wirken weiter.

Das ist praktisch beim Einräumen oder Putzen. Danach nicht vergessen: „Starten“. Auch nach einem
Neustart des Pi bleibt die Regelung angehalten, bis jemand sie startet.

Nach dem Start wartet die Kühlung eine Minute, bevor sie einschaltet. Das schont den Kompressor.

## Am Handy

Am Handy stehen Zustand, Werte und „Sollwerte ändern“ oben, darunter der Verlauf. Statt der
Zeichnung gibt es Kacheln für Geräte, Waagen und Fühler.
