# Display am Schrank

Mit einem Nextion-Display lässt sich der Schrank bedienen, ohne das Handy zu holen. Das Display
kennt keine Benutzer: Wer davor steht, darf alles, was es anbietet.

![Die Seiten des Displays: Start, Werte, Regelung, Mehr, Licht an, Warnung](../bilder/display.webp)

| Seite | Was sie zeigt |
| --- | --- |
| **Start** | Temperatur und Feuchte groß, die Sollwerte, das laufende Programm mit Tag und Fortschritt, darunter die Geräte. Hell hinterlegt heißt eingeschaltet. |
| **Werte** | Waagen, Fleischfühler, Raum und absolute Feuchte. „Weitere Werte“ blättert. |
| **Regelung** | Sollwerte und Betriebsart ändern, mit „Speichern“ bestätigen. Dazu „Anhalten“ und „Starten“. |
| **Mehr** | Adresse der Oberfläche als QR-Code, WLAN, Version und wann das Display dunkel wird |

- **Licht** ist auf jeder Seite. Es brennt zehn Minuten, ein zweiter Druck macht es früher aus.
- **Während ein Reifeprogramm läuft,** lassen sich Sollwerte und Betriebsart am Display nicht
  ändern. Das geht im Browser.
- **Dunkel:** Nach einer Minute ohne Berührung wird das Display dunkel. Die erste Berührung
  macht es nur hell und löst nichts aus. Die Zeit ändert man unter „Mehr“ mit einem Druck auf
  „Dunkel nach …“.
- **Rote Seite:** Etwas stimmt nicht, zum Beispiel antwortet der Klimasensor nicht oder es ist
  zu warm. „Verstanden“ schließt sie, auf der Startseite bleibt eine rote Zeile, bis es vorbei
  ist.

Sieht das Display anders aus als hier, steckt die Firmware von Pi-Ager darin. Sie funktioniert
genauso gut. Umstellen kann ein Admin sie unter [Hardware](../admin/hardware.md#display).
